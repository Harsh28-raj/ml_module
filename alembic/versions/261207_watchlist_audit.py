"""Watchlist expiry/audit and acknowledged alert workflow."""
from alembic import op
import sqlalchemy as sa

revision = '261207_watchlist'
down_revision = '261207_calibration'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('blacklisted_vehicles', sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('alerts', sa.Column('acknowledged_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('alerts', sa.Column('acknowledged_by', sa.String(), nullable=True))
    op.create_table('watchlist_audit',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('plate_number', sa.String(), nullable=False),
        sa.Column('reviewer', sa.String(), nullable=False),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('reason', sa.String(), nullable=False),
        sa.Column('before', sa.JSON(), nullable=True), sa.Column('after', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_watchlist_audit_plate_number', 'watchlist_audit', ['plate_number'])
    op.create_table('alert_actions',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('alert_id', sa.String(), sa.ForeignKey('alerts.id'), nullable=False),
        sa.Column('reviewer', sa.String(), nullable=False), sa.Column('action', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_alert_actions_alert_id', 'alert_actions', ['alert_id'])


def downgrade():
    op.drop_table('alert_actions'); op.drop_table('watchlist_audit')
    op.drop_column('alerts', 'acknowledged_by'); op.drop_column('alerts', 'acknowledged_at')
    op.drop_column('blacklisted_vehicles', 'expires_at')
