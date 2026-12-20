# MCP Checkpoint Report: `study-assistant-tools`

A local MCP server that exposes small, safe learning tools for a study assistant, tested with a Python MCP client and an agent-style demonstration.

## 1. Project structure

```
mcp-study-tools/
├── server.py                 # FastMCP server (tools, resources, prompt)
├── client_test.py            # Direct client: lists, reads, calls tools, failure cases
├── agent_demo.py             # Agent-style flow: choose → validate → call
├── requirements.txt          # mcp[cli]>=1.30,<2
└── docs/
    ├── mcp-checkpoint-report.md
    ├── client_test_output.txt   # full real output of client_test.py
    └── agent_demo_output.txt    # full real output of agent_demo.py
```

Setup and run:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python client_test.py
.venv/bin/python agent_demo.py
```

> **SDK version note:** `mcp` 2.x renamed `FastMCP` to `MCPServer` (`from mcp.server.mcpserver import MCPServer`). This project pins `mcp<2` (tested with **1.30.0**) to use the `FastMCP` API from the course.

## 2. MCP architecture

```
┌───────────────────────────── Host (study assistant app) ─────────────────────────────┐
│                                                                                       │
│  user request ──► agent logic (choose tool + args) ──► validation (allow-list, types) │
│                                                              │                        │
│                                                     MCP Client (ClientSession)        │
└──────────────────────────────────────────────────────────────┼────────────────────────┘
                                                               │ JSON-RPC over stdio
                                                               │ (client launches server.py
                                                               │  as a child process)
┌──────────────────────────────────────────────────────────────▼────────────────────────┐
│ MCP Server: FastMCP("study-assistant-tools")                                          │
│   Tools:     explain_topic · create_study_plan · generate_revision_checklist          │
│   Resources: project://course-outline · project://status   (read-only)                │
│   Prompt:    quiz_prompt                                                              │
│   Input validation → structured result {"ok": true|false, ...}                        │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

| Component | In this project |
|---|---|
| Host | `client_test.py` / `agent_demo.py` (stand-in for the study-assistant app) |
| Client | `mcp.ClientSession` connected via `stdio_client` |
| Server | `server.py`, `FastMCP("study-assistant-tools")`, `transport="stdio"` |
| Tools | 3 computation tools, no side effects |
| Resources | `project://course-outline`, `project://status` |
| Prompt | `quiz_prompt(topic, num_questions)` |

Session flow: start the server process → `initialize()` → `list_tools()` / `list_resources()` → `read_resource()` / `call_tool()` → structured JSON result.

## 3. Tools

| Tool | Arguments | Returns | Type | Risk | Needs approval? |
|---|---|---|---|---|---|
| `explain_topic` | `topic: str`, `level: str = "beginner"` | 5-section explanation outline | Computation | Low | No |
| `create_study_plan` | `topic: str`, `days: int = 3` | Day-by-day plan (days clamped to 1–14) | Computation | Low | No |
| `generate_revision_checklist` | `topic: str` | 5-item checklist | Computation | Low | No |

Response contract for every tool:

```json
{"ok": true, "...": "data"}
{"ok": false, "error": {"code": "EMPTY_TOPIC", "message": "...", "field": "topic"}}
```

Validation rules:

- `topic`: must be text and is trimmed. If it is empty or only spaces, the tool returns `EMPTY_TOPIC`. Over 100 characters, it returns `TOPIC_TOO_LONG`.
- `level`: must be `beginner`, `intermediate` or `advanced`. Any other value falls back to `beginner` and adds a `warning`.
- `days`: clamped to **1–14**. The response includes `requested_days`, the final `days` and a `warning`.

## 4. Resources

| URI | Content | Access |
|---|---|---|
| `project://course-outline` | Course modules | Read-only |
| `project://status` | Server status, tool list, safety limits (no secrets) | Read-only |

## 5. Client test output

From `client_test.py` (full output in `docs/client_test_output.txt`, 14-day plan shortened here):

```text
Tools:
- explain_topic: Create a structured explanation outline for a topic.
- create_study_plan: Create a day-by-day study plan. days is clamped between 1 and 14.
- generate_revision_checklist: Generate a short checklist for reviewing a topic.

Resources:
- project://course-outline
- project://status

project://course-outline -> Core modules: AI foundations, APIs, backend, database, RAG, agents, MCP, deployment.

=== create_study_plan(topic='MCP', days=3) ===
isError: False
{
  "ok": true,
  "topic": "MCP",
  "requested_days": 3,
  "days": 3,
  "warning": null,
  "plan": [
    {"day": 1, "focus": "Study part 1 of 3 of MCP", "task": "Review MCP for 45 minutes.", "practice": "Write 5 key points and answer 3 questions."},
    {"day": 2, "focus": "Study part 2 of 3 of MCP", ...},
    {"day": 3, "focus": "Study part 3 of 3 of MCP", ...}
  ]
}

=== generate_revision_checklist(topic='SQL joins') ===
isError: False
{
  "ok": true,
  "topic": "SQL joins",
  "checklist": [
    "Define SQL joins in your own words.",
    "List the main components of SQL joins.",
    "Explain one practical use case for SQL joins.",
    "Identify two common mistakes related to SQL joins.",
    "Create one mini example using SQL joins."
  ]
}

=== explain_topic(topic='RAG', level='expert')  # unknown level ===
isError: False
{
  "ok": true,
  "topic": "RAG",
  "level": "beginner",
  "warning": "Unknown level 'expert', so 'beginner' was used.",
  "outline": [ ...5 sections... ]
}

=== create_study_plan(topic='Docker', days=50)  # clamped to 14 ===
isError: False
{
  "ok": true,
  "topic": "Docker",
  "requested_days": 50,
  "days": 14,
  "warning": "Days was too high (50), so it was changed to 14.",
  "plan": [ ...14 days... ]
}
```

## 6. Documented tool failures

### Failure 1: empty topic (handled by the tool)

Call: `explain_topic(topic="   ")`

```text
isError: False
{
  "ok": false,
  "error": {
    "code": "EMPTY_TOPIC",
    "message": "Topic cannot be empty. Please give a subject, e.g. 'SQL joins'.",
    "field": "topic"
  }
}
```

**How the server responds:** the server does not crash and raises no exception. `validate_topic()` catches the empty string after trimming, and the tool returns a structured error with a machine-readable `code`, a friendly `message` and the faulty `field`. The session stays open and later calls keep working. An agent can read `code` and ask the user for a topic.

### Failure 2: wrong argument type (handled by the MCP SDK)

Call: `create_study_plan(topic="MCP", days="abc")`

```text
isError: True
Error executing tool create_study_plan: 1 validation error for create_study_planArguments
days
  Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='abc', input_type=str]
```

**How the server responds:** FastMCP checks the arguments against the type hints (Pydantic) before the function runs. The tool code never runs, and the client receives a result with `isError: True` and a description of the problem. The server keeps running. This is a second layer of protection. In `agent_demo.py` the same mistake is rejected even earlier, on the application side, so it never reaches the server.

## 7. Agent-style demonstration

`agent_demo.py` follows the safe flow from the course: **the model proposes, the application decides**.

1. List the tools exposed by the server.
2. Choose a tool and arguments from the user's request. A deterministic keyword router does this, so no API key is needed. It produces the same JSON an LLM would: `{"tool_name": ..., "arguments": {...}}`.
3. Validate the decision. The tool must be in the application's allow-list **and** exposed by the server. Unexpected arguments are refused, `topic` is required, and each argument's type is checked.
4. Only then call the tool through the MCP client.

Output (`docs/agent_demo_output.txt`, results shortened):

```text
Server tools: ['explain_topic', 'create_study_plan', 'generate_revision_checklist']

--- User: Create a 3-day plan to learn MCP.
Decision : {"tool_name": "create_study_plan", "arguments": {"topic": "MCP", "days": 3}}
Validated, called: create_study_plan

--- User: Explain MCP to a beginner.
Decision : {"tool_name": "explain_topic", "arguments": {"topic": "MCP", "level": "beginner"}}
Validated, called: explain_topic

--- User: Make a revision checklist for FastAPI.
Decision : {"tool_name": "generate_revision_checklist", "arguments": {"topic": "FastAPI"}}
Validated, called: generate_revision_checklist

--- Forced bad decision: forbidden tool
Decision : {"tool_name": "delete_all_files", "arguments": {"path": "/"}}
REJECTED before calling MCP: Tool not allowed: 'delete_all_files'

--- Forced bad decision: missing topic
Decision : {"tool_name": "create_study_plan", "arguments": {"days": 3}}
REJECTED before calling MCP: create_study_plan requires: ['topic']

--- Forced bad decision: wrong type for days
Decision : {"tool_name": "create_study_plan", "arguments": {"topic": "MCP", "days": "three"}}
REJECTED before calling MCP: Argument 'days' must be int.
```

To use a real LLM, replace `choose_tool()` with a model call that returns JSON. `validate_decision()` and the MCP call stay the same.

## 8. Security notes

1. **Narrow, low-risk tools only.** All three tools are pure computations. They read no files, make no network calls, write nothing and send nothing. Nothing is destructive, so no approval gate is needed.
2. **Input validation in the tool.** Topics must be text, are trimmed and are limited to 100 characters. Empty topics return a structured `EMPTY_TOPIC` error instead of crashing.
3. **Risky values are limited.** `days` is clamped to 1–14, which stops huge outputs such as `days=100000`. `level` uses an allow-list. `quiz_prompt` clamps `num_questions` to 1–20.
4. **Two validation layers.** Types are checked by FastMCP and Pydantic on the server, and the agent application checks the allow-list, required arguments and types before any call. The model never calls tools directly.
5. **Structured errors, no stack traces.** Normal user mistakes return `{"ok": false, "error": {...}}`, and the error output does not leak internal details.
6. **Read-only resources without secrets.** `project://status` exposes limits and the tool list only, never keys, paths or environment variables.
7. **stdout is reserved for the protocol.** The server logs to **stderr** only (`logging` with `stream=sys.stderr`) and has no `print()`, so JSON-RPC messages are never corrupted. Logs record the tool name and safe parameters (`days`), not the full user content.
8. **Local transport.** stdio means the client starts the server as a child process. No network port is opened, so nothing is exposed to other machines.
9. **For a remote deployment** (Streamable HTTP), add authentication, origin validation, binding to `127.0.0.1` or a private network, rate limiting and audit logs.
10. **A tool that should not be in this server:** something like `delete_file(path)` or `send_email(to, body)`. Those are destructive or external actions that would need strong approval coming from the application, not from a model-generated `approved=True` argument.
