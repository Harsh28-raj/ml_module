import uuid
from typing import Dict, Any, Tuple
import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from app.database.models import Vehicle, Detection, VehicleEmbedding

class IdentityEngine:
    async def process_detection(self, session: AsyncSession, detection: Dict[str, Any]) -> Tuple[str, str]:
        """
        Process a new detection event and assign it to a vehicle identity.
        Returns: (vehicle_id, decision: 'MATCH' | 'UNCERTAIN' | 'NEW_VEHICLE')
        """
        plate = detection.get('plate', {}).get('text')
        plate_conf = detection.get('plate', {}).get('confidence', 0.0)
        reid = detection.get('reid_embedding', [])
        
        # 1. Strong plate match
        if plate and plate_conf > 0.8:
            result = await session.execute(select(Vehicle).where(Vehicle.plate_number == plate).limit(1))
            vehicle = result.scalar_one_or_none()
            if vehicle:
                return vehicle.id, 'MATCH'

        # 2. Re-ID embedding similarity search (pgvector)
        if reid and len(reid) == 2048:
            # Requires pgvector <->> operator or cosine similarity
            # SELECT vehicle_id FROM vehicle_embeddings ORDER BY embedding <=> :reid LIMIT 1
            embedding_array = np.array(reid, dtype=np.float32)
            # Using pgvector cosine distance: Vector.cosine_distance
            result = await session.execute(
                select(VehicleEmbedding.vehicle_id)
                .order_by(VehicleEmbedding.embedding.cosine_distance(embedding_array))
                .limit(1)
            )
            best_vid = result.scalar_one_or_none()
            if best_vid:
                # We would normally query the distance to threshold it.
                # Assuming match if we get here for now (in full implementation, we add thresholding)
                return best_vid, 'MATCH'

        # 3. No strong match, create new identity
        new_vehicle_id = f"veh_{uuid.uuid4().hex[:8]}"
        new_vehicle = Vehicle(
            id=new_vehicle_id,
            plate_number=plate if plate_conf > 0.5 else None,
            vehicle_type=detection.get('vehicle', {}).get('type')
        )
        session.add(new_vehicle)
        await session.commit()
        
        if reid and len(reid) == 2048:
            new_embedding = VehicleEmbedding(
                id=f"emb_{uuid.uuid4().hex[:8]}",
                vehicle_id=new_vehicle_id,
                embedding=np.array(reid, dtype=np.float32)
            )
            session.add(new_embedding)
            await session.commit()
            
        return new_vehicle_id, 'NEW_VEHICLE'

identity_engine = IdentityEngine()
