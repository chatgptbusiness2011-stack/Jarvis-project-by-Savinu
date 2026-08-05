import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Sequence, Easing, staticFile, Audio, Img } from "remotion";

export const elonMuskProfile: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const totalFrames = 900;

// Background animations
const bgPulse = interpolate(frame, [0, totalFrames], [1, 1.3], { extrapolateRight: "clamp" });
const bgRotate = interpolate(frame, [0, totalFrames], [0, 360], { extrapolateRight: "clamp" });

// Scene 0 animations (frames 0-179)
const s0Opacity = interpolate(frame, [0, 25], [0, 1], { extrapolateRight: "clamp" });
const s0Scale = spring({ frame: frame - 0, fps, from: 0.7, to: 1, config: { damping: 12, mass: 0.8, stiffness: 120 } });
const s0X = interpolate(frame, [30, 60], [60, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.33, 1, 0.68, 1) });
const s0Y = interpolate(frame, [30, 60], [30, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });

// Scene 1 animations (frames 180-359)
const s1Opacity = interpolate(frame, [180, 205], [0, 1], { extrapolateRight: "clamp" });
const s1Scale = spring({ frame: frame - 180, fps, from: 0.7, to: 1, config: { damping: 12, mass: 0.8, stiffness: 120 } });
const s1X = interpolate(frame, [210, 240], [60, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.33, 1, 0.68, 1) });
const s1Y = interpolate(frame, [210, 240], [30, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });

// Scene 2 animations (frames 360-539)
const s2Opacity = interpolate(frame, [360, 385], [0, 1], { extrapolateRight: "clamp" });
const s2Scale = spring({ frame: frame - 360, fps, from: 0.7, to: 1, config: { damping: 12, mass: 0.8, stiffness: 120 } });
const s2X = interpolate(frame, [390, 420], [60, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.33, 1, 0.68, 1) });
const s2Y = interpolate(frame, [390, 420], [30, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });

// Scene 3 animations (frames 540-719)
const s3Opacity = interpolate(frame, [540, 565], [0, 1], { extrapolateRight: "clamp" });
const s3Scale = spring({ frame: frame - 540, fps, from: 0.7, to: 1, config: { damping: 12, mass: 0.8, stiffness: 120 } });
const s3X = interpolate(frame, [570, 600], [60, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.33, 1, 0.68, 1) });
const s3Y = interpolate(frame, [570, 600], [30, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });

// Scene 4 animations (frames 720-899)
const s4Opacity = interpolate(frame, [720, 745], [0, 1], { extrapolateRight: "clamp" });
const s4Scale = spring({ frame: frame - 720, fps, from: 0.7, to: 1, config: { damping: 12, mass: 0.8, stiffness: 120 } });
const s4X = interpolate(frame, [750, 780], [60, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bezier(0.33, 1, 0.68, 1) });
const s4Y = interpolate(frame, [750, 780], [30, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });

  return (
    <AbsoluteFill style={{ overflow: "hidden", background: "linear-gradient(135deg, #0f0c29 0%, #302b63 50%, #24243e 100%)" }}>

      {/* ═══ Professional Background Layer ═══ */}
      {/* Floating gradient orb 1 */}
      <div style={{
        position: "absolute", width: 800, height: 800, borderRadius: "50%",
        background: "radial-gradient(circle, #0ea5e925 0%, transparent 70%)",
        top: "-15%", right: "-10%",
        transform: `scale(${bgPulse}) rotate(${bgRotate}deg)`,
        filter: "blur(60px)", pointerEvents: "none",
      }} />
      {/* Floating gradient orb 2 */}
      <div style={{
        position: "absolute", width: 600, height: 600, borderRadius: "50%",
        background: "radial-gradient(circle, #8b5cf620 0%, transparent 70%)",
        bottom: "-10%", left: "-5%",
        transform: `scale(${bgPulse * 0.85})`,
        filter: "blur(50px)", pointerEvents: "none",
      }} />
      {/* Floating gradient orb 3 */}
      <div style={{
        position: "absolute", width: 400, height: 400, borderRadius: "50%",
        background: "radial-gradient(circle, #6366f115 0%, transparent 70%)",
        top: "40%", left: "50%",
        transform: `scale(${bgPulse * 0.7})`,
        filter: "blur(40px)", pointerEvents: "none",
      }} />

      {/* Grid overlay */}
      <div style={{
        position: "absolute", inset: 0,
        backgroundImage: "linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px)",
        backgroundSize: "60px 60px",
        opacity: 0.5, pointerEvents: "none",
      }} />

      {/* Animated accent line */}
      <div style={{
        position: "absolute", top: 0, left: 0, right: 0, height: 3,
        background: "linear-gradient(90deg, transparent, #0ea5e9, #8b5cf6, transparent)",
        transform: `translateX(${interpolate(frame, [0, 900], [-100, 100])})`,
        pointerEvents: "none",
      }} />

      {/* Bottom accent line */}
      <div style={{
        position: "absolute", bottom: 0, left: 0, right: 0, height: 2,
        background: "linear-gradient(90deg, transparent, #6366f160, transparent)",
        opacity: 0.5, pointerEvents: "none",
      }} />

      {/* Floating particles */}
      {[...Array(8)].map((_, i) => {
        const pY = interpolate(frame, [0, 900], [100 + i * 12, -20 - i * 10], { extrapolateRight: "clamp" });
        const pOp = interpolate(frame, [i * 15, i * 15 + 30, 900 - 30, 900], [0, 0.5, 0.5, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        return (
          <div key={i} style={{
            position: "absolute",
            left: `${8 + i * 11}%`,
            top: `${pY}%`,
            width: 3 + (i % 3) * 3,
            height: 3 + (i % 3) * 3,
            borderRadius: "50%",
            background: i % 2 === 0 ? "#0ea5e980" : "#8b5cf660",
            opacity: pOp,
            filter: "blur(1px)",
            pointerEvents: "none",
          }} />
        );
      })}

      {/* Decorative diamond shapes */}
      <div style={{
        position: "absolute", top: "12%", right: "8%",
        width: 40, height: 40,
        border: "2px solid #0ea5e930",
        transform: `rotate(${45 + frame * 0.3}deg)`,
        pointerEvents: "none",
      }} />
      <div style={{
        position: "absolute", bottom: "15%", left: "6%",
        width: 25, height: 25,
        background: "#8b5cf615",
        transform: `rotate(${45 - frame * 0.2}deg)`,
        pointerEvents: "none",
      }} />
      <div style={{
        position: "absolute", top: "60%", right: "15%",
        width: 18, height: 18,
        border: "1.5px solid #6366f125",
        transform: `rotate(${frame * 0.4}deg)`,
        pointerEvents: "none",
      }} />


      {/* ═══ Professional Background Layer ═══ */}
      {/* Floating gradient orb 1 */}
      <div style={{ position: "absolute", width: 800, height: 800, borderRadius: "50%", background: "radial-gradient(circle, #0ea5e920 0%, transparent 70%)", top: "-15%", right: "-10%", transform: `scale(${bgPulse}) rotate(${bgRotate}deg)`, filter: "blur(60px)", pointerEvents: "none" }} />
      {/* Floating gradient orb 2 */}
      <div style={{ position: "absolute", width: 600, height: 600, borderRadius: "50%", background: "radial-gradient(circle, #8b5cf618 0%, transparent 70%)", bottom: "-10%", left: "-5%", transform: `scale(${bgPulse * 0.85})`, filter: "blur(50px)", pointerEvents: "none" }} />
      {/* Floating gradient orb 3 */}
      <div style={{ position: "absolute", width: 400, height: 400, borderRadius: "50%", background: "radial-gradient(circle, #6366f112 0%, transparent 70%)", top: "40%", left: "50%", transform: `scale(${bgPulse * 0.7})`, filter: "blur(40px)", pointerEvents: "none" }} />

      {/* Grid overlay */}
      <div style={{ position: "absolute", inset: 0, backgroundImage: "linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px)", backgroundSize: "60px 60px", opacity: 0.5, pointerEvents: "none" }} />

      {/* Animated accent line */}
      <div style={{ position: "absolute", top: 0, left: 0, right: 0, height: 3, background: "linear-gradient(90deg, transparent, #0ea5e9, #8b5cf6, transparent)", transform: `translateX(${interpolate(frame, [0, durationInFrames], [-100, 100])}%)`, pointerEvents: "none" }} />

      {/* Floating particles */}
      {[...Array(8)].map((_, i) => {
        const pY = interpolate(frame, [0, durationInFrames], [100 + i * 12, -20 - i * 10], { extrapolateRight: "clamp" });
        const pOp = interpolate(frame, [i * 15, i * 15 + 30, durationInFrames - 30, durationInFrames], [0, 0.5, 0.5, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
        return (
          <div key={i} style={{ position: "absolute", left: `${8 + i * 11}%`, top: `${pY}%`, width: 3 + (i % 3) * 3, height: 3 + (i % 3) * 3, borderRadius: "50%", background: i % 2 === 0 ? "#0ea5e980" : "#8b5cf660", opacity: pOp, filter: "blur(1px)", pointerEvents: "none" }} />
        );
      })}

      {/* Decorative diamonds */}
      <div style={{ position: "absolute", top: "12%", right: "8%", width: 40, height: 40, border: "2px solid #0ea5e930", transform: `rotate(${45 + frame * 0.3}deg)`, pointerEvents: "none" }} />
      <div style={{ position: "absolute", bottom: "15%", left: "6%", width: 25, height: 25, background: "#8b5cf615", transform: `rotate(${45 - frame * 0.2}deg)`, pointerEvents: "none" }} />

      
      <Sequence from={0} durationInFrames={180}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s0Opacity, transform: `scale(${s0Scale}) translateY(${s0Y}px)`,
        }}>
          {/* Spinning ring ornament */}
          <div style={{ position: "absolute", width: 450, height: 450, borderRadius: "50%", border: "2px solid #0ea5e920", transform: `rotate(${frame * 0.5}deg)` }} />
          <div style={{ position: "absolute", width: 380, height: 380, borderRadius: "50%", border: "1px solid #8b5cf615", transform: `rotate(${-frame * 0.3}deg)` }} />
          {/* Glow halo */}
          <div style={{ position: "absolute", width: 300, height: 300, borderRadius: "50%", background: "radial-gradient(circle, #0ea5e915 0%, transparent 70%)", filter: "blur(30px)" }} />
          <div style={{
            fontSize: 82, fontWeight: 800,
            background: "linear-gradient(135deg, #ffffff, #0ea5e9)",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
            textAlign: "center", lineHeight: 1.15, fontFamily: "'Inter', sans-serif",
            position: "relative",
          }}>
            Intro
          </div>
          {/* Animated underline */}
          <div style={{ width: interpolate(frame, [15, 50], [0, 350], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }), height: 3, borderRadius: 2, marginTop: 16, background: "linear-gradient(90deg, #0ea5e9, #8b5cf6)" }} />
          <div style={{ fontSize: 28, color: "rgba(255,255,255,0.6)", marginTop: 24, fontWeight: 400, letterSpacing: 4, textTransform: "uppercase", maxWidth: 900, textAlign: "center" }}>
            Elon Musk. Visionary entrepreneur.
          </div>
        </AbsoluteFill>
      </Sequence>

      <Sequence from={180} durationInFrames={180}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center",
          opacity: s1Opacity, transform: `translateX(${s1X}px)`,
        }}>
          {/* Decorative shapes */}
          <div style={{ position: "absolute", top: "12%", right: "10%", width: 45, height: 45, border: "2px solid #0ea5e930", transform: `rotate(${45 + frame * 0.3}deg)` }} />
          <div style={{ position: "absolute", bottom: "18%", left: "7%", width: 30, height: 30, background: "#8b5cf615", transform: `rotate(${45 - frame * 0.2}deg)` }} />
          <div style={{
            maxWidth: 1100, textAlign: "center",
            background: "rgba(255,255,255,0.05)", backdropFilter: "blur(20px)",
            padding: "60px 80px", borderRadius: 24,
            border: "1px solid rgba(255,255,255,0.1)",
            boxShadow: "0 20px 60px rgba(0,0,0,0.3), inset 0 1px 0 rgba(255,255,255,0.1)",
            transform: `scale(${s1Scale})`,
          }}>
            <div style={{ fontSize: 14, color: "#0ea5e9", letterSpacing: 4, textTransform: "uppercase", marginBottom: 20, fontWeight: 600 }}>
              HOOK
            </div>
            <div style={{
              fontSize: 52, fontWeight: 700,
              background: "linear-gradient(135deg, #ffffff 0%, #0ea5e9 100%)",
              WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
              lineHeight: 1.3,
            }}>
              Founder of Tesla, leading the electric vehicle revolution. SpaceX, pioneering space exploration.
            </div>
          </div>
        </AbsoluteFill>
      </Sequence>

      <Sequence from={360} durationInFrames={180}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center",
          opacity: s2Opacity,
          padding: "0 120px",
        }}>
          <div style={{ display: "flex", alignItems: "center", gap: 60, transform: `translateY(${s2Y}px)` }}>
            {/* Left accent bar */}
            <div style={{ width: 4, height: 200, borderRadius: 2, background: "linear-gradient(180deg, #0ea5e9, #8b5cf6)", transform: `scaleY(${s2Scale})` }} />
            <div style={{ flex: 1 }}>
              <div style={{ fontSize: 16, color: "#0ea5e9", letterSpacing: 3, textTransform: "uppercase", marginBottom: 16, fontWeight: 600 }}>
                MAIN1
              </div>
              <div style={{ fontSize: 56, fontWeight: 800, color: "#fff", lineHeight: 1.2, marginBottom: 20, textShadow: "0 4px 30px #0ea5e930" }}>
                Main1
              </div>
              <div style={{ fontSize: 24, color: "rgba(255,255,255,0.6)", lineHeight: 1.6, maxWidth: 800 }}>
                Neuralink, connecting humans to AI. X, redefining social media.
              </div>
              {/* Progress bar */}
              <div style={{ width: 300, height: 3, borderRadius: 2, marginTop: 30, background: "rgba(255,255,255,0.1)", overflow: "hidden" }}>
                <div style={{ width: `${interpolate(frame, [360, 468.0], [0, 100], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })}%`, height: "100%", background: "linear-gradient(90deg, #0ea5e9, #8b5cf6)", borderRadius: 2 }} />
              </div>
            </div>
          </div>
        </AbsoluteFill>
      </Sequence>

      <Sequence from={540} durationInFrames={180}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s3Opacity, transform: `scale(${s3Scale})`,
        }}>
          {/* Radial glow */}
          <div style={{ position: "absolute", width: 400, height: 400, borderRadius: "50%", background: "radial-gradient(circle, #0ea5e915 0%, transparent 70%)", filter: "blur(40px)" }} />
          <div style={{
            fontSize: 72, fontWeight: 800,
            background: "linear-gradient(135deg, #0ea5e9, #8b5cf6)",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
            textAlign: "center", lineHeight: 1.2,
            position: "relative",
          }}>
            Main2
          </div>
          {/* Divider */}
          <div style={{ width: 80, height: 3, borderRadius: 2, marginTop: 20, marginBottom: 20, background: "linear-gradient(90deg, #0ea5e9, #8b5cf6)" }} />
          <div style={{ fontSize: 26, color: "rgba(255,255,255,0.6)", maxWidth: 900, textAlign: "center", lineHeight: 1.5 }}>
            One man changing the world. This is Elon Musk.
          </div>
        </AbsoluteFill>
      </Sequence>

      <Sequence from={720} durationInFrames={180}>
        <AbsoluteFill style={{
          display: "flex", justifyContent: "center", alignItems: "center", flexDirection: "column",
          opacity: s4Opacity, transform: `scale(${s4Scale}) translateY(${s4Y}px)`,
        }}>
          {/* Spinning ring ornament */}
          <div style={{ position: "absolute", width: 450, height: 450, borderRadius: "50%", border: "2px solid #0ea5e920", transform: `rotate(${frame * 0.5}deg)` }} />
          <div style={{ position: "absolute", width: 380, height: 380, borderRadius: "50%", border: "1px solid #8b5cf615", transform: `rotate(${-frame * 0.3}deg)` }} />
          {/* Glow halo */}
          <div style={{ position: "absolute", width: 300, height: 300, borderRadius: "50%", background: "radial-gradient(circle, #0ea5e915 0%, transparent 70%)", filter: "blur(30px)" }} />
          <div style={{
            fontSize: 82, fontWeight: 800,
            background: "linear-gradient(135deg, #ffffff, #0ea5e9)",
            WebkitBackgroundClip: "text", WebkitTextFillColor: "transparent",
            textAlign: "center", lineHeight: 1.15, fontFamily: "'Inter', sans-serif",
            position: "relative",
          }}>
            Outro
          </div>
          {/* Animated underline */}
          <div style={{ width: interpolate(frame, [735, 770], [0, 350], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }), height: 3, borderRadius: 2, marginTop: 16, background: "linear-gradient(90deg, #0ea5e9, #8b5cf6)" }} />
          <div style={{ fontSize: 28, color: "rgba(255,255,255,0.6)", marginTop: 24, fontWeight: 400, letterSpacing: 4, textTransform: "uppercase", maxWidth: 900, textAlign: "center" }}>
            
          </div>
        </AbsoluteFill>
      </Sequence>
          <Audio src={staticFile('voiceover.mp3')} />
      <Audio src={staticFile('background_music.mp3')} volume={0.15} />
    </AbsoluteFill>
  );
};