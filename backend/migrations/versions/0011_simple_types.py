"""Shorten the exercise type and body part lists people choose from."""

import sqlalchemy as sa
from alembic import op

revision = '0011_simple_types'
down_revision = '0010_exercise_equipment'
branch_labels = None
depends_on = None

# The order people see: Barbell, Dumbbell, Kettlebell, Cable, Machine, Bodyweight, Resistance Band, Duration,
# Reps Only, Other. The hidden ones follow: Assisted Bodyweight, Cardio, Small Equipment.
NEW_ORDER = (1, 2, 9, 11, 12, 4, 10, 8, 6, 3, 5, 7, 13)
HIDDEN_TYPES, HIDDEN_PARTS = '5, 7, 13', '1, 9'  # Parts: None, Olympic


def _apply(order, other, active):
    """Two steps, because no two types may share a place in the order."""
    bind = op.get_bind()
    op.execute('UPDATE exercise_categories SET sort_order = sort_order + 1000')
    for place, number in enumerate(order, 1):
        bind.execute(sa.text('UPDATE exercise_categories SET sort_order = :place WHERE id = :id'),
                     {'place': place, 'id': number})
    bind.execute(sa.text('UPDATE exercise_categories SET name = :name WHERE id = 3'), {'name': other})
    op.execute(f'UPDATE exercise_categories SET is_active = {active} WHERE id IN ({HIDDEN_TYPES})')
    op.execute(f'UPDATE body_parts SET is_active = {active} WHERE id IN ({HIDDEN_PARTS})')


def upgrade():
    """Hide, never delete. Exercises that use a hidden choice keep working."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    _apply(NEW_ORDER, 'Other', 'false')


def downgrade():
    """Show every choice again, in the old order."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    _apply(range(1, 14), 'Machine/Other', 'true')
