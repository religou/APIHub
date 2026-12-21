"""complete documents and deprecation hints

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("source_documents", sa.Column("is_complete", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table(
        "deprecation_hints",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("api_id", sa.Integer, sa.ForeignKey("apis.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column(
            "source_document_id",
            sa.Integer,
            sa.ForeignKey("source_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("handled_by_id", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("handled_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("deprecation_hints")
    op.drop_column("source_documents", "is_complete")
