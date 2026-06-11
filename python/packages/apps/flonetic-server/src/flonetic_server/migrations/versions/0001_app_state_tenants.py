"""create app tenant state

Revision ID: 0001_app_state_tenants
Revises:
Create Date: 2026-06-12 00:00:00
"""

from alembic import op


revision = "0001_app_state_tenants"
down_revision = None
branch_labels = None
depends_on = None


def upgrade(**kwargs):
    if kwargs.get("target") != "app":
        return
    op.execute("CREATE SCHEMA IF NOT EXISTS app_state")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS app_state.tenants (
            table_id BIGSERIAL PRIMARY KEY,
            tenant_id TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            segment TEXT NOT NULL,
            owner_name TEXT NOT NULL,
            owner_email TEXT NOT NULL,
            stores JSONB NOT NULL DEFAULT '[]'::jsonb,
            simulate BOOLEAN,
            fivetran_group_id TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            owner_created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("GRANT ALL PRIVILEGES ON SCHEMA app_state TO flonetic_admin")
    op.execute("GRANT ALL PRIVILEGES ON TABLE app_state.tenants TO flonetic_admin")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE app_state.tenants_table_id_seq TO flonetic_admin")


def downgrade(**kwargs):
    if kwargs.get("target") != "app":
        return
    op.execute("DROP TABLE IF EXISTS app_state.tenants")
