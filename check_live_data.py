import asyncio
from app.database.database import async_session_maker
from sqlalchemy import text

async def check():
    async with async_session_maker() as session:
        v_res = await session.execute(text('SELECT id, plate_number, vehicle_type, created_at FROM vehicles ORDER BY created_at DESC LIMIT 15'))
        vehicles = v_res.fetchall()
        print('=== VEHICLES (Latest 15) ===')
        for v in vehicles:
            print(f'  ID: {v[0]} | Plate: {v[1]} | Type: {v[2]} | Created: {v[3]}')
            
        d_res = await session.execute(text('SELECT id, camera_id, plate_text, vehicle_type, timestamp FROM detections ORDER BY timestamp DESC LIMIT 10'))
        detections = d_res.fetchall()
        print('\n=== DETECTIONS (Latest 10) ===')
        for d in detections:
            print(f'  ID: {d[0]} | Cam: {d[1]} | Plate: {d[2]} | Type: {d[3]} | Time: {d[4]}')

        t_res = await session.execute(text('SELECT id, vehicle_id, camera_id, sequence_number, latitude, longitude, timestamp FROM trajectory_events ORDER BY timestamp DESC LIMIT 10'))
        trajs = t_res.fetchall()
        print('\n=== TRAJECTORY EVENTS (Latest 10) ===')
        for t in trajs:
            print(f'  ID: {t[0]} | VehID: {t[1]} | Cam: {t[2]} | Seq: {t[3]} | Coords: ({t[4]}, {t[5]}) | Time: {t[6]}')

        a_res = await session.execute(text('SELECT id, type, severity, message, created_at FROM alerts ORDER BY created_at DESC LIMIT 5'))
        alerts = a_res.fetchall()
        print('\n=== ALERTS (Latest 5) ===')
        for a in alerts:
            print(f'  ID: {a[0]} | Type: {a[1]} | Severity: {a[2]} | Msg: {a[3]}')

if __name__ == '__main__':
    asyncio.run(check())
