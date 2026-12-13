"""Join the direct-upload and document-lifecycle migration branches.

Revision ID: 0037_merge_upload_delete
Revises: 0035_upload_intents, 0036_document_delete
"""

revision = "0037_merge_upload_delete"
down_revision = ("0035_upload_intents", "0036_document_delete")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
