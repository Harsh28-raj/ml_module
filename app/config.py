import os
from pydantic_settings import BaseSettings
from pydantic import Field, field_validator

from app.database.url import normalize_database_url

class Settings(BaseSettings):
    STREAM_HOSTS: list[str] = []
    MAX_UPLOAD_BYTES: int = 250 * 1024 * 1024
    MAX_IMAGE_BYTES: int = Field(default=10 * 1024 * 1024, ge=1)
    MAX_IMAGE_PIXELS: int = Field(default=20_000_000, ge=1)
    MAX_UPLOAD_STORAGE_BYTES: int = Field(default=2 * 1024**3, ge=1)
    MIN_FREE_DISK_BYTES: int = Field(default=512 * 1024**2, ge=0)
    MAX_VIDEO_SECONDS: int = Field(default=600, ge=1, le=86400)
    MAX_DECODED_FRAMES: int = Field(default=18000, ge=1)
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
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
    
    # Auth. On hosts with an ephemeral disk (e.g. Render free tier) set these
    # so logins survive restarts; otherwise state/ files are used.
    SESSION_SECRET: str = ""
    AUTH_ACCOUNTS_JSON: str = ""
    # "none" is required when the frontend is served from a different site.
    COOKIE_SAMESITE: str = "lax"

    # ML Config. ML_ENABLED=false runs the API without loading torch/YOLO/OCR
    # (dashboard, search, review, reports still work; processing endpoints 503).
    ML_ENABLED: bool = True
    DEVICE: str = os.getenv("DEVICE", "auto")
    YOLO_MODEL_PATH: str = os.getenv("YOLO_MODEL_PATH", "models/best.pt")
    OCR_ENABLED: bool = os.getenv("OCR_ENABLED", "true").lower() == "true"
    OCR_PERSPECTIVE_ENABLED: bool = False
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
    PLATE_CHECK_INTERVAL_SECONDS: float = float(os.getenv("PLATE_CHECK_INTERVAL_SECONDS", 0.1))
    MAX_OCR_ATTEMPTS_PER_TRACK: int = int(os.getenv("MAX_OCR_ATTEMPTS_PER_TRACK", 12))

    RELIABLE_PLATE_CONF: float = float(os.getenv("RELIABLE_PLATE_CONF", 0.75))
    SEARCH_MATCH_COOLDOWN_SECONDS: float = float(os.getenv("SEARCH_MATCH_COOLDOWN_SECONDS", 2.0))
    MIN_PLATE_CONFIDENCE: float = float(os.getenv("MIN_PLATE_CONFIDENCE", 0.25))
    MIN_OCR_CROP_WIDTH: int = int(os.getenv("MIN_OCR_CROP_WIDTH", 30))
    MIN_OCR_CROP_HEIGHT: int = int(os.getenv("MIN_OCR_CROP_HEIGHT", 15))

    # Database connection limits. Without a connect timeout asyncpg waits 60 s
    # per attempt on an unreachable host; a statement timeout stops one stuck
    # query from holding a pooled connection forever.
    DB_CONNECT_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0)
    DB_COMMAND_TIMEOUT_SECONDS: float = Field(default=60.0, gt=0)
    DB_POOL_SIZE: int = Field(default=5, ge=1)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0)
    # Recycle before managed hosts (Neon, PgBouncer) drop idle connections.
    DB_POOL_RECYCLE_SECONDS: int = Field(default=300, ge=-1)
    
    @field_validator('DATABASE_URL')
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        # Accept Neon/Heroku style URLs (postgres://, sslmode=, channel_binding=).
        return normalize_database_url(value)

    class Config:
        env_file = ".env"
        # Ignore unknown keys rather than failing to construct Settings. Every
        # developer keeps their own .env and keys outlive the code that read
        # them; without this, one stale line stops the service from starting.
        extra = "ignore"
        # Run validators (e.g. DATABASE_URL normalisation) on defaults too.
        validate_default = True

settings = Settings()
