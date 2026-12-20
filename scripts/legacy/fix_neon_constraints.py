import asyncio
from app.database.database import async_session_maker
from sqlalchemy import text

async def fix_schema():
    async with async_session_maker() as session:
        queries = [
            'ALTER TABLE vehicles ALTER COLUMN "plateNumber" DROP NOT NULL;',
            'ALTER TABLE vehicles ALTER COLUMN "vehicleType" DROP NOT NULL;',
            'ALTER TABLE vehicles ALTER COLUMN "createdAt" DROP NOT NULL;',
            'ALTER TABLE vehicles ALTER COLUMN "updatedAt" DROP NOT NULL;',
            'ALTER TABLE detections ALTER COLUMN "createdAt" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "updatedAt" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "confidence" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "plateText" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "source" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "cameraId" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "vehicleId" DROP NOT NULL IF EXISTS;',
            'ALTER TABLE detections ALTER COLUMN "frameNumber" DROP NOT NULL IF EXISTS;'
        ]
        for q in queries:
            try:
                await session.execute(text(q))
                print(f"Executed: {q}")
            except Exception as e:
                print(f"Error on {q}: {e}")
        await session.commit()
        print("Schema constraints successfully updated!")

if __name__ == '__main__':
    asyncio.run(fix_schema())
