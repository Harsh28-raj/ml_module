import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    # App Config
    APP_ENV: str = os.getenv("APP_ENV", "development")
    APP_HOST: str = os.getenv("APP_HOST", "0.0.0.0")
    APP_PORT: int = int(os.getenv("APP_PORT", 8000))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    
    # DB & Cache
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", 
        "postgresql+asyncpg://postgres:postgres@localhost:5432/anpr"
    )
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    UPSTASH_REDIS_REST_URL: str = os.getenv("UPSTASH_REDIS_REST_URL", "")
    UPSTASH_REDIS_REST_TOKEN: str = os.getenv("UPSTASH_REDIS_REST_TOKEN", "")
    
    # ML Config
    DEVICE: str = os.getenv("DEVICE", "auto")
    YOLO_MODEL_PATH: str = os.getenv("YOLO_MODEL_PATH", "models/best.pt")
    OCR_ENABLED: bool = os.getenv("OCR_ENABLED", "true").lower() == "true"
    TRACKING_ENABLED: bool = os.getenv("TRACKING_ENABLED", "true").lower() == "true"
    REID_ENABLED: bool = os.getenv("REID_ENABLED", "true").lower() == "true"

    # Video processing. Sampling rate lives in VIDEO_PROCESS_FPS below.
    # MAX_FRAMES=0 means process until the video ends.
    PROCESS_EVERY_FRAME: bool = os.getenv("PROCESS_EVERY_FRAME", "true").lower() == "true"
    MAX_FRAMES: int = int(os.getenv("MAX_FRAMES", 0))
    
    # Data Mode
    DATA_MODE: str = os.getenv("DATA_MODE", "hybrid") # "real", "demo", "hybrid"
    # Video Optimization & Real-Time Event Thresholds (1 FPS for ultra-fast SIH judge demo)
    VIDEO_PROCESS_FPS: int = int(os.getenv("VIDEO_PROCESS_FPS", 1))
    PLATE_CHECK_INTERVAL_SECONDS: float = float(os.getenv("PLATE_CHECK_INTERVAL_SECONDS", 1.0))
    MAX_OCR_ATTEMPTS_PER_TRACK: int = int(os.getenv("MAX_OCR_ATTEMPTS_PER_TRACK", 2))

    RELIABLE_PLATE_CONF: float = float(os.getenv("RELIABLE_PLATE_CONF", 0.75))
    SEARCH_MATCH_COOLDOWN_SECONDS: float = float(os.getenv("SEARCH_MATCH_COOLDOWN_SECONDS", 2.0))
    MIN_PLATE_CONFIDENCE: float = float(os.getenv("MIN_PLATE_CONFIDENCE", 0.25))
    MIN_OCR_CROP_WIDTH: int = int(os.getenv("MIN_OCR_CROP_WIDTH", 30))
    MIN_OCR_CROP_HEIGHT: int = int(os.getenv("MIN_OCR_CROP_HEIGHT", 15))
    
    class Config:
        env_file = ".env"
        # Ignore unknown keys rather than failing to construct Settings. Every
        # developer keeps their own .env and keys outlive the code that read
        # them; without this, one stale line stops the service from starting.
        extra = "ignore"

settings = Settings()
