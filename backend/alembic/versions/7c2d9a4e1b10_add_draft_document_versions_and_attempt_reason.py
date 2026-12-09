"""add_draft_document_versions_and_attempt_reason

Revision ID: 7c2d9a4e1b10
Revises: 412f54645d7e
Create Date: 2026-11-12 09:47:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7c2d9a4e1b10"
down_revision: Union[str, Sequence[str], None] = "412f54645d7e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Apply incremental non-destructive schema extensions for Phases 8-11."""
    op.add_column(
        "referral_drafts",
        sa.Column("draft_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "referral_documents",
        sa.Column("source_draft_version", sa.Integer(), nullable=True),
    )
    op.add_column(
        "referral_documents",
        sa.Column("file_size_bytes", sa.Integer(), nullable=True),
    )
    op.add_column(
        "referral_destination_attempts",
        sa.Column("change_reason", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    """Revert incremental schema extensions for Phases 8-11."""
    op.drop_column("referral_destination_attempts", "change_reason")
    op.drop_column("referral_documents", "file_size_bytes")
    op.drop_column("referral_documents", "source_draft_version")
    op.drop_column("referral_drafts", "draft_version")
