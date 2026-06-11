import ast
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import logging
import os
import re
from functools import lru_cache
from typing import Any, Dict, Mapping


logger = logging.getLogger("flonetic.server")


class FivetranMCPError(RuntimeError):
    """Readable, structured error for live Fivetran MCP failures."""

    def __init__(
        self,
        message: str,
        *,
        tool_name: str | None = None,
        code: str = "fivetran_mcp_error",
        metadata: Mapping[str, Any] | None = None,
    ):
        self.code = code
        self.tool_name = tool_name
        self.metadata = dict(metadata or {})
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        payload = {"code": self.code, "message": str(self)}
        if self.tool_name:
            payload["tool"] = self.tool_name
        payload.update(self.metadata)
        return payload


_SENSITIVE_KEY_PATTERN = re.compile(r"(api[_-]?key|api[_-]?secret|authorization|token|password|secret)", re.I)
_BASIC_AUTH_PATTERN = re.compile(r"Basic\s+[A-Za-z0-9+/=]+")
_RATE_LIMIT_SUFFIX_PATTERN = re.compile(r"\s*\|\s*rate_limit=(\{.*\})\s*$")


def _flonetic_root() -> str:
    current_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.abspath(os.path.join(current_dir, "..", "..", "..", "..", "..", ".."))


def _redact(value: Any, secrets: tuple[str, ...] = ()) -> Any:
    if isinstance(value, Mapping):
        redacted = {}
        for key, item in value.items():
            redacted[key] = "[redacted]" if _SENSITIVE_KEY_PATTERN.search(str(key)) else _redact(item, secrets)
        return redacted
    if isinstance(value, list):
        return [_redact(item, secrets) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact(item, secrets) for item in value)
    if isinstance(value, str):
        text = _BASIC_AUTH_PATTERN.sub("Basic [redacted]", value)
        for secret in secrets:
            if secret:
                text = text.replace(secret, "[redacted]")
        return text
    return value


def _safe_error_message(error: BaseException, runtime: Mapping[str, Any] | None = None) -> str:
    secrets = ()
    if runtime:
        secrets = (
            str(runtime.get("fivetran_api_key") or ""),
            str(runtime.get("fivetran_api_secret") or ""),
        )
    return str(_redact(str(error), secrets))


def _parse_retry_after_seconds(value: str) -> int | None:
    text = value.strip()
    if not text:
        return None
    if text.isdigit():
        return max(0, int(text))
    try:
        retry_at = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0, int((retry_at - datetime.now(timezone.utc)).total_seconds()))


def _parse_retry_reset_at(value: str) -> str | None:
    text = value.strip()
    if not text:
        return None
    if text.isdigit():
        timestamp = int(text)
        if timestamp > 10_000_000_000:
            timestamp = timestamp // 1000
        try:
            return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
        except (OSError, OverflowError, ValueError):
            return None
    try:
        retry_at = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return retry_at.astimezone(timezone.utc).isoformat()


def _extract_rate_limit_metadata(message: str) -> tuple[str, dict[str, Any]]:
    match = _RATE_LIMIT_SUFFIX_PATTERN.search(message)
    if not match:
        return message, {}

    try:
        headers = json.loads(match.group(1))
    except json.JSONDecodeError:
        return message, {}
    if not isinstance(headers, dict):
        return message, {}

    normalized_headers = {str(key).lower(): str(value) for key, value in headers.items() if value is not None}
    metadata: dict[str, Any] = {"rate_limit_headers": normalized_headers}

    retry_after = normalized_headers.get("retry-after")
    if retry_after:
        retry_after_seconds = _parse_retry_after_seconds(retry_after)
        if retry_after_seconds is not None:
            metadata["retry_after_seconds"] = retry_after_seconds

    reset_header = (
        normalized_headers.get("ratelimit-reset")
        or normalized_headers.get("rate-limit-reset")
        or normalized_headers.get("x-ratelimit-reset")
        or normalized_headers.get("x-rate-limit-reset")
    )
    if reset_header:
        retry_after_at = _parse_retry_reset_at(reset_header)
        if retry_after_at:
            metadata["retry_after_at"] = retry_after_at

    return _RATE_LIMIT_SUFFIX_PATTERN.sub("", message).strip(), metadata


def _flatten_error_messages(error: BaseException) -> list[str]:
    errors = getattr(error, "exceptions", None)
    if not errors:
        return [str(error)]

    messages = []
    for nested_error in errors:
        messages.extend(_flatten_error_messages(nested_error))
    return messages or [str(error)]


def _safe_client_error_message(error: BaseException, runtime: Mapping[str, Any]) -> str:
    messages = [
        _safe_error_message(Exception(message), runtime)
        for message in _flatten_error_messages(error)
        if message
    ]
    if not messages:
        return _safe_error_message(error, runtime)
    return "; ".join(dict.fromkeys(messages))


@lru_cache(maxsize=1)
def _tool_registry() -> dict[str, dict[str, Any]]:
    server_path = os.path.join(_flonetic_root(), "python", "packages", "libs", "fivetran-mcp", "server.py")
    try:
        with open(server_path, encoding="utf-8") as server_file:
            module = ast.parse(server_file.read(), filename=server_path)
    except OSError as e:
        raise FivetranMCPError(f"Could not read Fivetran MCP tool registry: {e}", code="registry_unavailable") from e

    for node in module.body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "TOOLS" for target in node.targets):
            try:
                registry = ast.literal_eval(node.value)
            except (SyntaxError, ValueError) as e:
                raise FivetranMCPError(
                    f"Could not parse Fivetran MCP tool registry: {e}",
                    code="registry_unavailable",
                ) from e
            if not isinstance(registry, dict):
                break
            return registry

    raise FivetranMCPError("Could not find Fivetran MCP tool registry.", code="registry_unavailable")


def _validate_schema_file(tool_name: str, arguments: Mapping[str, Any]) -> None:
    registry = _tool_registry()
    tool_config = registry.get(tool_name)
    if not tool_config:
        raise FivetranMCPError(f"Unknown Fivetran MCP tool: {tool_name}", tool_name=tool_name, code="unknown_tool")

    expected_schema = tool_config.get("schema_file")
    provided_schema = arguments.get("schema_file")
    if provided_schema != expected_schema:
        raise FivetranMCPError(
            f"Invalid schema_file for {tool_name}. Expected '{expected_schema}'.",
            tool_name=tool_name,
            code="invalid_schema_file",
        )

    schema_path = os.path.join(_flonetic_root(), "python", "packages", "libs", "fivetran-mcp", provided_schema)
    if not os.path.isfile(schema_path):
        raise FivetranMCPError(
            f"Schema file is registered but missing: {provided_schema}",
            tool_name=tool_name,
            code="schema_file_missing",
        )

    for param in tool_config.get("params", []):
        if param not in arguments:
            raise FivetranMCPError(
                f"Missing required argument for {tool_name}: {param}",
                tool_name=tool_name,
                code="missing_argument",
            )


def _normalize_arguments(tool_name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, Mapping):
        raise FivetranMCPError(
            f"Arguments for {tool_name} must be a JSON object.",
            tool_name=tool_name,
            code="invalid_arguments",
        )

    normalized = dict(arguments)
    if "request_body" in normalized:
        request_body = normalized["request_body"]
        if isinstance(request_body, Mapping) or isinstance(request_body, list):
            normalized["request_body"] = json.dumps(request_body)
        elif isinstance(request_body, str):
            try:
                json.loads(request_body)
            except json.JSONDecodeError as e:
                raise FivetranMCPError(
                    f"Invalid JSON in request_body for {tool_name}: {e.msg}",
                    tool_name=tool_name,
                    code="invalid_request_body",
                ) from e
        elif request_body is None:
            normalized["request_body"] = "{}"
        else:
            raise FivetranMCPError(
                f"request_body for {tool_name} must be a dict, list, JSON string, or null.",
                tool_name=tool_name,
                code="invalid_request_body",
            )

    _validate_schema_file(tool_name, normalized)
    return normalized


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    text = getattr(content, "text", None)
    if isinstance(text, str):
        return text
    if isinstance(content, Mapping):
        mapped_text = content.get("text")
        if isinstance(mapped_text, str):
            return mapped_text
    return str(content)


def _parse_mcp_result(result: Any, tool_name: str, runtime: Mapping[str, Any]) -> dict[str, Any]:
    content = getattr(result, "content", None)
    if not result or not content:
        raise FivetranMCPError("Empty response from MCP server.", tool_name=tool_name, code="empty_response")

    text_data = "\n".join(_content_text(item) for item in content).strip()
    text_data = _safe_error_message(Exception(text_data), runtime)
    text_data, metadata = _extract_rate_limit_metadata(text_data)

    if getattr(result, "isError", False) or text_data.startswith(("Error:", "Fivetran API error:")):
        raise FivetranMCPError(text_data, tool_name=tool_name, code="tool_call_failed", metadata=metadata)

    try:
        parsed = json.loads(text_data)
    except json.JSONDecodeError:
        return {"raw_text": text_data}

    if isinstance(parsed, dict):
        if parsed.get("error") and len(parsed) <= 2:
            raise FivetranMCPError(
                str(_redact(parsed["error"])),
                tool_name=tool_name,
                code="tool_call_failed",
            )
        return parsed

    return {"data": parsed}


async def call_live_mcp_tool(runtime: Dict[str, Any], tool_name: str, arguments: dict) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if not runtime["fivetran_api_key"] or not runtime["fivetran_api_secret"]:
        raise FivetranMCPError(
            "Live Fivetran API credentials are missing. Set them in Settings.",
            tool_name=tool_name,
            code="missing_credentials",
        )

    arguments = _normalize_arguments(tool_name, arguments)
    flonetic_root = _flonetic_root()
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
    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(name=tool_name, arguments=arguments)
                return _parse_mcp_result(result, tool_name, runtime)
    except FivetranMCPError:
        raise
    except Exception as e:
        raise FivetranMCPError(
            f"Failed to call Fivetran MCP tool '{tool_name}': {_safe_client_error_message(e, runtime)}",
            tool_name=tool_name,
            code="client_error",
        ) from e
