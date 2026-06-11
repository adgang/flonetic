import json
import logging
import os
from typing import Any, Dict


logger = logging.getLogger("flonetic.server")


async def call_live_mcp_tool(runtime: Dict[str, Any], tool_name: str, arguments: dict) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if not runtime["fivetran_api_key"] or not runtime["fivetran_api_secret"]:
        raise ValueError("Live Fivetran API credentials are missing. Set them in Settings.")

    current_dir = os.path.dirname(os.path.abspath(__file__))
    flonetic_root = os.path.abspath(os.path.join(current_dir, "..", "..", "..", "..", "..", ".."))
    python_path = os.path.join(flonetic_root, ".venv", "bin", "python")
    server_path = os.path.join(flonetic_root, "python", "packages", "libs", "fivetran-mcp", "server.py")

    server_params = StdioServerParameters(
        command=python_path,
        args=[server_path],
        env={
            "FIVETRAN_API_KEY": runtime["fivetran_api_key"],
            "FIVETRAN_API_SECRET": runtime["fivetran_api_secret"],
            "FIVETRAN_ALLOW_WRITES": "true",
        },
    )

    logger.info(f"Connecting to live Fivetran MCP server for tool '{tool_name}'...")
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name=tool_name, arguments=arguments)

            if not result or not result.content:
                return {"error": "Empty response from MCP server"}

            text_data = result.content[0].text
            try:
                return json.loads(text_data)
            except json.JSONDecodeError:
                return {"raw_text": text_data}
