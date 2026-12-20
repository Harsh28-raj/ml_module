"""Create the blacklist used by alert processing."""
from alembic import op
import sqlalchemy as sa

revision = '261206_blacklist'
down_revision = '234af7735192'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('blacklisted_vehicles',
                    sa.Column('plate_number', sa.String(), primary_key=True),
                    sa.Column('reason', sa.String(), nullable=False))


def downgrade():
    op.drop_table('blacklisted_vehicles')
