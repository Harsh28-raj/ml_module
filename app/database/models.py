from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey, JSON, Enum
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from pgvector.sqlalchemy import Vector
import enum

from app.database.database import Base



class BlacklistedVehicle(Base):
    __tablename__ = "blacklisted_vehicles"
    plate_number = Column(String, primary_key=True)
    reason = Column(String, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)


class WatchlistAudit(Base):
    __tablename__ = 'watchlist_audit'
    id = Column(String, primary_key=True)
    plate_number = Column(String, nullable=False, index=True)
    reviewer = Column(String, nullable=False)
    action = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    before = Column(JSON, nullable=True)
    after = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AlertAction(Base):
    __tablename__ = 'alert_actions'
    id = Column(String, primary_key=True)
    alert_id = Column(String, ForeignKey('alerts.id'), nullable=False, index=True)
    reviewer = Column(String, nullable=False)
    action = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Camera(Base):
    __tablename__ = "cameras"
    id = Column(String, primary_key=True)
    camera_id = Column(String, unique=True, index=True)
    name = Column(String)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    location = Column(String, nullable=True)
    status = Column(String, default="offline")
    stream_url = Column(String, nullable=True)
    calibration = Column(JSON, nullable=True)
    calibration_version = Column(Integer, nullable=False, default=0, server_default='0')
    source = Column(String, default="real")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

class Vehicle(Base):
    __tablename__ = "vehicles"
    id = Column(String, primary_key=True)
    plate_number = Column(String, nullable=True, index=True)
    vehicle_type = Column(String)
    color = Column(String, nullable=True)
    make = Column(String, nullable=True)
    model = Column(String, nullable=True)
    first_seen_at = Column(DateTime(timezone=True), server_default=func.now())
    last_seen_at = Column(DateTime(timezone=True))
    last_camera_id = Column(String, nullable=True)
    status = Column(String, default="active")
    source = Column(String, default="real")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    detections = relationship("Detection", back_populates="vehicle")
    embeddings = relationship("VehicleEmbedding", back_populates="vehicle")


class LineCrossing(Base):
    __tablename__ = 'line_crossings'
    id = Column(String, primary_key=True)
    job_id = Column(String, nullable=True, index=True)
    camera_id = Column(String, nullable=False, index=True)
    track_id = Column(String, nullable=False)
    line_id = Column(String, nullable=False)
    line_name = Column(String, nullable=False)
    direction = Column(String, nullable=False)
    vehicle_type = Column(String, nullable=True)
    video_time = Column(Float, nullable=False)
    observed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    calibration_version = Column(Integer, nullable=False)
    source = Column(String, nullable=False)

class Detection(Base):
    __tablename__ = "detections"
    id = Column(String, primary_key=True)
    event_id = Column(String, unique=True, index=True)
    vehicle_id = Column(String, ForeignKey("vehicles.id"), nullable=True, index=True)
    camera_id = Column(String, index=True)
    track_id = Column(String, index=True)
    timestamp = Column(DateTime(timezone=True), index=True)
    frame_id = Column(String)
    plate_text = Column(String, nullable=True)
    plate_confidence = Column(Float, nullable=True)
    plate_evidence = Column(JSON, nullable=True)
    verified_plate = Column(String, nullable=True)
    review_status = Column(String, nullable=False, default='pending', server_default='pending', index=True)
    review_version = Column(Integer, nullable=False, default=0, server_default='0')
    vehicle_type = Column(String)
    vehicle_color = Column(String, nullable=True)
    detection_confidence = Column(Float)
    source = Column(String, default="real")
    bbox = Column(JSON)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    vehicle = relationship("Vehicle", back_populates="detections")


class PlateReview(Base):
    __tablename__ = 'plate_reviews'
    id = Column(String, primary_key=True)
    detection_id = Column(String, ForeignKey('detections.id'), nullable=False, index=True)
    reviewer = Column(String, nullable=False)
    action = Column(String, nullable=False)
    previous_plate = Column(String, nullable=True)
    corrected_plate = Column(String, nullable=True)
    note = Column(String, nullable=False)
    version = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class VehicleEmbedding(Base):
    __tablename__ = "vehicle_embeddings"
    id = Column(String, primary_key=True)
    vehicle_id = Column(String, ForeignKey("vehicles.id"), index=True)
    camera_id = Column(String)
    detection_id = Column(String, ForeignKey("detections.id"))
    embedding = Column(Vector(2048))  # Match ResNet50 extraction
    model_version = Column(String)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    vehicle = relationship("Vehicle", back_populates="embeddings")

class TrajectoryEvent(Base):
    __tablename__ = "trajectory_events"
    id = Column(String, primary_key=True)
    vehicle_id = Column(String, index=True)
    camera_id = Column(String)
    timestamp = Column(DateTime(timezone=True))
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    sequence_number = Column(Integer)
    dwell_time = Column(Float, nullable=True)
    source = Column(String, default="real")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class CameraTransition(Base):
    __tablename__ = "camera_transitions"
    id = Column(String, primary_key=True)
    vehicle_id = Column(String, index=True)
    from_camera_id = Column(String)
    to_camera_id = Column(String)
    entered_at = Column(DateTime(timezone=True))
    exited_at = Column(DateTime(timezone=True))
    travel_time = Column(Float, nullable=True)
    distance = Column(Float, nullable=True)
    estimated_speed = Column(Float, nullable=True)
    confidence = Column(Float)
    impossible_transition = Column(Integer, default=0) # SQLite boolean fallback or boolean
    source = Column(String, default="real")

class Alert(Base):
    __tablename__ = "alerts"
    id = Column(String, primary_key=True)
    vehicle_id = Column(String, nullable=True, index=True)
    camera_id = Column(String, nullable=True)
    type = Column(String)
    severity = Column(String)
    message = Column(String)
    metadata_json = Column(JSON, nullable=True)
    source = Column(String, default="real")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_by = Column(String, nullable=True)
    

