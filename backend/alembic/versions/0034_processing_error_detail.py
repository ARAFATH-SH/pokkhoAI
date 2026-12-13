"""documents.processing_error_detail: the real exception (class and message, never document text).

processing_error stays a short code the UI maps to a message; the detail is for debugging a failed
background job (for example "S3Error: AccessDenied ...") and is shown to the lawyer's support only.

Revision ID: 0034_processing_error_detail
Revises: 0033_huge_documents
"""

from alembic import op

revision = "0034_processing_error_detail"
down_revision = "0033_huge_documents"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.documents ADD COLUMN IF NOT EXISTS processing_error_detail text")
    op.execute("GRANT UPDATE (processing_error_detail) ON public.documents TO app_user")


def downgrade() -> None:
    op.execute("SET ROLE app_owner")
    op.execute("ALTER TABLE public.documents DROP COLUMN IF EXISTS processing_error_detail")
