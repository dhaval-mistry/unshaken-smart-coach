"""Hold a new person's email for the few minutes until they finish joining."""

import sqlalchemy as sa
from alembic import op

revision = '0012_onboarding_email'
down_revision = '0011_simple_types'
branch_labels = None
depends_on = None

RULE = 'ck_auth_transactions_email'


def upgrade():
    """Only add. Nothing that is already stored changes."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column('auth_transactions', sa.Column('verified_email', sa.String(320)))
    op.create_check_constraint(RULE, 'auth_transactions', "verified_email IS NULL OR purpose = 'onboarding'")


def downgrade():
    """Emails that are already saved with a person stay."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_constraint(RULE, 'auth_transactions')
    op.drop_column('auth_transactions', 'verified_email')
