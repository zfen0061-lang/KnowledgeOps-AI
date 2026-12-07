"""Add standard English and CJK ngram FULLTEXT indexes."""

from alembic import op
from sqlalchemy import text

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(text("CREATE FULLTEXT INDEX ft_document_body ON document_chunks (body)"))
    op.execute(
        text(
            "CREATE FULLTEXT INDEX ft_document_cjk ON document_chunks (cjk_body) WITH PARSER ngram"
        )
    )


def downgrade():
    op.drop_index("ft_document_cjk", table_name="document_chunks")
    op.drop_index("ft_document_body", table_name="document_chunks")
