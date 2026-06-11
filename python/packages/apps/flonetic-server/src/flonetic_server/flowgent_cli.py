from __future__ import annotations

import argparse
import asyncio
import json
import os
from typing import Sequence

from dotenv import find_dotenv, load_dotenv


def load_environment() -> None:
    load_dotenv(find_dotenv(".env", usecwd=True), override=False)
    environment = os.getenv("FLONETIC_ENV", "development").strip()
    if environment:
        load_dotenv(find_dotenv(f".env.{environment}", usecwd=True), override=False)


load_environment()

from flonetic_server.flowgent_runner import run_flowgent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flowgent",
        description="Run the Flowgent ADK agent against a local Flonetic tenant.",
    )
    parser.add_argument("prompt", nargs="*", help="Prompt to send to Flowgent.")
    parser.add_argument(
        "--tenant",
        default=None,
        help="Tenant/workspace id to inject into ADK session state.",
    )
    parser.add_argument(
        "--session",
        default=None,
        help="ADK session id to resume within the current process.",
    )
    parser.add_argument(
        "--user",
        default="local_owner",
        help="ADK user id for session scoping.",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Print tool calls and tool responses after the answer.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the full result as JSON.",
    )
    parser.add_argument(
        "--interactive",
        "-i",
        action="store_true",
        help="Start an interactive chat session with the same tenant/session behavior as the web app.",
    )
    return parser


async def run_cli(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    session_id = args.session

    if args.interactive or not args.prompt:
        print("Flowgent interactive chat")
        print(f"Tenant: {args.tenant or 'default'}")
        print(f"User: {args.user}")
        print("Type /exit to quit.\n")
        while True:
            try:
                message = input("You: ").strip()
            except EOFError:
                print()
                return 0
            if message in {"/exit", "/quit"}:
                return 0
            if not message:
                continue
            result = await run_flowgent(
                message=message,
                tenant_id=args.tenant,
                session_id=session_id,
                user_id=args.user,
            )
            session_id = result.session_id
            print("\nFlowgent:")
            print(result.response)
            print(f"\nSession: {result.session_id}")
            if args.trace:
                print("\nTools:")
                if not result.trace:
                    print("- none")
                for entry in result.trace:
                    print(f"- {entry['tool']}: {entry['status']}")
            print()
        return 0

    result = await run_flowgent(
        message=" ".join(args.prompt),
        tenant_id=args.tenant,
        session_id=session_id,
        user_id=args.user,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "response": result.response,
                    "trace": result.trace,
                    "state": result.state,
                    "session_id": result.session_id,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    print("Flowgent:")
    print(result.response)
    print(f"\nSession: {result.session_id}")

    if args.trace:
        print("\nTools:")
        if not result.trace:
            print("- none")
        for entry in result.trace:
            print(f"- {entry['tool']}: {entry['status']}")

    return 0


def main() -> None:
    raise SystemExit(asyncio.run(run_cli()))


if __name__ == "__main__":
    main()
