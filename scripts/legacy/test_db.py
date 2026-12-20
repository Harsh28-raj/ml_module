import asyncio
import os

import asyncpg


async def run():
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("Set DATABASE_URL to test the connection.")
        return
    try:
        conn = await asyncpg.connect(url.replace("postgresql+asyncpg://", "postgresql://"))
        print('Connected!')
        await conn.close()
    except Exception as e:
        print(f"Error: {e}")

asyncio.run(run())
