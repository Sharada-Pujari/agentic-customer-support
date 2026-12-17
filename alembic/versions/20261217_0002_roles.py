"""Add application roles, ticket assignment, and internal notes."""

from alembic import op
import sqlalchemy as sa

revision = "0002_roles"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "customers",
        sa.Column("role", sa.String(length=32), nullable=False, server_default="customer"),
    )
    op.add_column(
        "customers",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_customers_role", "customers", ["role"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("UPDATE customers SET role = 'admin' WHERE is_admin IS TRUE")
    else:
        op.execute("UPDATE customers SET role = 'admin' WHERE is_admin = 1")

    op.add_column("support_tickets", sa.Column("assignee_id", sa.Integer(), nullable=True))
    op.add_column("support_tickets", sa.Column("order_code", sa.String(length=16), nullable=True))
    op.add_column(
        "support_tickets",
        sa.Column("subject", sa.String(length=160), nullable=False, server_default="Support request"),
    )
    op.add_column(
        "support_tickets",
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="normal"),
    )
    op.create_index("ix_support_tickets_assignee_id", "support_tickets", ["assignee_id"])

    op.create_table(
        "ticket_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("support_tickets.id"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ticket_notes_ticket_id", "ticket_notes", ["ticket_id"])
    op.create_index("ix_ticket_notes_author_id", "ticket_notes", ["author_id"])


def downgrade() -> None:
    op.drop_index("ix_ticket_notes_author_id", table_name="ticket_notes")
    op.drop_index("ix_ticket_notes_ticket_id", table_name="ticket_notes")
    op.drop_table("ticket_notes")
    op.drop_index("ix_support_tickets_assignee_id", table_name="support_tickets")
    op.drop_column("support_tickets", "priority")
    op.drop_column("support_tickets", "subject")
    op.drop_column("support_tickets", "order_code")
    op.drop_column("support_tickets", "assignee_id")
    op.drop_index("ix_customers_role", table_name="customers")
    op.drop_column("customers", "is_active")
    op.drop_column("customers", "role")
