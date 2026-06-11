from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Sequence

from alembic import command
from alembic.config import Config
from dotenv import find_dotenv, load_dotenv


DEFAULT_APP_DATABASE_URL = (
    "postgresql+psycopg://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_app?sslmode=prefer"
)
DEFAULT_WAREHOUSE_DATABASE_URL = (
    "postgresql+psycopg://flonetic_admin:flonetic_password@127.0.0.1:5433/flonetic_warehouse?sslmode=prefer"
)


def load_environment() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)
    load_dotenv(find_dotenv(".env.development", usecwd=True), override=False)


def migration_dir() -> Path:
    return Path(__file__).resolve().parent / "migrations"


def make_config(database_url: str, target: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(migration_dir()))
    config.set_main_option("sqlalchemy.url", database_url)
    config.cmd_opts = argparse.Namespace(x=[f"target={target}"])
    return config


def app_database_url() -> str:
    raw_url = os.getenv("FLONETIC_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not raw_url:
        return DEFAULT_APP_DATABASE_URL
    return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)


def warehouse_database_url() -> str:
    raw_url = os.getenv("FLONETIC_WAREHOUSE_DATABASE_URL")
    if not raw_url:
        return DEFAULT_WAREHOUSE_DATABASE_URL
    return raw_url.replace("postgresql://", "postgresql+psycopg://", 1)


def run_for_targets(action: str) -> None:
    targets = [
        ("app", app_database_url()),
        ("warehouse", warehouse_database_url()),
    ]
    for target, database_url in targets:
        config = make_config(database_url, target)
        if action == "upgrade":
            command.upgrade(config, "head")
        elif action == "current":
            command.current(config, verbose=True)
        elif action == "history":
            command.history(config, verbose=True)
        else:
            raise ValueError(f"Unsupported migration action: {action}")


def create_revision(message: str) -> None:
    command.revision(
        make_config(app_database_url(), "app"),
        message=message,
        autogenerate=False,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run Flonetic database migrations.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("upgrade", help="Apply all pending migrations.")
    subcommands.add_parser("current", help="Show current migration versions.")
    subcommands.add_parser("history", help="Show migration history.")
    revision = subcommands.add_parser("revision", help="Create a new empty migration.")
    revision.add_argument("message")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    load_environment()
    args = build_parser().parse_args(argv)
    if args.command == "revision":
        create_revision(args.message)
        return
    run_for_targets(args.command)


if __name__ == "__main__":
    main()
