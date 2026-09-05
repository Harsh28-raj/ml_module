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
    
    # ML Config
    DEVICE: str = os.getenv("DEVICE", "auto")
    YOLO_MODEL_PATH: str = os.getenv("YOLO_MODEL_PATH", "models/best.pt")
    OCR_ENABLED: bool = os.getenv("OCR_ENABLED", "true").lower() == "true"
    TRACKING_ENABLED: bool = os.getenv("TRACKING_ENABLED", "true").lower() == "true"
    REID_ENABLED: bool = os.getenv("REID_ENABLED", "true").lower() == "true"
    
    class Config:
        env_file = ".env"

settings = Settings()
