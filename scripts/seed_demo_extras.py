"""Fill the pages manage_demo.py leaves empty, on top of its demo rows.

    python scripts/seed_demo_extras.py seed    # after: python scripts/manage_demo.py reset
    python scripts/seed_demo_extras.py clear   # before: python scripts/manage_demo.py clear

Adds, for demo rows only (everything is source='demo', reviewer 'demo-seed'
or a 'Demo:' reason, so it stays separate from real data):
- 30 days of earlier demo sightings (detections and camera transitions with
  ids det_demoh_* / trans_demoh_*), weighted to Delhi rush hours, so
  analytics, evidence, reports and retention have history to show;
- plate evidence on every demo detection: a synthetic plate image labelled
  DEMO (not a camera crop), the OCR candidate, confidence and frame readings;
- review states: older sightings mostly verified, recent ones mostly pending
  for the OCR review queue, a few unreadable, each with a review history row;
  UP16OF8031's journey is fully verified so the verified-journey view works;
- watchlist entries whose reason starts with "Demo:", their audit rows, and
  watchlist-match alerts (alert_demoh_*) for their sightings;
- low-OCR and impossible-transition alerts for the history, acknowledged and
  resolved states with alert history rows, older alerts mostly closed;
- a counting line on every demo camera with 48 hours of line crossings;
- one demo camera marked degraded so camera health shows a mix.

`clear` removes everything above and resets demo detections, so
manage_demo.py clear can then delete them (plate_reviews would block it).
Run with DATABASE_URL set in the shell to target a hosted database.
"""
import asyncio
import base64
import io
import math
import random
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from sqlalchemy import delete, func, or_, select, update

from app.database.database import async_session_maker
from app.database.models import (
    Alert,
    AlertAction,
    BlacklistedVehicle,
    Camera,
    CameraTransition,
    Detection,
    LineCrossing,
    PlateReview,
    Vehicle,
    WatchlistAudit,
)

REVIEWER = 'demo-seed'
HISTORY_DAYS = 30
JOURNEY_PLATE = 'UP16OF8031'
DEGRADED_CAMERA = 'CAM_06'
IST = timedelta(hours=5, minutes=30)
WATCHLIST = [  # (index into demo vehicles, reason, expires in days or None)
    (3, 'Demo: reported stolen', None),
    (11, 'Demo: unpaid challans', 30),
    (19, 'Demo: suspect vehicle in an open case', 7),
]
ROUTES = [  # neighbouring demo cameras, as in manage_demo.py
    ['CAM_01', 'CAM_02', 'CAM_03', 'CAM_04'],
    ['CAM_02', 'CAM_05', 'CAM_06'],
    ['CAM_03', 'CAM_04', 'CAM_07', 'CAM_08'],
    ['CAM_08', 'CAM_07', 'CAM_05', 'CAM_02'],
    ['CAM_06', 'CAM_07', 'CAM_08', 'CAM_04', 'CAM_03', 'CAM_02'],
    ['CAM_01', 'CAM_08'],
    ['CAM_04', 'CAM_05', 'CAM_06'],
]
# Relative traffic by local (IST) hour: morning and evening peaks, quiet nights.
HOUR_WEIGHTS = [1, 0.6, 0.4, 0.4, 0.6, 1.2, 2.5, 4.5, 7, 8, 6.5, 5, 4.8, 4.6, 4.8, 5.2,
                6, 7.5, 8.5, 8, 6, 4, 2.5, 1.5]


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
    plate_font, size = PLATE_FONT, 30
    while size > 12 and draw.textlength(plate, font=plate_font) > 168:  # fit between the IND strip and the edge
        size -= 1
        plate_font = font(size)
    width = draw.textlength(plate, font=plate_font)
    draw.text((24 + (172 - width) / 2, 28), plate, fill=(15, 15, 15), font=plate_font, anchor='lm')
    draw.text((160, 42), 'DEMO', fill=(200, 30, 30), font=TAG_FONT)
    image = image.rotate(rng.uniform(-4, 4), expand=False, fillcolor=(90, 90, 90))
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.1)))
    buffer = io.BytesIO()
    image.save(buffer, 'JPEG', quality=70)
    return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def misread(plate, rng):
    """A plausible OCR confusion of one character."""
    swaps = {'0': 'O', 'O': '0', '1': 'I', 'I': '1', '8': 'B', 'B': '8', '5': 'S', 'S': '5', '2': 'Z', 'Z': '2'}
    spots = [i for i, ch in enumerate(plate) if ch in swaps] or [len(plate) - 1]
    i = rng.choice(spots)
    return plate[:i] + swaps.get(plate[i], rng.choice('08BIZ')) + plate[i + 1:]


def haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def trip_start(now, rng):
    """A UTC time 2..HISTORY_DAYS days ago whose IST hour follows HOUR_WEIGHTS."""
    day = (now + IST).date() - timedelta(days=rng.randint(2, HISTORY_DAYS))
    hour = rng.choices(range(24), HOUR_WEIGHTS)[0]
    local = datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), rng.randint(0, 59), tzinfo=UTC)
    return local - IST


async def clear(db):
    # Includes actions taken by real users on the site: they would block manage_demo.py reset.
    demo_alerts = select(Alert.id).where(Alert.source == 'demo')
    await db.execute(delete(AlertAction).where(or_(AlertAction.reviewer == REVIEWER,
                                                   AlertAction.alert_id.in_(demo_alerts))))
    await db.execute(delete(Alert).where(Alert.source == 'demo', Alert.id.like('alert_demoh_%')))
    demo_ids = select(Detection.id).where(Detection.source == 'demo')
    await db.execute(delete(PlateReview).where(PlateReview.detection_id.in_(demo_ids)))
    await db.execute(delete(CameraTransition).where(CameraTransition.source == 'demo',
                                                    CameraTransition.id.like('trans_demoh_%')))
    await db.execute(delete(Detection).where(Detection.source == 'demo', Detection.id.like('det_demoh_%')))
    await db.execute(update(Detection).where(Detection.source == 'demo').values(
        plate_evidence=None, verified_plate=None, review_status='pending', review_version=0))
    await db.execute(delete(LineCrossing).where(LineCrossing.source == 'demo'))
    await db.execute(update(Camera).where(Camera.source == 'demo').values(
        calibration=None, calibration_version=0, status='online'))
    plates = select(BlacklistedVehicle.plate_number).where(BlacklistedVehicle.reason.like('Demo:%'))
    await db.execute(delete(WatchlistAudit).where(WatchlistAudit.reviewer == REVIEWER))
    await db.execute(delete(BlacklistedVehicle).where(BlacklistedVehicle.plate_number.in_(plates)))
    await db.execute(update(Alert).where(Alert.source == 'demo').values(
        acknowledged_at=None, acknowledged_by=None, resolved_at=None))
    await db.commit()
    print('Demo extras cleared.')


async def seed_history(db, rng, now, vehicles, cameras):
    """Earlier trips for every demo vehicle except the journey plate."""
    detections, alerts, transitions = [], [], 0
    n = 0
    for vehicle in vehicles:
        if vehicle.plate_number == JOURNEY_PLATE:
            continue
        for _ in range(rng.randint(3, 8)):
            route = rng.choice(ROUTES)
            if rng.random() < 0.3:
                start = rng.randrange(len(route) - 1)
                route = route[start:start + 2]
            at = trip_start(now, rng)
            previous = None
            for cam_id in route:
                if previous:
                    hop_km = haversine_km(cameras[previous[0]], cameras[cam_id])
                    impossible = rng.random() < 0.03
                    seconds = rng.uniform(8, 20) if impossible else hop_km / rng.uniform(18, 42) * 3600
                    at = previous[1] + timedelta(seconds=seconds)
                n += 1
                truth = vehicle.plate_number
                text, conf = truth, rng.uniform(0.78, 0.99)
                if rng.random() < 0.12:
                    text, conf = misread(truth, rng), rng.uniform(0.42, 0.72)
                det = Detection(
                    id=f'det_demoh_{n:05d}', event_id=f'evt_demoh_{n:05d}', vehicle_id=vehicle.id,
                    camera_id=cam_id, track_id=f'track_{cam_id}_{rng.randint(100, 999)}', timestamp=at,
                    frame_id=f'frame_{rng.randint(0, 900)}', plate_text=text, plate_confidence=conf,
                    vehicle_type=vehicle.vehicle_type, vehicle_color=vehicle.color,
                    detection_confidence=rng.uniform(0.72, 0.98), source='demo',
                    bbox={'x': rng.randint(10, 400), 'y': rng.randint(10, 300), 'w': rng.randint(40, 70), 'h': 20})
                detections.append(det)
                if conf < 0.6:
                    alerts.append(Alert(
                        id=f'alert_demoh_{len(alerts):04d}', vehicle_id=vehicle.id, camera_id=cam_id,
                        type='LOW_OCR_CONFIDENCE', severity='LOW' if conf >= 0.5 else 'MEDIUM',
                        message=f'Low OCR confidence ({conf:.2f}) for plate {text}', source='demo',
                        created_at=at + timedelta(seconds=2)))
                if previous:
                    transitions += 1
                    travel = (at - previous[1]).total_seconds()
                    speed = hop_km / (travel / 3600) if travel > 0 else 0
                    db.add(CameraTransition(
                        id=f'trans_demoh_{transitions:05d}', vehicle_id=vehicle.id, from_camera_id=previous[0],
                        to_camera_id=cam_id, entered_at=previous[1], exited_at=at, travel_time=travel,
                        distance=hop_km, estimated_speed=speed, confidence=rng.uniform(0.75, 0.98),
                        impossible_transition=1 if speed > 160 else 0, source='demo'))
                    if speed > 160:
                        alerts.append(Alert(
                            id=f'alert_demoh_{len(alerts):04d}', vehicle_id=vehicle.id, camera_id=cam_id,
                            type='IMPOSSIBLE_TRANSITION', severity='HIGH',
                            message=f'Impossible transition detected: {speed:.1f} km/h between {previous[0]} and {cam_id}',
                            metadata_json={'from_camera': previous[0], 'to_camera': cam_id,
                                           'speed': speed, 'distance': hop_km},
                            source='demo', created_at=at + timedelta(seconds=2)))
                previous = (cam_id, at)
            vehicle.first_seen_at = min(vehicle.first_seen_at or at, at)
    db.add_all(detections)
    db.add_all(alerts)
    await db.flush()
    return len(detections), transitions, len(alerts)


def review_status(det, truth, now, rng):
    if det.plate_text and truth == JOURNEY_PLATE:
        return 'verified'
    age_days = (now - det.timestamp).total_seconds() / 86400
    exact = det.plate_text == truth
    roll = rng.random()
    if roll > 0.96:
        return 'unreadable'
    if age_days > 3:  # the review team has worked through older sightings
        return 'verified' if roll < 0.85 else 'pending'
    if exact and (det.plate_confidence or 0) >= 0.8 and roll < 0.5:
        return 'verified'
    if not exact and roll < 0.3:
        return 'verified'
    return 'pending'


def frame_readings(det, truth, rng):
    frame = rng.randint(30, 900)
    readings = []
    for step in range(rng.randint(3, 5)):
        good = rng.random() < 0.7
        readings.append({'frame_number': frame + step * rng.randint(2, 6),
                         'ocr_text': truth if good else misread(truth, rng),
                         'ocr_confidence': round(rng.uniform(0.75, 0.98) if good else rng.uniform(0.35, 0.7), 3)})
    readings.append({'frame_number': frame + 30, 'ocr_text': det.plate_text,
                     'ocr_confidence': round(det.plate_confidence or 0.5, 3)})
    return readings


async def seed(db):
    rng = random.Random(42)
    now = datetime.now(UTC)
    if await db.scalar(select(Detection.id).where(Detection.id.like('det_demoh_%')).limit(1)) or \
            await db.scalar(select(PlateReview.id).where(PlateReview.reviewer == REVIEWER).limit(1)):
        sys.exit('Demo extras already exist. Run clear first.')
    vehicle_list = list(await db.scalars(select(Vehicle).where(Vehicle.source == 'demo').order_by(Vehicle.id)))
    camera_list = list(await db.scalars(select(Camera).where(Camera.source == 'demo').order_by(Camera.camera_id)))
    if not vehicle_list or not await db.scalar(select(Detection.id).where(Detection.source == 'demo').limit(1)):
        sys.exit('No demo detections found. Run: python scripts/manage_demo.py reset')
    vehicles = {v.id: v for v in vehicle_list}
    cameras = {c.camera_id: (c.latitude, c.longitude) for c in camera_list}

    history, transitions, history_alerts = await seed_history(db, rng, now, vehicle_list, cameras)

    detections = list(await db.scalars(select(Detection).where(Detection.source == 'demo').order_by(Detection.timestamp)))
    images, counts = {}, {'verified': 0, 'unreadable': 0, 'pending': 0}
    for det in detections:
        vehicle = vehicles.get(det.vehicle_id)
        truth = vehicle.plate_number if vehicle and vehicle.plate_number else det.plate_text
        if truth and truth not in images:
            images[truth] = plate_image(truth, rng)
        det.plate_evidence = {'candidate_text': det.plate_text, 'confidence': det.plate_confidence,
                              'crop_image': images.get(truth), 'synthetic': True,
                              'observations': frame_readings(det, truth, rng) if truth else []}
        status = review_status(det, truth, now, rng) if truth else 'unreadable'
        counts[status] += 1
        if status == 'pending':
            continue
        exact = det.plate_text == truth
        det.review_status, det.review_version = status, 1
        det.verified_plate = truth if status == 'verified' else None
        note = ('Demo seed: plate matches the evidence crop' if status == 'verified' and exact
                else 'Demo seed: corrected OCR misread from the crop' if status == 'verified'
                else 'Demo seed: plate not legible in the crop')
        reviewed_at = min(det.timestamp + timedelta(minutes=rng.randint(5, 240)), now)
        db.add(PlateReview(id=uuid.uuid4().hex, detection_id=det.id, reviewer=REVIEWER,
                           action='verify' if status == 'verified' else 'unreadable',
                           previous_plate=det.plate_text, corrected_plate=det.verified_plate,
                           note=note, version=1, created_at=reviewed_at))

    by_plate = {}
    for det in detections:
        vehicle = vehicles.get(det.vehicle_id)
        if vehicle:
            by_plate.setdefault(vehicle.plate_number, []).append(det)
    matches = 0
    for index, reason, days in WATCHLIST:
        vehicle = vehicle_list[index % len(vehicle_list)]
        plate = vehicle.plate_number
        if not plate or await db.get(BlacklistedVehicle, plate):
            continue
        expires = now + timedelta(days=days) if days else None
        listed_at = now - timedelta(days=HISTORY_DAYS + 2)
        after = {'plate_number': plate, 'reason': reason, 'expires_at': expires.isoformat() if expires else None}
        db.add(BlacklistedVehicle(plate_number=plate, reason=reason, expires_at=expires))
        db.add(WatchlistAudit(id=uuid.uuid4().hex, plate_number=plate, reviewer=REVIEWER, action='add',
                              reason=reason, before=None, after=after, created_at=listed_at))
        for det in by_plate.get(plate, [])[-4:]:  # the latest sightings raised a match
            matches += 1
            human = det.review_status == 'verified'
            db.add(Alert(id=f'alert_demoh_wl_{matches:03d}', vehicle_id=vehicle.id, camera_id=det.camera_id,
                         type='BLACKLISTED_VEHICLE', severity='CRITICAL',
                         message=f'Watchlist plate match {plate}: {reason}', source='demo',
                         metadata_json={'plate': plate, 'event_id': det.event_id,
                                        'verification': 'human' if human else 'automatic_consensus'},
                         created_at=det.timestamp + timedelta(seconds=3)))

    crossings = []
    for cam in camera_list:
        cam.calibration = {'enabled': True, 'reference_width': 1920, 'reference_height': 1080, 'regions': [],
                           'lines': [{'id': 'stop_line', 'name': 'Stop line',
                                      'points': [{'x': 0.15, 'y': 0.62}, {'x': 0.85, 'y': 0.62}]}]}
        cam.calibration_version = 1
        if cam.camera_id == DEGRADED_CAMERA:
            cam.status = 'degraded'
        for hour in range(48):
            at = now - timedelta(hours=48 - hour)
            weight = HOUR_WEIGHTS[(at + IST).hour] / 5
            for k in range(int(rng.randint(6, 14) * weight)):
                crossings.append(LineCrossing(
                    id=uuid.uuid4().hex, job_id=None, camera_id=cam.camera_id, track_id=f'demo_{hour}_{k}',
                    line_id='stop_line', line_name='Stop line',
                    direction=rng.choice(['negative_to_positive', 'positive_to_negative']),
                    vehicle_type=rng.choices(['car', 'motorcycle', 'truck', 'bus'], [0.6, 0.25, 0.08, 0.07])[0],
                    video_time=rng.uniform(0, 3600), observed_at=at + timedelta(seconds=rng.randint(0, 3599)),
                    calibration_version=1, source='demo'))
    db.add_all(crossings)
    await db.flush()

    # Older alerts were handled by operators; the last day's are mostly open.
    alerts = list(await db.scalars(select(Alert).where(Alert.source == 'demo').order_by(Alert.created_at)))
    acknowledged = resolved = 0
    for alert in alerts:
        created = alert.created_at or now
        age_hours = (now - created).total_seconds() / 3600
        if rng.random() > (0.95 if age_hours > 72 else 0.6 if age_hours > 24 else 0.2):
            continue
        alert.acknowledged_at = min(created + timedelta(minutes=rng.randint(3, 60)), now)
        alert.acknowledged_by = REVIEWER
        db.add(AlertAction(id=uuid.uuid4().hex, alert_id=alert.id, reviewer=REVIEWER, action='acknowledge',
                           created_at=alert.acknowledged_at))
        acknowledged += 1
        if rng.random() < (0.9 if age_hours > 72 else 0.4):
            alert.resolved_at = min(alert.acknowledged_at + timedelta(minutes=rng.randint(10, 180)), now)
            db.add(AlertAction(id=uuid.uuid4().hex, alert_id=alert.id, reviewer=REVIEWER, action='resolve',
                               created_at=alert.resolved_at))
            resolved += 1

    await db.commit()
    total = await db.scalar(select(func.count()).select_from(Detection).where(Detection.source == 'demo'))
    print(f'History: {history} detections, {transitions} transitions, {history_alerts} alerts over '
          f'{HISTORY_DAYS} days. Evidence on {total} detections ({len(images)} synthetic plate images); '
          f'reviews {counts}; watchlist {len(WATCHLIST)} with {matches} match alerts; '
          f'line crossings {len(crossings)}; alerts acknowledged {acknowledged}, resolved {resolved} '
          f'of {len(alerts)}.')


async def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    if command not in ('seed', 'clear'):
        sys.exit(__doc__)
    async with async_session_maker() as db:
        await (seed(db) if command == 'seed' else clear(db))


if __name__ == '__main__':
    asyncio.run(main())
