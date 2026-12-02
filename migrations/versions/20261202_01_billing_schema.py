"""Create Mobi Billing tenant and operations tables."""
from alembic import op
from app.db import Base
from app import billing  # noqa: F401 - registers billing metadata
revision = "20261202_01"
down_revision = None
branch_labels = ("mobi_billing",)
depends_on = None
TABLES = [
    Base.metadata.tables[name] for name in (
        "billing_isp_tenants", "billing_isp_memberships", "billing_customers",
        "billing_plans", "billing_invoices", "billing_routers",
        "billing_router_jobs", "billing_router_secrets"
    )
]
def upgrade():
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=TABLES, checkfirst=True)
def downgrade():
    bind = op.get_bind()
    for table in reversed(TABLES):
        table.drop(bind=bind, checkfirst=True)
