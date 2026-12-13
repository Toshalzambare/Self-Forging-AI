"""add_generated_files

Revision ID: 9f3c2e1b8a40
Revises: 7d8e9f01ab23
Create Date: 2026-12-13 22:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '9f3c2e1b8a40'
down_revision: Union[str, Sequence[str], None] = '7d8e9f01ab23'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'generated_files',
        sa.Column('id', sa.UUID(as_uuid=False), nullable=False),
        sa.Column('conversation_id', sa.UUID(as_uuid=False), nullable=False),
        sa.Column('user_id', sa.UUID(as_uuid=False), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('content_type', sa.String(length=120), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('content_bytes', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_generated_files_conversation_id'), 'generated_files', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_generated_files_user_id'), 'generated_files', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_generated_files_user_id'), table_name='generated_files')
    op.drop_index(op.f('ix_generated_files_conversation_id'), table_name='generated_files')
    op.drop_table('generated_files')
