"""short_session_ids_and_s3_files

Revision ID: b4e1d9a2c301
Revises: 9f3c2e1b8a40
Create Date: 2026-12-13 23:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = 'b4e1d9a2c301'
down_revision: Union[str, Sequence[str], None] = '9f3c2e1b8a40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop foreign keys referencing conversations.id before widening UUID -> VARCHAR(120)
    op.drop_constraint('messages_conversation_id_fkey', 'messages', type_='foreignkey')
    op.drop_constraint('conversation_attachments_conversation_id_fkey', 'conversation_attachments', type_='foreignkey')
    op.drop_constraint('generated_files_conversation_id_fkey', 'generated_files', type_='foreignkey')

    op.alter_column('conversations', 'id', type_=sa.String(length=120), existing_type=sa.UUID(as_uuid=False), postgresql_using='id::text')
    op.alter_column('messages', 'conversation_id', type_=sa.String(length=120), existing_type=sa.UUID(as_uuid=False), postgresql_using='conversation_id::text')
    op.alter_column('conversation_attachments', 'conversation_id', type_=sa.String(length=120), existing_type=sa.UUID(as_uuid=False), postgresql_using='conversation_id::text')
    op.alter_column('generated_files', 'conversation_id', type_=sa.String(length=120), existing_type=sa.UUID(as_uuid=False), postgresql_using='conversation_id::text')

    op.create_foreign_key('messages_conversation_id_fkey', 'messages', 'conversations', ['conversation_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('conversation_attachments_conversation_id_fkey', 'conversation_attachments', 'conversations', ['conversation_id'], ['id'], ondelete='CASCADE')
    op.create_foreign_key('generated_files_conversation_id_fkey', 'generated_files', 'conversations', ['conversation_id'], ['id'], ondelete='CASCADE')

    op.add_column('generated_files', sa.Column('s3_key', sa.String(length=500), nullable=True))
    op.alter_column('generated_files', 'content_bytes', existing_type=sa.LargeBinary(), nullable=True)


def downgrade() -> None:
    op.alter_column('generated_files', 'content_bytes', existing_type=sa.LargeBinary(), nullable=False)
    op.drop_column('generated_files', 's3_key')
