"""make_draft_conversation_optional

Revision ID: 9b4e2f7a3c11
Revises: 7c2d9a4e1b10
Create Date: 2026-11-12 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "9b4e2f7a3c11"
down_revision: Union[str, Sequence[str], None] = "7c2d9a4e1b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Allow ReferralDraft records to be created manually without requiring a Conversation."""
    op.alter_column(
        "referral_drafts",
        "conversation_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )


def downgrade() -> None:
    """Revert ReferralDraft.conversation_id to NOT NULL (requires zero manual orphan drafts)."""
    op.alter_column(
        "referral_drafts",
        "conversation_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
