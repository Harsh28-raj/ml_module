import os
from dotenv import load_dotenv
load_dotenv('.env')
from sqlalchemy import create_engine, text

db_url = os.getenv('DATABASE_URL')
sync_url = db_url.replace('+asyncpg', '')
if 'ssl=require' in sync_url:
    sync_url = sync_url.replace('ssl=require', 'sslmode=require')
elif 'ssl=' in sync_url:
    sync_url = sync_url.replace('ssl=', 'sslmode=')

print(f"Connecting to database...")
engine = create_engine(sync_url, isolation_level="AUTOCOMMIT")

steps = [
    ("vector extension", "CREATE EXTENSION IF NOT EXISTS vector;"),
    
    # 1. Cameras
    ("cameras columns", """
        ALTER TABLE cameras ADD COLUMN IF NOT EXISTS camera_id VARCHAR;
        ALTER TABLE cameras ADD COLUMN IF NOT EXISTS location VARCHAR;
        ALTER TABLE cameras ADD COLUMN IF NOT EXISTS stream_url VARCHAR;
        ALTER TABLE cameras ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT now();
        ALTER TABLE cameras ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;
    """),
    ("cameras backfill", "UPDATE cameras SET camera_id = id WHERE camera_id IS NULL;"),
    ("cameras index", "CREATE UNIQUE INDEX IF NOT EXISTS ix_cameras_camera_id ON cameras (camera_id);"),

    # 2. Vehicles
    ("vehicles add id column", """
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS id VARCHAR DEFAULT gen_random_uuid()::text;
    """),
    ("vehicles populate null ids", """
        UPDATE vehicles SET id = gen_random_uuid()::text WHERE id IS NULL;
    """),
    ("vehicles drop old pkey constraint and add new pkey", """
        DO $$
        DECLARE
            pk_name VARCHAR;
        BEGIN
            SELECT conname INTO pk_name
            FROM pg_constraint c
            JOIN pg_class t ON c.conrelid = t.oid
            WHERE t.relname = 'vehicles' AND c.contype = 'p';
            
            IF pk_name IS NOT NULL THEN
                EXECUTE 'ALTER TABLE vehicles DROP CONSTRAINT ' || quote_ident(pk_name) || ' CASCADE';
            END IF;
        END $$;
        
        ALTER TABLE vehicles ADD PRIMARY KEY (id);
        ALTER TABLE vehicles ADD CONSTRAINT uq_vehicles_id UNIQUE (id);
    """),

    ("vehicles additional columns", """
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS plate_number VARCHAR;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS vehicle_type VARCHAR;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS color VARCHAR;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS make VARCHAR;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS model VARCHAR;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS first_seen_at TIMESTAMPTZ DEFAULT now();
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS last_camera_id VARCHAR;
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS status VARCHAR DEFAULT 'active';
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS source VARCHAR DEFAULT 'real';
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT now();
        ALTER TABLE vehicles ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ;
    """),
    ("vehicles backfill plate_number", """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='vehicles' AND column_name='plateNumber') THEN
                UPDATE vehicles SET plate_number = "plateNumber" WHERE plate_number IS NULL;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='vehicles' AND column_name='vehicleType') THEN
                UPDATE vehicles SET vehicle_type = "vehicleType" WHERE vehicle_type IS NULL;
            END IF;
        END $$;
    """),
    ("vehicles index", "CREATE INDEX IF NOT EXISTS ix_vehicles_plate_number ON vehicles (plate_number);"),

    # 3. Detections
    ("detections columns", """
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS event_id VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS vehicle_id VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS camera_id VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS track_id VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS frame_id VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS plate_text VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS plate_confidence FLOAT;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS vehicle_type VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS vehicle_color VARCHAR;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS detection_confidence FLOAT;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS source VARCHAR DEFAULT 'real';
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS bbox JSON;
        ALTER TABLE detections ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ DEFAULT now();
    """),

    ("detections backfill", """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='detections' AND column_name='plateNumber') THEN
                UPDATE detections SET plate_text = "plateNumber" WHERE plate_text IS NULL;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='detections' AND column_name='cameraId') THEN
                UPDATE detections SET camera_id = "cameraId" WHERE camera_id IS NULL;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='detections' AND column_name='confidence') THEN
                UPDATE detections SET detection_confidence = "confidence" WHERE detection_confidence IS NULL;
            END IF;
        END $$;
    """),
    ("detections indexes", """
        CREATE INDEX IF NOT EXISTS ix_detections_event_id ON detections (event_id);
        CREATE INDEX IF NOT EXISTS ix_detections_vehicle_id ON detections (vehicle_id);
        CREATE INDEX IF NOT EXISTS ix_detections_camera_id ON detections (camera_id);
        CREATE INDEX IF NOT EXISTS ix_detections_track_id ON detections (track_id);
    """),

    # 4. Tables
    ("vehicle_embeddings table", """
        CREATE TABLE IF NOT EXISTS vehicle_embeddings (
            id VARCHAR PRIMARY KEY,
            vehicle_id VARCHAR REFERENCES vehicles(id),
            camera_id VARCHAR,
            detection_id VARCHAR REFERENCES detections(id),
            embedding vector(2048),
            model_version VARCHAR,
            created_at TIMESTAMPTZ DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_vehicle_embeddings_vehicle_id ON vehicle_embeddings (vehicle_id);
    """),
    ("alerts table", """
        CREATE TABLE IF NOT EXISTS alerts (
            id VARCHAR PRIMARY KEY,
            vehicle_id VARCHAR,
            camera_id VARCHAR,
            type VARCHAR,
            severity VARCHAR,
            message VARCHAR,
            metadata_json JSON,
            source VARCHAR DEFAULT 'real',
            created_at TIMESTAMPTZ DEFAULT now(),
            resolved_at TIMESTAMPTZ
        );
        CREATE INDEX IF NOT EXISTS ix_alerts_vehicle_id ON alerts (vehicle_id);
    """),
    ("trajectory_events table", """
        CREATE TABLE IF NOT EXISTS trajectory_events (
            id VARCHAR PRIMARY KEY,
            vehicle_id VARCHAR,
            camera_id VARCHAR,
            timestamp TIMESTAMPTZ,
            latitude FLOAT,
            longitude FLOAT,
            sequence_number INTEGER,
            dwell_time FLOAT,
            source VARCHAR DEFAULT 'real',
            created_at TIMESTAMPTZ DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_trajectory_events_vehicle_id ON trajectory_events (vehicle_id);
    """),
    ("camera_transitions table", """
        CREATE TABLE IF NOT EXISTS camera_transitions (
            id VARCHAR PRIMARY KEY,
            vehicle_id VARCHAR,
            from_camera_id VARCHAR,
            to_camera_id VARCHAR,
            entered_at TIMESTAMPTZ,
            exited_at TIMESTAMPTZ,
            travel_time FLOAT,
            distance FLOAT,
            estimated_speed FLOAT,
            confidence FLOAT,
            source VARCHAR DEFAULT 'real',
            created_at TIMESTAMPTZ DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_camera_transitions_vehicle_id ON camera_transitions (vehicle_id);
    """),
    ("alembic_version table", """
        CREATE TABLE IF NOT EXISTS alembic_version (
            version_num VARCHAR(32) NOT NULL,
            CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
        );
        DELETE FROM alembic_version;
        INSERT INTO alembic_version (version_num) VALUES ('59cbfbcf8b24');
    """)
]

with engine.connect() as conn:
    for name, sql in steps:
        print(f"Executing: {name}...", flush=True)
        try:
            conn.execute(text(sql))
            print(f"  [OK] {name}", flush=True)
        except Exception as e:
            print(f"  [ERROR] {name}: {e}", flush=True)

print("\n--- ALL MIGRATIONS FINISHED ---", flush=True)
