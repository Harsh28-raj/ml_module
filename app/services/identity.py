import uuid
from typing import Dict, Any, Tuple
import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from datetime import datetime, timezone
from dateutil.parser import isoparse
from app.database.models import Vehicle, Detection, VehicleEmbedding

class IdentityEngine:
    async def process_detection(self, session: AsyncSession, detection: Dict[str, Any]) -> Tuple[str, str]:
        """
        Process a new detection event and assign it to a vehicle identity.
        Returns: (vehicle_id, decision: 'MATCH' | 'UNCERTAIN' | 'NEW_VEHICLE')
        """
        plate = detection.get('plate', {}).get('text')
        plate_conf = detection.get('plate', {}).get('confidence') or 0.0
        reid = detection.get('reid', {}).get('embedding', [])
        source = detection.get('source', 'real')
        observed_at = isoparse(detection['timestamp']) if detection.get('timestamp') else datetime.now(timezone.utc)

        async def touch(vehicle):
            if vehicle.last_seen_at is None or observed_at >= vehicle.last_seen_at:
                vehicle.last_seen_at = observed_at
                vehicle.last_camera_id = detection.get('camera_id')
            await session.commit()
        
        # 1. Strong plate match (Threshold lowered since temporal consensus is robust)
        if plate and plate_conf > 0.4:
            result = await session.execute(select(Vehicle).where(Vehicle.plate_number == plate, Vehicle.source == source).limit(1))
            vehicle = result.scalar_one_or_none()
            if vehicle:
                await touch(vehicle)
                return vehicle.id, 'MATCH'

        # 2. Re-ID embedding similarity search (pgvector)
        if reid and len(reid) == 2048 and np.isfinite(reid).all() and np.linalg.norm(reid) > 0:
            embedding_array = np.array(reid, dtype=np.float32)
            result = await session.execute(
                select(VehicleEmbedding.vehicle_id)
                .join(Vehicle, Vehicle.id == VehicleEmbedding.vehicle_id)
                .where(Vehicle.source == source,
                       VehicleEmbedding.embedding.cosine_distance(embedding_array) <= 0.25)
                .where((Vehicle.plate_number.is_(None) | (Vehicle.plate_number == plate)) if plate else True)
                .order_by(VehicleEmbedding.embedding.cosine_distance(embedding_array))
                .limit(1)
            )
            best_vid = result.scalar_one_or_none()
            if best_vid:
                matched = await session.get(Vehicle, best_vid)
                await touch(matched)
                if plate and plate_conf > 0.3:
                    # Check if incoming confidence is the highest seen so far for this vehicle
                    max_conf_result = await session.execute(
                        select(func.max(Detection.plate_confidence))
                        .where(Detection.vehicle_id == best_vid)
                    )
                    max_conf = max_conf_result.scalar_one_or_none() or 0.0
                    
                    if plate_conf > max_conf:
                        v_result = await session.execute(select(Vehicle).where(Vehicle.id == best_vid))
                        vehicle = v_result.scalar_one_or_none()
                        if vehicle:
                            vehicle.plate_number = plate
                            await session.commit()
                            
                return best_vid, 'MATCH'

        # 3. No strong match, create new identity
        new_vehicle_id = f"veh_{uuid.uuid4().hex[:8]}"
        new_vehicle = Vehicle(
            id=new_vehicle_id,
            plate_number=plate if plate_conf > 0.3 else None,
            vehicle_type=detection.get('vehicle', {}).get('type'),
            first_seen_at=observed_at,
            last_seen_at=observed_at,
            last_camera_id=detection.get('camera_id'),
            source=detection.get('source', 'real')
        )
        session.add(new_vehicle)
        await session.commit()
        
        if reid and len(reid) == 2048 and np.isfinite(reid).all() and np.linalg.norm(reid) > 0:
            new_embedding = VehicleEmbedding(
                id=f"emb_{uuid.uuid4().hex[:8]}",
                vehicle_id=new_vehicle_id,
                embedding=np.array(reid, dtype=np.float32)
            )
            session.add(new_embedding)
            await session.commit()
            
        return new_vehicle_id, 'NEW_VEHICLE'

identity_engine = IdentityEngine()
