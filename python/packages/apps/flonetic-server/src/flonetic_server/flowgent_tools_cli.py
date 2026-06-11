from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Sequence

from flonetic_server.flowgent_adk import (
    get_data_connection_details,
    get_data_connection_schema,
    get_return_rates,
    get_revenue_metrics,
    get_workspace_state,
    list_data_connections,
)


@dataclass
class CliToolContext:
    state: dict[str, Any]


ToolRunner = Callable[[CliToolContext, argparse.Namespace], Awaitable[dict]]
SENSITIVE_OUTPUT_KEYS = {
    "api_key",
    "api_secret",
    "authorization",
    "client_secret",
    "password",
    "refresh_token",
    "secret",
    "token",
}


def redact_output(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "REDACTED" if any(sensitive in key.lower() for sensitive in SENSITIVE_OUTPUT_KEYS) else redact_output(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_output(item) for item in value]
    return value


async def run_state(context: CliToolContext, args: argparse.Namespace) -> dict:
    return await get_workspace_state(context)


async def run_connections(context: CliToolContext, args: argparse.Namespace) -> dict:
    return await list_data_connections(context)


async def run_connection(context: CliToolContext, args: argparse.Namespace) -> dict:
    return await get_data_connection_details(args.connection_id, context)


async def run_schema(context: CliToolContext, args: argparse.Namespace) -> dict:
    return await get_data_connection_schema(args.connection_id, context)


async def run_revenue(context: CliToolContext, args: argparse.Namespace) -> dict:
    return await get_revenue_metrics(context)


async def run_returns(context: CliToolContext, args: argparse.Namespace) -> dict:
    return await get_return_rates(context)


def build_parser() -> argparse.ArgumentParser:
    common_parser = argparse.ArgumentParser(add_help=False)
    common_parser.add_argument(
        "--tenant",
        default=argparse.SUPPRESS,
        help="Tenant/workspace id to inject into the tool context.",
    )
    common_parser.add_argument(
        "--pretty",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Pretty-print JSON output.",
    )

    parser = argparse.ArgumentParser(
        prog="flowgent-tools",
        description="Run Flowgent tenant-scoped tools without invoking the model.",
        parents=[common_parser],
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("state", help="Return the current workspace state.", parents=[common_parser]).set_defaults(
        runner=run_state,
    )
    subparsers.add_parser(
        "connections",
        help="List tenant data connections.",
        parents=[common_parser],
    ).set_defaults(
        runner=run_connections,
    )

    connection_parser = subparsers.add_parser(
        "connection",
        help="Return details for one tenant data connection.",
        parents=[common_parser],
    )
    connection_parser.add_argument("connection_id")
    connection_parser.set_defaults(runner=run_connection)

    schema_parser = subparsers.add_parser(
        "schema",
        help="Return schema configuration for one tenant data connection.",
        parents=[common_parser],
    )
    schema_parser.add_argument("connection_id")
    schema_parser.set_defaults(runner=run_schema)

    subparsers.add_parser("revenue", help="Return revenue metrics.", parents=[common_parser]).set_defaults(
        runner=run_revenue,
    )
    subparsers.add_parser("returns", help="Return return-rate metrics.", parents=[common_parser]).set_defaults(
        runner=run_returns,
    )
    return parser


async def run_cli(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    context = CliToolContext(state={"tenant_id": getattr(args, "tenant", None)})
    result = await args.runner(context, args)
    print(json.dumps(redact_output(result), indent=2 if getattr(args, "pretty", False) else None, sort_keys=True))
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(run_cli()))


if __name__ == "__main__":
    main()
