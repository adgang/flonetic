"""create warehouse schemas

Revision ID: 0002_warehouse_schemas
Revises: 0001_app_state_tenants
Create Date: 2026-06-12 00:00:01
"""

from alembic import op


revision = "0002_warehouse_schemas"
down_revision = "0001_app_state_tenants"
branch_labels = None
depends_on = None


def upgrade(**kwargs):
    if kwargs.get("target") != "warehouse":
        return
    op.execute("CREATE SCHEMA IF NOT EXISTS fivetran_raw")
    op.execute("CREATE SCHEMA IF NOT EXISTS dbt_analytics")
    op.execute("GRANT ALL PRIVILEGES ON SCHEMA fivetran_raw TO flonetic_admin")
    op.execute("GRANT ALL PRIVILEGES ON SCHEMA dbt_analytics TO flonetic_admin")


def downgrade(**kwargs):
    if kwargs.get("target") != "warehouse":
        return
    op.execute("DROP SCHEMA IF EXISTS dbt_analytics")
    op.execute("DROP SCHEMA IF EXISTS fivetran_raw")
