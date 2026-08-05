import asyncio
from skills.remotion_skill import RemotionSkill
from utils.logger import get_logger

log = get_logger("TestScript")

async def main():
    skill = RemotionSkill()
    prompt = "45-second professional motion graphics video about Elon Musk with dynamic text, animated stylized geometric shapes representing SpaceX, Tesla, Neuralink, and The Boring Company, sleek transitions, subtle 3D camera moves, polished blue-purple palette, energetic background music, voiceover: Elon Musk, a visionary entrepreneur, founded PayPal, revolutionized electric cars with Tesla, launched reusable rockets with SpaceX, and is pushing humanity toward Mars. His work in AI and tunneling tech continues to shape the future."
    voiceover = "Elon Musk, a visionary entrepreneur, founded PayPal, revolutionized electric cars with Tesla, launched reusable rockets with SpaceX, and is pushing humanity toward Mars. His work in AI and tunneling tech continues to shape the future."
    
    def progress(msg):
        log.info(f"PROGRESS: {msg}")
        
    result = await skill.execute(
        video_prompt=prompt,
        composition_name="elon_musk_high_pro_motion",
        resume="false",
        duration_in_seconds=45,
        voiceover_text=voiceover,
        progress_callback=progress
    )
    
    if result.success:
        log.info(f"SUCCESS! Video path: {result.data}")
    else:
        log.error(f"FAILED! Error: {result.error}")

if __name__ == "__main__":
    asyncio.run(main())
