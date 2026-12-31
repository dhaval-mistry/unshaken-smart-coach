"""Keep each person's height, target weight, and body numbers by day."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = '0013_body_progress'
down_revision = '0012_onboarding_email'
branch_labels = None
depends_on = None

SIZES = ('neck_cm', 'chest_cm', 'bicep_cm', 'forearm_cm', 'waist_cm', 'hips_cm', 'thigh_cm', 'calf_cm')
NUMBERS = ('weight_kg', 'body_fat_percent', 'muscle_percent', *SIZES)
USER_RULES = {
    'ck_users_length_unit': "length_unit IN ('in', 'cm')",
    'ck_users_body': 'height_cm > 0 AND height_cm <= 300 AND target_weight_kg > 0 AND target_weight_kg <= 1000',
}


def upgrade():
    """Only add. Nothing that is already stored changes."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.add_column('users', sa.Column('length_unit', sa.String(2), nullable=False, server_default=sa.text("'in'")))
    op.add_column('users', sa.Column('height_cm', sa.Numeric(5, 2)))
    op.add_column('users', sa.Column('target_weight_kg', sa.Numeric(7, 3)))
    for name, rule in USER_RULES.items():
        op.create_check_constraint(name, 'users', rule)

    now = sa.text('CURRENT_TIMESTAMP')
    op.create_table(
        'body_entries',
        sa.Column('user_id', UUID(as_uuid=True),
                  sa.ForeignKey('users.id', name='fk_body_entries_user_id', ondelete='RESTRICT', onupdate='RESTRICT'),
                  nullable=False),
        sa.Column('measured_on', sa.Date, nullable=False),
        sa.Column('weight_kg', sa.Numeric(7, 3)),
        sa.Column('body_fat_percent', sa.Numeric(5, 2)),
        sa.Column('muscle_percent', sa.Numeric(5, 2)),
        *(sa.Column(name, sa.Numeric(5, 2)) for name in SIZES),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.PrimaryKeyConstraint('user_id', 'measured_on', name='pk_body_entries'),
        sa.CheckConstraint(f"num_nonnulls({', '.join(NUMBERS)}) > 0", name='ck_body_entries_some'),
        sa.CheckConstraint('weight_kg > 0 AND weight_kg <= 1000', name='ck_body_entries_weight'),
        sa.CheckConstraint('body_fat_percent > 0 AND body_fat_percent <= 100 '
                           'AND muscle_percent > 0 AND muscle_percent <= 100', name='ck_body_entries_percent'),
        sa.CheckConstraint(' AND '.join(f'{name} > 0 AND {name} <= 300' for name in SIZES),
                           name='ck_body_entries_sizes'),
    )


def downgrade():
    """Never throw away anyone's body numbers."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute('LOCK TABLE users, body_entries IN ACCESS EXCLUSIVE MODE')
    if op.get_bind().exec_driver_sql(
        'SELECT EXISTS (SELECT FROM body_entries) OR EXISTS (SELECT FROM users '
        'WHERE height_cm IS NOT NULL OR target_weight_kg IS NOT NULL)'
    ).scalar_one():
        raise RuntimeError('This step cannot be undone, because people have saved body numbers. Restore the backup instead.')
    op.drop_table('body_entries')
    for name in USER_RULES:
        op.drop_constraint(name, 'users')
    for name in ('target_weight_kg', 'height_cm', 'length_unit'):
        op.drop_column('users', name)
