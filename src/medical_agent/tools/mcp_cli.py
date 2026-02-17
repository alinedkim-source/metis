"""
General MCP command-line helper to inspect and call tools exposed by any MCP server.

Usage examples:
    python -m medical_agent.tools.mcp_cli list
    python -m medical_agent.tools.mcp_cli call --tool search --payload '{"query": "braf v600e melanoma"}'
    python -m medical_agent.tools.mcp_cli interactive
"""

from __future__ import annotations

import asyncio
import json
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import typer
from agno.tools.mcp import MCPTools
from mcp.types import CallToolResult, PaginatedRequestParams, TextContent, Tool


DEFAULT_CONFIG_PATH = Path(__file__).with_name("mcp.json")
app = typer.Typer(help="Inspect, export, and call MCP tools described in mcp.json.")
state: Dict[str, Any] = {"config_path": DEFAULT_CONFIG_PATH, "server": None}


@dataclass
class MCPServerConfig:
    name: str
    transport: str
    url: Optional[str]
    command: Optional[str]
    timeout_seconds: int
    env: Dict[str, str]

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "MCPServerConfig":
        name = raw.get("name") or raw.get("id") or "default"
        transport = raw.get("transport") or raw.get("protocol") or "streamable-http"
        url = raw.get("url")

        if url is None and raw.get("port"):
            protocol = raw.get("protocol", "http")
            host = raw.get("host", "localhost")
            path = raw.get("path", "/mcp")
            url = f"{protocol}://{host}:{raw['port']}{path}"

        if url is None and raw.get("command") is None:
            raise ValueError(f"Provide either 'url' or 'command' in mcp.json for server '{name}'.")

        timeout_seconds = int(raw.get("timeout_seconds", raw.get("timeout", 60)))
        env = raw.get("env") or {}

        return cls(
            name=name,
            transport=transport,
            url=url,
            command=raw.get("command"),
            timeout_seconds=timeout_seconds,
            env=env,
        )

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "transport": self.transport,
            "url": self.url,
            "command": self.command,
            "timeout_seconds": self.timeout_seconds,
            "env": self.env,
        }


def _load_config() -> MCPServerConfig:
    config_path = Path(state["config_path"])
    server_name = state.get("server")

    if not config_path.exists():
        typer.echo(f"Config file not found: {config_path}. Create mcp.json to point at your server.")
        raise typer.Exit(code=1)

    try:
        raw = json.loads(config_path.read_text())
    except json.JSONDecodeError as exc:
        typer.echo(f"Failed to parse {config_path}: {exc}")
        raise typer.Exit(code=1)

    servers_raw = raw.get("servers") or [raw]
    servers: List[MCPServerConfig] = []
    for entry in servers_raw:
        try:
            servers.append(MCPServerConfig.from_dict(entry))
        except ValueError as exc:
            typer.echo(str(exc))
            raise typer.Exit(code=1)

    if not servers:
        typer.echo("No MCP servers defined in mcp.json.")
        raise typer.Exit(code=1)

    if server_name:
        for server in servers:
            if server.name == server_name:
                return server
        names = ", ".join([srv.name for srv in servers])
        typer.echo(f"Server '{server_name}' not found in {config_path}. Available: {names}")
        raise typer.Exit(code=1)

    return servers[0]


async def _connect(config: MCPServerConfig) -> MCPTools:
    """
    Create a connected MCPTools context using general MCP parameters.
    """
    mcp = MCPTools(
        transport=config.transport,
        url=config.url,
        command=config.command,
        env=config.env or None,
        timeout_seconds=config.timeout_seconds,
    )
    await mcp.connect()
    return mcp


async def _collect_tools(session) -> List[Tool]:
    """
    Retrieve all tools, handling pagination if present.
    """
    tools: List[Tool] = []
    cursor: Optional[str] = None

    while True:
        params = PaginatedRequestParams(cursor=cursor) if cursor else None
        result = await session.list_tools(params=params)
        tools.extend(result.tools)
        if result.nextCursor is None:
            break
        cursor = result.nextCursor

    return tools


def _schema_fields(schema: Dict[str, Any]) -> List[str]:
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])

    fields: List[str] = []
    for name, spec in properties.items():
        type_name = _type_name(spec)
        requirement = "required" if name in required else "optional"
        description = spec.get("description")
        line = f"- {name}: {type_name} ({requirement})"
        if description:
            line += f" — {description}"
        fields.append(line)
    return fields


def _type_name(spec: Dict[str, Any]) -> str:
    type_field = spec.get("type")
    if isinstance(type_field, list):
        return "/".join(type_field)
    return type_field or "any"


def _example_payload_from_schema(schema: Dict[str, Any], depth: int = 0) -> Any:
    """
    Generate a lightweight example payload from a JSON schema for guidance.
    """
    if depth > 3:
        return "<value>"

    if "example" in schema:
        return schema["example"]
    if "default" in schema:
        return schema["default"]

    schema_type = schema.get("type")
    if isinstance(schema_type, list) and schema_type:
        schema_type = schema_type[0]

    if schema_type == "object":
        props = schema.get("properties") or {}
        example_obj: Dict[str, Any] = {}
        for key, subschema in props.items():
            example_obj[key] = _example_payload_from_schema(subschema, depth + 1)
        return example_obj or {}

    if schema_type == "array":
        item_schema = schema.get("items") or {}
        return [_example_payload_from_schema(item_schema, depth + 1)]

    if schema_type == "integer":
        return 1
    if schema_type == "number":
        return 1.0
    if schema_type == "boolean":
        return True

    return schema.get("title") or schema.get("description") or "<text>"


def _render_call_result(result: CallToolResult) -> str:
    if not result.content:
        return "No content returned."

    parsed: List[Any] = []
    for item in result.content:
        if isinstance(item, TextContent):
            text = item.text
            try:
                parsed.append(json.loads(text))
            except json.JSONDecodeError:
                parsed.append(text.strip())
        elif hasattr(item, "model_dump"):
            parsed.append(item.model_dump(exclude_none=True))
        else:
            parsed.append(str(item))

    if len(parsed) == 1 and isinstance(parsed[0], (dict, list)):
        return json.dumps(parsed[0], indent=2)

    return json.dumps(parsed, indent=2)


def _write_tools_file(path: Path, config: MCPServerConfig, tools: List[Tool]) -> None:
    payload = {
        "server": config.to_metadata(),
        "tools": [tool.model_dump(by_alias=True, exclude_none=True) for tool in tools],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2))
    typer.echo(f"Saved {len(tools)} tools to {path}")


def _load_payload(payload: str) -> Dict[str, Any]:
    if payload.startswith("@"):
        payload_path = Path(payload[1:])
        if not payload_path.exists():
            raise typer.BadParameter(f"Payload file not found: {payload_path}")
        payload = payload_path.read_text()

    try:
        return json.loads(payload)
    except json.JSONDecodeError as exc:
        raise typer.BadParameter(f"Invalid JSON payload: {exc}") from exc


def _example_command(tool: Tool, config: MCPServerConfig, payload: Dict[str, Any]) -> str:
    quoted_payload = json.dumps(payload)
    args = [
        "python",
        "-m",
        "medical_agent.tools.mcp_cli",
        "--config",
        str(state["config_path"]),
    ]
    if state.get("server"):
        args.extend(["--server", state["server"]])

    args.extend(["call", "--tool", tool.name, "--payload", quoted_payload])
    return " ".join(shlex.quote(part) for part in args)


def _print_tool_summary(tool: Tool) -> None:
    typer.echo(f"- {tool.name}")
    if tool.description:
        typer.echo(f"  {tool.description}")
    field_lines = _schema_fields(tool.inputSchema)
    if field_lines:
        for line in field_lines:
            typer.echo(f"  {line}")


@app.callback()
def main(
    config: Path = typer.Option(
        DEFAULT_CONFIG_PATH,
        "--config",
        "-c",
        help="Path to mcp.json describing one or more MCP servers.",
    ),
    server: Optional[str] = typer.Option(
        None,
        "--server",
        "-s",
        help="Server name inside mcp.json (defaults to the first entry).",
    ),
) -> None:
    state["config_path"] = config
    state["server"] = server


@app.command("list")
def list_tools(
    save: Optional[Path] = typer.Option(
        None,
        "--save",
        "-o",
        help="Optional path to write full MCP tool specs (JSON).",
    ),
    examples: bool = typer.Option(
        True,
        "--examples/--no-examples",
        help="Show example payloads for each tool.",
    ),
) -> None:
    """
    List available tools from the configured MCP server and optionally export specs.
    """
    config = _load_config()

    async def _run() -> None:
        async with (await _connect(config)) as mcp:
            session = mcp.session
            if session is None:
                raise RuntimeError("No MCP session")

            tools = await _collect_tools(session)
            if not tools:
                typer.echo("No tools were returned by the MCP server.")
                return

            typer.echo(f"Connected to '{config.name}' ({config.transport}) at {config.url or config.command}")
            typer.echo(f"Discovered {len(tools)} tool(s):")
            for tool in tools:
                _print_tool_summary(tool)
                if examples:
                    example_payload = _example_payload_from_schema(tool.inputSchema)
                    typer.echo(f"  Example payload: {json.dumps(example_payload)}")

            if save:
                _write_tools_file(save, config, tools)

    asyncio.run(_run())


@app.command("export")
def export_tools(
    output: Path = typer.Option(
        Path("mcp_tools.json"),
        "--output",
        "-o",
        help="Path to write the MCP tool catalog (JSON).",
    )
) -> None:
    """
    Export all available tools with full MCP specs to a JSON file.
    """
    config = _load_config()

    async def _run() -> None:
        async with (await _connect(config)) as mcp:
            session = mcp.session
            if session is None:
                raise RuntimeError("No MCP session")
            tools = await _collect_tools(session)
            if not tools:
                typer.echo("No tools were returned by the MCP server.")
                return
            _write_tools_file(output, config, tools)

    asyncio.run(_run())


@app.command()
def call(
    tool: str = typer.Option(..., "--tool", "-t", help="Tool name to invoke."),
    payload: str = typer.Option(..., "--payload", "-p", help="JSON payload string or @path/to/file.json"),
) -> None:
    """
    Invoke a specific MCP tool with a JSON payload.
    """
    config = _load_config()
    payload_data = _load_payload(payload)

    async def _run() -> None:
        async with (await _connect(config)) as mcp:
            session = mcp.session
            if session is None:
                raise RuntimeError("No MCP session")
            result = await session.call_tool(tool, payload_data)
            typer.echo(_render_call_result(result))

    asyncio.run(_run())


@app.command()
def interactive() -> None:
    """
    Explore tools interactively with guided payload examples.
    """
    config = _load_config()

    async def _run() -> None:
        async with (await _connect(config)) as mcp:
            session = mcp.session
            if session is None:
                raise RuntimeError("No MCP session")

            tools = await _collect_tools(session)
            if not tools:
                typer.echo("No tools were returned by the MCP server.")
                return

            tool_lookup = {tool.name.lower(): tool for tool in tools}
            typer.echo(f"Connected to '{config.name}'. {len(tools)} tool(s) available.")

            while True:
                typer.echo("\nAvailable tools:")
                for idx, tool in enumerate(tools, start=1):
                    typer.echo(f"  {idx}. {tool.name} - {tool.description or 'No description'}")

                choice = typer.prompt("Pick a tool by number/name (blank to exit)", default="").strip()
                if not choice:
                    break

                selected: Optional[Tool] = None
                if choice.isdigit() and 1 <= int(choice) <= len(tools):
                    selected = tools[int(choice) - 1]
                else:
                    selected = tool_lookup.get(choice.lower())

                if selected is None:
                    typer.echo("Unknown tool selection. Please try again.")
                    continue

                typer.echo(f"\n{selected.name}")
                if selected.description:
                    typer.echo(selected.description)
                for line in _schema_fields(selected.inputSchema):
                    typer.echo(line)

                example_payload = _example_payload_from_schema(selected.inputSchema)
                example_json = json.dumps(example_payload, indent=2)
                typer.echo("\nExample payload:")
                typer.echo(example_json)
                typer.echo("\nExample command:")
                typer.echo(_example_command(selected, config, example_payload))

                payload_input = typer.prompt(
                    "Payload to send (enter to reuse example above)",
                    default=example_json,
                )
                try:
                    payload_data = json.loads(payload_input)
                except json.JSONDecodeError as exc:
                    typer.echo(f"Invalid JSON payload: {exc}")
                    continue

                result = await session.call_tool(selected.name, payload_data)
                typer.echo("\nResult:")
                typer.echo(_render_call_result(result))

                if not typer.confirm("Call another tool?", default=True):
                    break

    asyncio.run(_run())


if __name__ == "__main__":
    app()
