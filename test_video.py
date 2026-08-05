import asyncio
from skills.remotion_skill import RemotionSkill

async def main():
    skill = RemotionSkill()
    print("Executing RemotionSkill to test rendering pipeline...")
    
    def progress(msg):
        print(f"PROGRESS: {msg}")
        
    result = await skill.execute(
        video_prompt="Elon Musk high motion",
        composition_name="elon_musk_high_motion",
        resume="true",
        progress_callback=progress
    )
    
    print("\n--- RESULT ---")
    print(f"Success: {result.success}")
    if result.success:
        print(f"Data:\n{result.data}")
    else:
        print(f"Error: {result.error}")

if __name__ == "__main__":
    asyncio.run(main())
