"""Fill the pages manage_demo.py leaves empty, on top of its demo rows.

    python scripts/seed_demo_extras.py seed    # after: python scripts/manage_demo.py reset
    python scripts/seed_demo_extras.py clear   # before: python scripts/manage_demo.py clear

Adds, for demo rows only:
- plate evidence on demo detections: a synthetic plate image labelled DEMO
  (not a camera crop), the OCR candidate and its confidence;
- review states: some verified (with a review history entry), some
  unreadable, the rest pending for the OCR review queue;
- watchlist entries whose reason starts with "Demo:" plus their audit rows;
- one counting line on CAM_01-CAM_04 and demo line crossings for 48 hours;
- acknowledged and resolved states on some demo alerts.

`clear` removes everything above and resets demo detections, so
manage_demo.py clear can then delete them (plate_reviews would block it).
Run with DATABASE_URL set in the shell to target a hosted database.
"""
import asyncio
import base64
import io
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: E402
from sqlalchemy import delete, select, update  # noqa: E402

from app.database.database import async_session_maker  # noqa: E402
from app.database.models import (  # noqa: E402
    Alert, BlacklistedVehicle, Camera, Detection, LineCrossing, PlateReview, Vehicle, WatchlistAudit,
)

REVIEWER = 'demo-seed'
LINE_CAMERAS = ['CAM_01', 'CAM_02', 'CAM_03', 'CAM_04']
WATCHLIST = [  # (index into demo vehicles, reason, expires in days or None)
    (3, 'Demo: reported stolen', None),
    (11, 'Demo: unpaid challans', 30),
    (19, 'Demo: suspect vehicle in an open case', 7),
]


def font(size):
    for name in ('arialbd.ttf', 'DejaVuSans-Bold.ttf', 'Arial Bold.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


PLATE_FONT, TAG_FONT = font(30), font(11)


def plate_image(plate, rng):
    """A synthetic Indian-style plate, slightly blurred, with a DEMO tag."""
    image = Image.new('RGB', (200, 56), (245, 245, 240))
    draw = ImageDraw.Draw(image)
    draw.rectangle([1, 1, 198, 54], outline=(20, 20, 20), width=3)
    draw.rectangle([4, 4, 20, 51], fill=(30, 70, 160))
    draw.text((7, 21), 'IND', fill='white', font=TAG_FONT)
    draw.text((26, 10), plate, fill=(15, 15, 15), font=PLATE_FONT)
    draw.text((160, 42), 'DEMO', fill=(200, 30, 30), font=TAG_FONT)
    image = image.rotate(rng.uniform(-4, 4), expand=False, fillcolor=(90, 90, 90))
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.1)))
    buffer = io.BytesIO()
    image.save(buffer, 'JPEG', quality=70)
    return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


async def clear(db):
    demo_ids = select(Detection.id).where(Detection.source == 'demo')
    await db.execute(delete(PlateReview).where(PlateReview.detection_id.in_(demo_ids)))
    await db.execute(update(Detection).where(Detection.source == 'demo').values(
        plate_evidence=None, verified_plate=None, review_status='pending', review_version=0))
    await db.execute(delete(LineCrossing).where(LineCrossing.source == 'demo'))
    await db.execute(update(Camera).where(Camera.source == 'demo').values(calibration=None, calibration_version=0))
    plates = select(BlacklistedVehicle.plate_number).where(BlacklistedVehicle.reason.like('Demo:%'))
    await db.execute(delete(WatchlistAudit).where(WatchlistAudit.reviewer == REVIEWER))
    await db.execute(delete(BlacklistedVehicle).where(BlacklistedVehicle.plate_number.in_(plates)))
    await db.execute(update(Alert).where(Alert.source == 'demo').values(
        acknowledged_at=None, acknowledged_by=None, resolved_at=None))
    await db.commit()
    print('Demo extras cleared.')


async def seed(db):
    rng = random.Random(42)
    now = datetime.now(timezone.utc)
    vehicles = {v.id: v for v in await db.scalars(select(Vehicle).where(Vehicle.source == 'demo').order_by(Vehicle.id))}
    detections = list(await db.scalars(select(Detection).where(Detection.source == 'demo').order_by(Detection.timestamp)))
    if not detections:
        sys.exit('No demo detections found. Run: python scripts/manage_demo.py reset')
    if await db.scalar(select(PlateReview.id).where(PlateReview.reviewer == REVIEWER).limit(1)):
        sys.exit('Demo extras already exist. Run clear first.')

    images, counts = {}, {'verified': 0, 'unreadable': 0, 'pending': 0}
    for det in detections:
        vehicle = vehicles.get(det.vehicle_id)
        truth = vehicle.plate_number if vehicle and vehicle.plate_number else det.plate_text
        if truth and truth not in images:
            images[truth] = plate_image(truth, rng)
        det.plate_evidence = {'candidate_text': det.plate_text, 'confidence': det.plate_confidence,
                              'crop_image': images.get(truth), 'synthetic': True}
        roll = rng.random()
        exact = det.plate_text == truth
        if truth and exact and (det.plate_confidence or 0) >= 0.8 and roll < 0.55:
            status = 'verified'
        elif truth and not exact and roll < 0.35:
            status = 'verified'  # reviewer corrected a misread
        elif roll > 0.94:
            status = 'unreadable'
        else:
            status = 'pending'
        counts[status] += 1
        if status == 'pending':
            continue
        det.review_status, det.review_version = status, 1
        det.verified_plate = truth if status == 'verified' else None
        note = ('Demo seed: plate matches the evidence crop' if status == 'verified' and exact
                else 'Demo seed: corrected OCR misread from the crop' if status == 'verified'
                else 'Demo seed: plate not legible in the crop')
        db.add(PlateReview(id=uuid.uuid4().hex, detection_id=det.id, reviewer=REVIEWER,
                           action='verify' if status == 'verified' else 'unreadable',
                           previous_plate=det.plate_text, corrected_plate=det.verified_plate,
                           note=note, version=1, created_at=det.timestamp + timedelta(minutes=rng.randint(5, 240))))

    ordered = list(vehicles.values())
    for index, reason, days in WATCHLIST:
        plate = ordered[index % len(ordered)].plate_number
        if not plate or await db.get(BlacklistedVehicle, plate):
            continue
        expires = now + timedelta(days=days) if days else None
        after = {'plate_number': plate, 'reason': reason, 'expires_at': expires.isoformat() if expires else None}
        db.add(BlacklistedVehicle(plate_number=plate, reason=reason, expires_at=expires))
        db.add(WatchlistAudit(id=uuid.uuid4().hex, plate_number=plate, reviewer=REVIEWER, action='add',
                              reason=reason, before=None, after=after))

    crossings = 0
    for cam in await db.scalars(select(Camera).where(Camera.source == 'demo', Camera.camera_id.in_(LINE_CAMERAS))):
        cam.calibration = {'enabled': True, 'reference_width': 1920, 'reference_height': 1080, 'regions': [],
                           'lines': [{'id': 'stop_line', 'name': 'Stop line',
                                      'points': [{'x': 0.15, 'y': 0.62}, {'x': 0.85, 'y': 0.62}]}]}
        cam.calibration_version = 1
        for hour in range(48):
            at = now - timedelta(hours=48 - hour)
            peak = 2.2 if at.hour in (8, 9, 10, 17, 18, 19) else 0.4 if at.hour < 6 else 1.0
            for n in range(int(rng.randint(6, 14) * peak)):
                db.add(LineCrossing(
                    id=uuid.uuid4().hex, job_id=None, camera_id=cam.camera_id, track_id=f'demo_{hour}_{n}',
                    line_id='stop_line', line_name='Stop line',
                    direction=rng.choice(['negative_to_positive', 'positive_to_negative']),
                    vehicle_type=rng.choices(['car', 'motorcycle', 'truck', 'bus'], [0.6, 0.25, 0.08, 0.07])[0],
                    video_time=rng.uniform(0, 3600), observed_at=at + timedelta(seconds=rng.randint(0, 3599)),
                    calibration_version=1, source='demo'))
                crossings += 1

    alerts = list(await db.scalars(select(Alert).where(Alert.source == 'demo').order_by(Alert.created_at)))
    for alert in alerts[: len(alerts) // 2]:
        alert.acknowledged_at = (alert.created_at or now) + timedelta(minutes=rng.randint(3, 60))
        alert.acknowledged_by = REVIEWER
        if rng.random() < 0.5:
            alert.resolved_at = alert.acknowledged_at + timedelta(minutes=rng.randint(10, 180))

    await db.commit()
    print(f'Evidence on {len(detections)} detections ({len(images)} synthetic plate images); '
          f'reviews {counts}; watchlist {len(WATCHLIST)}; line crossings {crossings}; '
          f'alerts acknowledged {len(alerts) // 2} of {len(alerts)}.')


async def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    if command not in ('seed', 'clear'):
        sys.exit(__doc__)
    async with async_session_maker() as db:
        await (seed(db) if command == 'seed' else clear(db))


if __name__ == '__main__':
    asyncio.run(main())
