"""Agent-style demonstration (no API key needed).

Flow for each user request:
  1. list the tools exposed by the MCP server (allow-list = what the server offers
     AND what this application chose to permit)
  2. "decide": choose a tool name + arguments from the request
  3. validate: tool is allowed, arguments have the right names and types
  4. only then call the tool through the MCP client

The decision step is a simple keyword router so the demo is deterministic.
In a real app, an LLM would propose the same JSON decision
({"tool_name": ..., "arguments": {...}}); steps 3 and 4 stay identical,
because the model proposes and the application decides.
"""

import asyncio
import json
import re
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER_PATH = Path(__file__).parent / "server.py"

# Tools this application allows the agent to use, with expected argument types.
ALLOWED_TOOLS: dict[str, dict[str, type]] = {
    "explain_topic": {"topic": str, "level": str},
    "create_study_plan": {"topic": str, "days": int},
    "generate_revision_checklist": {"topic": str},
}
REQUIRED_ARGS = {"topic"}


def choose_tool(user_request: str) -> dict[str, Any]:
    """Turn a natural-language request into a tool decision (JSON-like dict)."""
    text = user_request.lower()

    # Topic = what follows "learn", "for", "about" or "explain".
    match = re.search(r"(?:learn|for|about|explain)\s+(.+?)(?:\s+to\s+an?\s+\w+)?[.?!]*$",
                      user_request, re.IGNORECASE)
    topic = match.group(1).strip() if match else ""

    if "checklist" in text or "revise" in text or "revision" in text:
        return {"tool_name": "generate_revision_checklist", "arguments": {"topic": topic}}

    if "plan" in text or "schedule" in text:
        days_match = re.search(r"(\d+)\s*-?\s*days?", text)
        args: dict[str, Any] = {"topic": topic}
        if days_match:
            args["days"] = int(days_match.group(1))
        return {"tool_name": "create_study_plan", "arguments": args}

    if "explain" in text or "what is" in text:
        level = next((lv for lv in ("beginner", "intermediate", "advanced") if lv in text),
                     "beginner")
        return {"tool_name": "explain_topic", "arguments": {"topic": topic, "level": level}}

    return {"tool_name": None, "arguments": {}}


def validate_decision(decision: dict[str, Any], server_tools: list[str]) -> tuple[str, dict]:
    """Raise ValueError if the decision must not be executed."""
    tool_name = decision.get("tool_name")
    arguments = decision.get("arguments", {})

    if not tool_name:
        raise ValueError("No suitable tool for this request.")
    if tool_name not in ALLOWED_TOOLS or tool_name not in server_tools:
        raise ValueError(f"Tool not allowed: {tool_name!r}")
    if not isinstance(arguments, dict):
        raise ValueError("Arguments must be a JSON object.")

    expected = ALLOWED_TOOLS[tool_name]
    unknown = set(arguments) - set(expected)
    if unknown:
        raise ValueError(f"Unexpected arguments for {tool_name}: {sorted(unknown)}")
    missing = REQUIRED_ARGS - set(arguments)
    if missing:
        raise ValueError(f"{tool_name} requires: {sorted(missing)}")
    for name, value in arguments.items():
        if not isinstance(value, expected[name]):
            raise ValueError(f"Argument {name!r} must be {expected[name].__name__}.")

    return tool_name, arguments


async def run_agent(session: ClientSession, server_tools: list[str], decision: dict,
                    label: str) -> None:
    print(f"\n--- {label}")
    print("Decision :", json.dumps(decision))
    try:
        tool_name, arguments = validate_decision(decision, server_tools)
    except ValueError as exc:
        print("REJECTED before calling MCP:", exc)
        return
    result = await session.call_tool(tool_name, arguments)
    payload = json.loads(result.content[0].text)
    print("Validated, called:", tool_name)
    print("Result   :", json.dumps(payload, ensure_ascii=False)[:300], "...")


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER_PATH)])
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            server_tools = [t.name for t in (await session.list_tools()).tools]
            print("Server tools:", server_tools)

            requests = [
                "Create a 3-day plan to learn MCP.",
                "Explain MCP to a beginner.",
                "Make a revision checklist for FastAPI.",
            ]
            for request in requests:
                await run_agent(session, server_tools, choose_tool(request),
                                f"User: {request}")

            # Bad decisions an LLM could produce: they must be blocked.
            await run_agent(session, server_tools,
                            {"tool_name": "delete_all_files", "arguments": {"path": "/"}},
                            "Forced bad decision: forbidden tool")
            await run_agent(session, server_tools,
                            {"tool_name": "create_study_plan", "arguments": {"days": 3}},
                            "Forced bad decision: missing topic")
            await run_agent(session, server_tools,
                            {"tool_name": "create_study_plan",
                             "arguments": {"topic": "MCP", "days": "three"}},
                            "Forced bad decision: wrong type for days")


if __name__ == "__main__":
    asyncio.run(main())
