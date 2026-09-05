# SIH26-26127 Unified Architecture

## Overview
The platform is a unified Python backend built on FastAPI that integrates a multi-camera ML pipeline directly into the application space.

## Components
1. **API Layer (FastAPI)**: Serves REST endpoints for configuration, status, alerts, vehicles, and WebSocket endpoints for realtime events.
2. **ML Pipeline (PyTorch/YOLO/EasyOCR/ResNet)**: Synchronous inference layer wrapped by an orchestrator (`MLPipeline`), executed inside the FastAPI `lifespan`.
3. **Event Bus**: Internal pub-sub that decouples inference from state management.
4. **Identity Engine**: Re-ID matching using pgvector embeddings and PostgreSQL tables.
5. **Trajectory Engine**: Computes spatial-temporal paths from raw tracks.
6. **Analytics & Alerts Engine**: Computes high-level aggregated data and triggers system warnings.

## Deployment
PostgreSQL with `pgvector` serves as the sole source of truth.
Redis is used for live state/caching.
There are NO node.js or separated microservices.

## Dependencies
- FastAPI
- SQLAlchemy + asyncpg
- Alembic
- passlib & python-jose
- torch, torchvision
- opencv-python-headless
- ultralytics
- easyocr
