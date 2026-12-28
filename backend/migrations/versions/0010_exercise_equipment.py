"""Add what each exercise needs, the Neck body part and five exercise types."""

import sqlalchemy as sa
from alembic import op

revision = '0010_exercise_equipment'
down_revision = '0009_simple_workouts'
branch_labels = None
depends_on = None

TYPES = ('Kettlebell', 'Resistance Band', 'Cable', 'Machine', 'Small Equipment')


def upgrade():
    """Only add. Nothing that is already stored changes."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.create_table(
        'equipment',
        sa.Column('id', sa.SmallInteger, sa.Identity(), primary_key=True),
        sa.Column('name', sa.String(50), nullable=False),
        sa.CheckConstraint("name = btrim(name) AND name <> ''", name='ck_equipment_1'),
        sa.UniqueConstraint('name', name='uq_equipment_name'),
    )
    op.create_table(
        'exercise_equipment',
        sa.Column('exercise_id', sa.UUID, sa.ForeignKey('exercises.id', ondelete='CASCADE', onupdate='RESTRICT'),
                  primary_key=True),
        sa.Column('equipment_id', sa.SmallInteger,
                  sa.ForeignKey('equipment.id', ondelete='RESTRICT', onupdate='RESTRICT'), primary_key=True),
    )
    op.create_index('ix_exercise_equipment_equipment_id', 'exercise_equipment', ['equipment_id'])
    # A record that already uses one of these numbers or names stops the upgrade and undoes it.
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO body_parts (id, name, sort_order) VALUES (12, 'Neck', 12)"))
    for number, name in enumerate(TYPES, 9):
        bind.execute(sa.text("INSERT INTO exercise_categories (id, name, sort_order, measurement_kind)"
                             " VALUES (:id, :name, :id, 'reps')"), {'id': number, 'name': name})


def downgrade():
    """Exercises may already use the new records."""
    raise RuntimeError('This step cannot be undone. Restore the backup taken before the upgrade.')
