"""Camera regions, counting lines and replay-safe crossing records."""
from alembic import op
import sqlalchemy as sa

revision = '261207_calibration'
down_revision = '261207_plate_reviews'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('cameras', sa.Column('calibration', sa.JSON(), nullable=True))
    op.add_column('cameras', sa.Column('calibration_version', sa.Integer(), server_default='0', nullable=False))
    op.create_table('line_crossings',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('job_id', sa.String(), nullable=True),
        sa.Column('camera_id', sa.String(), nullable=False),
        sa.Column('track_id', sa.String(), nullable=False),
        sa.Column('line_id', sa.String(), nullable=False),
        sa.Column('line_name', sa.String(), nullable=False),
        sa.Column('direction', sa.String(), nullable=False),
        sa.Column('vehicle_type', sa.String(), nullable=True),
        sa.Column('video_time', sa.Float(), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('calibration_version', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(), nullable=False))
    for column in ['job_id', 'camera_id', 'observed_at']:
        op.create_index('ix_line_crossings_' + column, 'line_crossings', [column])


def downgrade():
    op.drop_table('line_crossings')
    op.drop_column('cameras', 'calibration_version')
    op.drop_column('cameras', 'calibration')
