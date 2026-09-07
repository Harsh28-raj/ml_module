import asyncio
import asyncpg

async def run():
    try:
        conn = await asyncpg.connect('postgresql://neondb_owner:npg_h0CeyfQX1jYv@ep-muddy-scene-aeyv7pvi-pooler.c-2.us-east-2.aws.neon.tech/neondb?ssl=require')
        print('Connected!')
        await conn.close()
    except Exception as e:
        print(f"Error: {e}")

asyncio.run(run())
