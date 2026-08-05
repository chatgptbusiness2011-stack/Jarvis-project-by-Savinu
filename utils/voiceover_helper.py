"""
Voiceover Helper — Gemini TTS (primary) with Edge-TTS fallback, plus
ffmpeg-based audio editing so JARVIS can trim/cut/adjust the voiceovers
it generates for videos.

Primary: Gemini native TTS (gemini-2.5-flash-preview-tts) — realistic,
human-like voices, uses GOOGLE_GEMINI_API_KEY from config.
Fallback: Microsoft Edge neural TTS (free, no key) so voiceover generation
never hard-fails on API errors.
"""

import os
import wave
import json
import asyncio
import subprocess

import config
from utils.logger import get_logger

log = get_logger(__name__)

GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
# Realistic prebuilt Gemini voices: Charon (deep male), Kore (warm female),
# Puck (upbeat male), Fenrir (intense male), Aoede (bright female)
DEFAULT_GEMINI_VOICE = getattr(config, "GEMINI_VOICE", "Charon") or "Charon"
DEFAULT_EDGE_VOICE = "en-US-GuyNeural"


# ─────────────────────────────────────────────────────────────────────────
# Generation
# ─────────────────────────────────────────────────────────────────────────

async def generate_voiceover(text: str, out_path: str, voice: str = None,
                             style_hint: str = None) -> str:
    """Generate a voiceover audio file. Tries Gemini TTS first, falls back to
    Edge TTS. Returns the actual output path written (extension may differ),
    or "" on total failure."""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    path = await _gemini_tts(text, out_path, voice or DEFAULT_GEMINI_VOICE, style_hint)
    if path:
        return path

    log.warning("Gemini TTS unavailable — falling back to Edge neural TTS.")
    return await _edge_tts(text, out_path)


async def _gemini_tts(text: str, out_path: str, voice: str, style_hint: str = None) -> str:
    """Gemini native TTS → 24 kHz 16-bit mono WAV."""
    if not config.GOOGLE_GEMINI_API_KEY:
        log.warning("No GOOGLE_GEMINI_API_KEY configured for TTS.")
        return ""
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=config.GOOGLE_GEMINI_API_KEY)
        # A short natural-delivery instruction makes the read sound human
        prompt = text
        if style_hint:
            prompt = f"{style_hint}: {text}"

        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=GEMINI_TTS_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=voice
                            )
                        )
                    ),
                ),
            ),
            timeout=120,
        )
        pcm = response.candidates[0].content.parts[0].inline_data.data
        if not pcm or len(pcm) < 1000:
            raise ValueError("Gemini TTS returned empty audio.")

        wav_path = os.path.splitext(out_path)[0] + ".wav"
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm)
        log.info(f"Gemini TTS voiceover written: {wav_path} "
                 f"({os.path.getsize(wav_path)/1024:.0f} KB, voice={voice})")
        return wav_path
    except Exception as e:
        log.warning(f"Gemini TTS failed: {e}")
        return ""


async def _edge_tts(text: str, out_path: str) -> str:
    """Edge neural TTS fallback → MP3."""
    try:
        import edge_tts
        mp3_path = os.path.splitext(out_path)[0] + ".mp3"
        communicate = edge_tts.Communicate(text, DEFAULT_EDGE_VOICE)
        await communicate.save(mp3_path)
        if os.path.exists(mp3_path) and os.path.getsize(mp3_path) > 500:
            log.info(f"Edge TTS voiceover written: {mp3_path}")
            return mp3_path
        return ""
    except Exception as e:
        log.error(f"Edge TTS fallback failed: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────────
# Analysis / editing (ffmpeg)
# ─────────────────────────────────────────────────────────────────────────

def _run_ffmpeg(args: list) -> bool:
    try:
        result = subprocess.run(
            ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + args,
            capture_output=True, text=True, timeout=120,
        )
        if result.returncode != 0:
            log.error(f"ffmpeg failed: {result.stderr[:400]}")
            return False
        return True
    except Exception as e:
        log.error(f"ffmpeg not available or crashed: {e}")
        return False


def get_audio_duration(path: str) -> float:
    """Duration in seconds via ffprobe (0.0 on failure)."""
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=30,
        )
        return float(json.loads(result.stdout)["format"]["duration"])
    except Exception as e:
        log.warning(f"ffprobe duration failed for {path}: {e}")
        return 0.0


def trim_audio(path: str, start: float, end: float, out_path: str = None) -> str:
    """Keep only [start, end] seconds of the audio. Returns output path or ""."""
    out_path = out_path or path
    tmp = os.path.splitext(out_path)[0] + ".trim" + os.path.splitext(out_path)[1]
    ok = _run_ffmpeg(["-i", path, "-ss", str(max(0, start)), "-to", str(end), tmp])
    if ok and os.path.exists(tmp):
        os.replace(tmp, out_path)
        return out_path
    return ""


def cut_segment(path: str, cut_start: float, cut_end: float, out_path: str = None) -> str:
    """Remove [cut_start, cut_end] seconds from the middle and rejoin the rest."""
    out_path = out_path or path
    ext = os.path.splitext(path)[1]
    tmp = os.path.splitext(out_path)[0] + ".cut" + ext
    flt = (
        f"[0:a]atrim=0:{cut_start},asetpts=PTS-STARTPTS[a0];"
        f"[0:a]atrim=start={cut_end},asetpts=PTS-STARTPTS[a1];"
        f"[a0][a1]concat=n=2:v=0:a=1[out]"
    )
    ok = _run_ffmpeg(["-i", path, "-filter_complex", flt, "-map", "[out]", tmp])
    if ok and os.path.exists(tmp):
        os.replace(tmp, out_path)
        return out_path
    return ""


def change_speed(path: str, speed: float, out_path: str = None) -> str:
    """Speed up (>1.0) or slow down (<1.0) without changing pitch (0.5–2.0)."""
    out_path = out_path or path
    speed = max(0.5, min(2.0, float(speed)))
    ext = os.path.splitext(path)[1]
    tmp = os.path.splitext(out_path)[0] + ".spd" + ext
    ok = _run_ffmpeg(["-i", path, "-filter:a", f"atempo={speed}", tmp])
    if ok and os.path.exists(tmp):
        os.replace(tmp, out_path)
        return out_path
    return ""
