"""Remember when a person asked to delete their account."""

import sqlalchemy as sa
from alembic import op

revision = '0014_deletion_request'
down_revision = '0013_body_progress'
branch_labels = None
depends_on = None

RULE = 'ck_users_deletion_request'


def upgrade():
    """Only add. Nothing that is already stored changes."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column('users', sa.Column('deletion_requested_at', sa.DateTime(timezone=True)))
    op.create_check_constraint(RULE, 'users', "deletion_requested_at IS NULL OR status = 'disabled'")


def downgrade():
    """Without the date, people who asked could never come back."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute('LOCK TABLE users IN ACCESS EXCLUSIVE MODE')
    if op.get_bind().exec_driver_sql(
        'SELECT EXISTS (SELECT FROM users WHERE deletion_requested_at IS NOT NULL)'
    ).scalar_one():
        raise RuntimeError('This step cannot be undone while someone is waiting for their account to be deleted.')
    op.drop_constraint(RULE, 'users')
    op.drop_column('users', 'deletion_requested_at')
