"""Record customer-visible ticket status changes."""

from alembic import op
import sqlalchemy as sa

revision = "0003_ticket_events"
down_revision = "0002_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ticket_status_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["ticket_id"], ["support_tickets.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ticket_status_events_ticket_id", "ticket_status_events", ["ticket_id"])


def downgrade() -> None:
    op.drop_index("ix_ticket_status_events_ticket_id", table_name="ticket_status_events")
    op.drop_table("ticket_status_events")
