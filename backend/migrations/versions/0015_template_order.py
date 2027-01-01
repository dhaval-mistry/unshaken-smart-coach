"""Let each person put their templates in their own order."""

import sqlalchemy as sa
from alembic import op

revision = '0015_template_order'
down_revision = '0014_deletion_request'
branch_labels = None
depends_on = None


def upgrade():
    """Start with the order people see today: by name."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column('workout_templates', sa.Column('position', sa.Integer, nullable=False, server_default=sa.text('0')))
    op.execute("""
        UPDATE workout_templates SET position = numbered.position
        FROM (SELECT id, row_number() OVER (PARTITION BY owner_user_id ORDER BY name, id) AS position
              FROM workout_templates WHERE template_type = 'personal') AS numbered
        WHERE workout_templates.id = numbered.id
    """)


def downgrade():
    """Only the chosen order is lost. Lists are by name again."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_column('workout_templates', 'position')
