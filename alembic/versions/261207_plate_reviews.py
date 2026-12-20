"""Preserve OCR evidence and append-only human review history."""
from alembic import op
import sqlalchemy as sa

revision = '261207_plate_reviews'
down_revision = '261206_blacklist'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('detections', sa.Column('plate_evidence', sa.JSON(), nullable=True))
    op.add_column('detections', sa.Column('verified_plate', sa.String(), nullable=True))
    op.add_column('detections', sa.Column('review_status', sa.String(), server_default='pending', nullable=False))
    op.add_column('detections', sa.Column('review_version', sa.Integer(), server_default='0', nullable=False))
    op.create_index('ix_detections_review_status', 'detections', ['review_status'])
    op.create_table('plate_reviews',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('detection_id', sa.String(), sa.ForeignKey('detections.id'), nullable=False),
        sa.Column('reviewer', sa.String(), nullable=False),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('previous_plate', sa.String(), nullable=True),
        sa.Column('corrected_plate', sa.String(), nullable=True),
        sa.Column('note', sa.String(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_plate_reviews_detection_id', 'plate_reviews', ['detection_id'])


def downgrade():
    op.drop_table('plate_reviews')
    op.drop_index('ix_detections_review_status', table_name='detections')
    for column in ['review_version', 'review_status', 'verified_plate', 'plate_evidence']:
        op.drop_column('detections', column)
