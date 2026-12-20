"""Test client: connects to server.py over stdio, lists tools/resources,
calls tools, and prints the structured results (success and failure cases)."""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_PATH = Path(__file__).parent / "server.py"


def show(title: str, result) -> None:
    """Print a tool result as pretty JSON."""
    print(f"\n=== {title} ===")
    print("isError:", result.isError)
    for block in result.content:
        text = getattr(block, "text", str(block))
        try:
            print(json.dumps(json.loads(text), indent=2, ensure_ascii=False))
        except json.JSONDecodeError:
            print(text)


async def main() -> None:
    server_params = StdioServerParameters(
        command=sys.executable,  # same Python as the client (the venv)
        args=[str(SERVER_PATH)],
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # 1. Discover tools
            tools = await session.list_tools()
            print("Tools:")
            for tool in tools.tools:
                print(f"- {tool.name}: {tool.description.splitlines()[0]}")

            # 2. Discover and read resources
            resources = await session.list_resources()
            print("\nResources:")
            for res in resources.resources:
                print(f"- {res.uri}")
            outline = await session.read_resource("project://course-outline")
            print("\nproject://course-outline ->", outline.contents[0].text)

            # 3. Normal tool calls
            show(
                "create_study_plan(topic='MCP', days=3)",
                await session.call_tool("create_study_plan", {"topic": "MCP", "days": 3}),
            )
            show(
                "generate_revision_checklist(topic='SQL joins')",
                await session.call_tool("generate_revision_checklist", {"topic": "SQL joins"}),
            )
            show(
                "explain_topic(topic='RAG', level='expert')  # unknown level",
                await session.call_tool("explain_topic", {"topic": "RAG", "level": "expert"}),
            )

            # 4. Safety: risky values are clamped
            show(
                "create_study_plan(topic='Docker', days=50)  # clamped to 14",
                await session.call_tool("create_study_plan", {"topic": "Docker", "days": 50}),
            )

            # 5. Documented failures
            show(
                "FAILURE 1 - explain_topic(topic='   ')  # empty topic",
                await session.call_tool("explain_topic", {"topic": "   "}),
            )
            show(
                "FAILURE 2 - create_study_plan(topic='MCP', days='abc')  # wrong type",
                await session.call_tool("create_study_plan", {"topic": "MCP", "days": "abc"}),
            )


if __name__ == "__main__":
    asyncio.run(main())
