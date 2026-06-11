from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool


config = context.config


def target_name() -> str:
    values = context.get_x_argument(as_dictionary=True)
    return values.get("target", "app")


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=None,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        version_table=f"alembic_version_{target_name()}",
    )
    with context.begin_transaction():
        context.run_migrations(target=target_name())


def run_migrations_online() -> None:
    engine = create_engine(
        config.get_main_option("sqlalchemy.url"),
        poolclass=pool.NullPool,
    )
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=None,
            version_table=f"alembic_version_{target_name()}",
        )
        with context.begin_transaction():
            context.run_migrations(target=target_name())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
