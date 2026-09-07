import asyncio
from sqlalchemy.future import select
from app.database.database import async_session_maker
from app.database.models import Detection

async def run():
    async with async_session_maker() as db:
        r = await db.execute(select(Detection).where(Detection.source=='real'))
        print("Detections count:", len(r.scalars().all()))

if __name__ == '__main__':
    asyncio.run(run())
