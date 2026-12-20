"""MCP server "study-assistant-tools".

Exposes small, low-risk learning tools for a study assistant:
  - Tools:     explain_topic, create_study_plan, generate_revision_checklist
  - Resources: project://course-outline, project://status (read-only)
  - Prompt:    quiz_prompt

Every tool returns a structured dict:
  success -> {"ok": True, ...}
  failure -> {"ok": False, "error": {"code": ..., "message": ..., "field": ...}}
Normal user mistakes (empty topic, bad level...) never raise: they return a
friendly structured error instead.

IMPORTANT: with stdio transport, stdout carries the protocol messages.
Logs therefore go to stderr only (never use print() in this file).
"""

import logging
import sys

from mcp.server.fastmcp import FastMCP

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[study-tools] %(levelname)s %(message)s",
)
log = logging.getLogger("study-tools")

mcp = FastMCP("study-assistant-tools")

# ---------------------------------------------------------------------------
# Safety limits
# ---------------------------------------------------------------------------
MIN_DAYS = 1
MAX_DAYS = 14
MAX_TOPIC_LENGTH = 100
ALLOWED_LEVELS = {"beginner", "intermediate", "advanced"}


def error(code: str, message: str, field: str | None = None) -> dict:
    """Build a friendly, structured error response."""
    return {"ok": False, "error": {"code": code, "message": message, "field": field}}


def validate_topic(topic: object) -> tuple[str | None, dict | None]:
    """Return (clean_topic, None) if valid, otherwise (None, error_dict)."""
    if not isinstance(topic, str):
        return None, error("INVALID_TYPE", "Topic must be text.", "topic")
    clean = " ".join(topic.split())  # trim + collapse whitespace
    if not clean:
        return None, error(
            "EMPTY_TOPIC",
            "Topic cannot be empty. Please give a subject, e.g. 'SQL joins'.",
            "topic",
        )
    if len(clean) > MAX_TOPIC_LENGTH:
        return None, error(
            "TOPIC_TOO_LONG",
            f"Topic is too long (max {MAX_TOPIC_LENGTH} characters).",
            "topic",
        )
    return clean, None


def clamp_days(days: int) -> tuple[int, str | None]:
    """Keep the number of study days between MIN_DAYS and MAX_DAYS."""
    if days < MIN_DAYS:
        return MIN_DAYS, f"Days was too low ({days}), so it was changed to {MIN_DAYS}."
    if days > MAX_DAYS:
        return MAX_DAYS, f"Days was too high ({days}), so it was changed to {MAX_DAYS}."
    return days, None


# ---------------------------------------------------------------------------
# Tools (all type: computation, risk: low, no side effects)
# ---------------------------------------------------------------------------
@mcp.tool()
def explain_topic(topic: str, level: str = "beginner") -> dict:
    """Create a structured explanation outline for a topic.

    level must be one of: beginner, intermediate, advanced (default beginner).
    """
    log.info("tool=explain_topic")
    clean, err = validate_topic(topic)
    if err:
        return err

    warning = None
    normalized_level = level.strip().lower() if isinstance(level, str) else ""
    if normalized_level not in ALLOWED_LEVELS:
        warning = f"Unknown level '{level}', so 'beginner' was used."
        normalized_level = "beginner"

    return {
        "ok": True,
        "topic": clean,
        "level": normalized_level,
        "warning": warning,
        "outline": [
            {"section": "Definition", "goal": f"What is {clean}, in one sentence?"},
            {"section": "Simple explanation", "goal": f"Explain {clean} with an analogy."},
            {"section": "Practical example", "goal": f"Show {clean} used in a real case."},
            {"section": "Common mistakes", "goal": f"List typical errors with {clean}."},
            {"section": "Short summary", "goal": "Recap the 3 key ideas."},
        ],
    }


@mcp.tool()
def create_study_plan(topic: str, days: int = 3) -> dict:
    """Create a day-by-day study plan. days is clamped between 1 and 14."""
    log.info("tool=create_study_plan days=%s", days)
    clean, err = validate_topic(topic)
    if err:
        return err

    safe_days, warning = clamp_days(days)
    plan = [
        {
            "day": day,
            "focus": f"Study part {day} of {safe_days} of {clean}",
            "task": f"Review {clean} for 45 minutes.",
            "practice": "Write 5 key points and answer 3 questions.",
        }
        for day in range(1, safe_days + 1)
    ]

    return {
        "ok": True,
        "topic": clean,
        "requested_days": days,
        "days": safe_days,
        "warning": warning,
        "plan": plan,
    }


@mcp.tool()
def generate_revision_checklist(topic: str) -> dict:
    """Generate a short checklist for reviewing a topic."""
    log.info("tool=generate_revision_checklist")
    clean, err = validate_topic(topic)
    if err:
        return err

    return {
        "ok": True,
        "topic": clean,
        "checklist": [
            f"Define {clean} in your own words.",
            f"List the main components of {clean}.",
            f"Explain one practical use case for {clean}.",
            f"Identify two common mistakes related to {clean}.",
            f"Create one mini example using {clean}.",
        ],
    }


# ---------------------------------------------------------------------------
# Read-only resources
# ---------------------------------------------------------------------------
@mcp.resource("project://course-outline")
def course_outline() -> str:
    """Modules of the course (read-only)."""
    return (
        "Core modules: AI foundations, APIs, backend, database, RAG, "
        "agents, MCP, deployment."
    )


@mcp.resource("project://status")
def server_status() -> str:
    """Server status and safety limits (read-only, no secrets)."""
    return (
        "status: running\n"
        "transport: stdio\n"
        "tools: explain_topic, create_study_plan, generate_revision_checklist\n"
        f"limits: days {MIN_DAYS}-{MAX_DAYS}, topic max {MAX_TOPIC_LENGTH} chars\n"
        "side_effects: none (all tools are read-only computations)"
    )


# ---------------------------------------------------------------------------
# Prompt template
# ---------------------------------------------------------------------------
@mcp.prompt()
def quiz_prompt(topic: str, num_questions: int = 5) -> str:
    """Reusable prompt to ask a model for a quiz."""
    num_questions = max(1, min(num_questions, 20))
    return (
        f"Create {num_questions} multiple-choice questions about {topic}. "
        "Include answers and explanations."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
