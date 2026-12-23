"""Initial schema."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("users", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("email", sa.String(254), nullable=False, unique=True),
                    sa.Column("password", sa.String(256), nullable=False),
                    sa.Column("role", sa.String(16), nullable=False))
    op.create_table("events", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("service", sa.String(120), nullable=False),
                    sa.Column("kind", sa.String(24), nullable=False),
                    sa.Column("severity", sa.String(16), nullable=False),
                    sa.Column("message", sa.String(2000), nullable=False),
                    sa.Column("trace_id", sa.String(64), nullable=False),
                    sa.Column("data", sa.JSON(), nullable=False),
                    sa.Column("created", sa.DateTime(timezone=True), nullable=False))
    for column in ("service", "kind", "created"):
        op.create_index("ix_events_" + column, "events", [column])
    op.create_table("incidents", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("service", sa.String(120), nullable=False),
                    sa.Column("title", sa.String(250), nullable=False),
                    sa.Column("status", sa.String(24), nullable=False),
                    sa.Column("severity", sa.String(16), nullable=False),
                    sa.Column("event_id", sa.String(36), sa.ForeignKey("events.id"), nullable=False),
                    sa.Column("findings", sa.JSON(), nullable=False),
                    sa.Column("created", sa.DateTime(timezone=True), nullable=False),
                    sa.Column("version", sa.Integer(), nullable=False))
    op.create_index("ix_incidents_service", "incidents", ["service"])
    op.create_table("audit", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("actor", sa.String(120), nullable=False),
                    sa.Column("action", sa.String(80), nullable=False),
                    sa.Column("target", sa.String(120), nullable=False),
                    sa.Column("created", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    for table in ("audit", "incidents", "events", "users"):
        op.drop_table(table)
