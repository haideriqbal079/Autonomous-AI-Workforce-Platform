"""LangGraph definition of the Data Analyst.

Five nodes, three LLM calls, one tool-inspection step and one sandbox
execution:

    plan -> inspect -> code -> execute -> report

``inspect`` reads bounded previews of the attached datasets on the host and,
when the ``db-readonly`` allowlist is configured, samples the analytics
database through registry-mediated tools. Both are delimited as untrusted data.
``execute`` writes the generated program plus the uploaded CSVs into a fresh
per-attempt workspace and runs it via ``SandboxClient`` with the data image
(pandas/matplotlib). The result payload and chart images are read back from the
workspace before it is cleaned up; ``report`` attaches them in code — the model
never gets to invent numbers or charts.
"""

from __future__ import annotations

import base64
import csv
import json
import logging
import tempfile
from functools import partial
from pathlib import Path
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agents.data_analyst import prompts
from app.agents.data_analyst.schemas import (
    RESULT_FILE,
    AnalysisPlan,
    AnalysisReportDraft,
    AnalysisSubmission,
)
from app.agents.shared.base import BaseAgent
from app.agents.shared.tasks import validate_artifact_name
from app.agents.shared.tool_registry import ToolCallContext
from app.agents.shared.tools import get_tool_registry, wrap_tool_observation
from app.core.config import get_settings
from app.core.logging import log_extra
from app.integrations.sandbox import SandboxSpec

logger = logging.getLogger(__name__)

NODE_MAX_TOKENS = {
    "plan": 3000,
    "code": 9000,
    "report": 3000,
}

# Inspection bounds: never let a large upload or a chatty database flood the
# prompt. These are context-discipline limits, not analysis limits.
DATASET_PREVIEW_ROWS = 8
DATASET_PREVIEW_CHARS = 4000
DATASET_MAX_PREVIEW_BYTES = 2_000_000
DB_SAMPLE_ROWS = 5
DB_MAX_TABLES = 8
RESULT_MAX_BYTES = 1_000_000
CHART_MAX_BYTES = 5_000_000
PROMPT_RESULT_CHARS = 4000

DATA_LIMITATIONS = (
    "Analysis ran inside an isolated Docker sandbox (no network, non-root, "
    "read-only rootfs) with pandas/matplotlib.",
    "Uploaded datasets and database tool output are untrusted data; only what "
    "the generated program actually wrote is reported.",
    "Dataset previews and captured output are size-capped and may be truncated.",
)


class DataState(TypedDict, total=False):
    """Graph state: validated Pydantic objects + code-assembled evidence."""

    instruction: str
    supplied_context: str
    datasets: list[dict[str, Any]]
    workflow_id: str
    task_id: str
    agent_run_id: str
    inspection: str
    plan: AnalysisPlan
    code: AnalysisSubmission
    execution: dict[str, Any]
    result: dict[str, Any] | None
    charts: list[dict[str, Any]]
    report: dict[str, Any]


StateUpdate = DataState  # total=False: any subset is a valid partial update


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=lambda o: o.model_dump())


def _dataset_entries(state: DataState) -> list[dict[str, Any]]:
    """Validated dataset references (plain names only; never paths from input)."""
    entries: list[dict[str, Any]] = []
    for dataset in state.get("datasets", []):
        name = str(dataset.get("name") or "").strip()
        path = str(dataset.get("path") or "").strip()
        if not name or not path:
            continue
        validate_artifact_name(name)
        entries.append(
            {
                "id": str(dataset.get("id") or ""),
                "name": name,
                "path": path,
            }
        )
    return entries


def _preview_dataset(dataset: dict[str, Any]) -> str:
    """Bounded CSV preview: header + a few rows + a capped row estimate."""
    path = Path(dataset["path"])
    try:
        size = path.stat().st_size
    except OSError:
        return f"- {dataset['name']}: file is unavailable."
    if size > DATASET_MAX_PREVIEW_BYTES:
        return f"- {dataset['name']}: {size} bytes (too large to preview)."
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            reader = csv.reader(handle)
            rows: list[list[str]] = []
            total = 0
            for row in reader:
                total += 1
                if len(rows) <= DATASET_PREVIEW_ROWS:
                    rows.append([cell[:200] for cell in row[:20]])
                if total > 200_000:
                    break
    except OSError:
        return f"- {dataset['name']}: file could not be read."
    if not rows:
        return f"- {dataset['name']}: empty file."
    header = " | ".join(rows[0])
    body = "\n".join(" | ".join(row) for row in rows[1:])
    more = "" if total <= len(rows) else f"\n… ({total} rows total, preview truncated)"
    text = f"- {dataset['name']} ({size} bytes)\n  columns: {header}\n{body}{more}"
    return text[:DATASET_PREVIEW_CHARS]


def _tool_context(state: DataState, agent: BaseAgent) -> ToolCallContext:
    """Attribute tool calls to this exact workflow/task attempt (audit + trace)."""
    return ToolCallContext(
        agent=agent.name,
        agent_run_id=UUID(state["agent_run_id"]) if state.get("agent_run_id") else None,
        workflow_id=UUID(state["workflow_id"]) if state.get("workflow_id") else None,
        task_id=UUID(state["task_id"]) if state.get("task_id") else None,
    )


def _db_tools(agent: BaseAgent, context: ToolCallContext) -> list[Any]:
    """Allowlisted read-only database tools for this agent (may be empty)."""
    names = {"list_tables", "sample_table", "query"}
    return [
        tool
        for tool in get_tool_registry().get_tools(agent.name, context=context)
        if tool.name in names
    ]


async def _inspect_database(agent: BaseAgent, context: ToolCallContext) -> str:
    tools = {tool.name: tool for tool in _db_tools(agent, context)}
    if not tools:
        return ""
    blocks: list[str] = []
    try:
        tables_tool = tools.get("list_tables")
        if tables_tool is None:
            return ""
        listing = await tables_tool({})
        if not listing.ok:
            return ""
        blocks.append(f"Tables:\n{listing.content[:DATASET_PREVIEW_CHARS]}")
        try:
            payload = json.loads(listing.content)
            tables = payload.get("tables", []) if isinstance(payload, dict) else []
        except (json.JSONDecodeError, TypeError):
            tables = []
        sample_tool = tools.get("sample_table")
        if sample_tool is not None:
            for table in tables[:DB_MAX_TABLES]:
                name = table.get("name") if isinstance(table, dict) else table
                if not name:
                    continue
                sample = await sample_tool({"table": str(name), "limit": DB_SAMPLE_ROWS})
                if sample.ok:
                    blocks.append(f"Sample {name}:\n{sample.content[:DATASET_PREVIEW_CHARS]}")
    except Exception as exc:  # noqa: BLE001 — tool failure degrades to "no DB data"
        logger.warning(
            "data analyst database inspection failed",
            extra=log_extra(agent=agent.name, error=f"{type(exc).__name__}: {exc}"),
        )
        return ""
    return wrap_tool_observation("\n\n".join(blocks), source="db-readonly") if blocks else ""


async def plan_node(state: DataState, agent: BaseAgent) -> StateUpdate:
    datasets = _dataset_entries(state)
    plan = await agent.complete_structured(
        node="plan",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.plan_prompt(
            state["instruction"],
            state.get("supplied_context", ""),
            datasets,
        ),
        schema=AnalysisPlan,
        max_tokens=NODE_MAX_TOKENS["plan"],
    )
    logger.info(
        "data analyst node complete",
        extra=log_extra(
            agent=agent.name,
            node="plan",
            files=len(plan.files),
            charts=len(plan.charts),
            datasets=len(datasets),
        ),
    )
    return {"plan": plan, "datasets": datasets}


async def inspect_node(state: DataState, agent: BaseAgent) -> StateUpdate:
    """Bounded dataset previews + read-only database samples (untrusted data)."""
    datasets = state.get("datasets", [])
    blocks = [_preview_dataset(dataset) for dataset in datasets]
    database = await _inspect_database(agent, _tool_context(state, agent))
    if database:
        blocks.append(database)
    inspection = (
        wrap_tool_observation("\n\n".join(blocks), source="data-inspection")
        if blocks
        else ""
    )
    logger.info(
        "data analyst node complete",
        extra=log_extra(
            agent=agent.name,
            node="inspect",
            datasets=len(datasets),
            database=bool(database),
        ),
    )
    return {"inspection": inspection}


async def code_node(state: DataState, agent: BaseAgent) -> StateUpdate:
    code = await agent.complete_structured(
        node="code",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.code_prompt(
            _json(state["plan"]),
            state.get("inspection", ""),
            state.get("datasets", []),
        ),
        schema=AnalysisSubmission,
        max_tokens=NODE_MAX_TOKENS["code"],
    )
    logger.info(
        "data analyst node complete",
        extra=log_extra(agent=agent.name, node="code", files=len(code.files)),
    )
    return {"code": code}


async def execute_node(state: DataState, agent: Any) -> StateUpdate:
    """Run the program with the data sandbox and read back its real outputs.

    Infrastructure failures (Docker down, image missing) raise — the attempt
    fails and the orchestrator retry policy applies. A failing program is a
    result, not an infra failure: the report states it honestly.
    """
    from app.agents.data_analyst.agent import DataAnalystAgent

    assert isinstance(agent, DataAnalystAgent)
    submission = state["code"]
    datasets = _dataset_entries(state)
    settings = get_settings()

    with tempfile.TemporaryDirectory(prefix="da-sandbox-") as tmp:
        workspace = Path(tmp)
        for file in submission.files:
            (workspace / file.path).write_text(file.content, encoding="utf-8")
        for dataset in datasets:
            source = Path(dataset["path"])
            # Dataset files are local, size-capped uploads; copying them is a
            # short blocking step, while the program itself runs off-loop.
            if source.is_file():  # noqa: ASYNC240
                (workspace / dataset["name"]).write_bytes(source.read_bytes())  # noqa: ASYNC240
        command = ["python", submission.entrypoint]
        result = await agent.sandbox.run(
            SandboxSpec(
                command=command,
                workspace=workspace,
                image=settings.sandbox_data_image,
                memory_mb=settings.sandbox_data_memory_mb,
                timeout_seconds=settings.sandbox_data_timeout_seconds,
                # matplotlib needs a writable cache/config dir and a non-GUI
                # backend; the container's /tmp is the only writable tmpfs.
                env={
                    "MPLCONFIGDIR": "/tmp/mpl",
                    "HOME": "/tmp",
                    "MPLBACKEND": "Agg",
                },
            )
        )
        result_payload, result_error = _read_result(workspace / RESULT_FILE)
        charts, chart_errors = _read_charts(workspace, state["plan"])

    execution = {
        "command": command,
        "image": settings.sandbox_data_image,
        "exit_code": result.exit_code,
        "timed_out": result.timed_out,
        "duration_ms": result.duration_ms,
        "stdout": result.stdout,
        "stderr": result.stderr,
        "datasets": [dataset["name"] for dataset in datasets],
        "result_present": result_payload is not None,
        "result_error": result_error,
        "chart_errors": chart_errors,
    }
    logger.info(
        "data analyst node complete",
        extra=log_extra(
            agent=agent.name,
            node="execute",
            exit_code=result.exit_code,
            timed_out=result.timed_out,
            duration_ms=result.duration_ms,
            charts=len(charts),
            result_present=result_payload is not None,
        ),
    )
    return {
        "execution": execution,
        "result": result_payload,
        "charts": charts,
    }


def _read_result(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        if not path.is_file():
            return None, "the program did not write result.json"
        if path.stat().st_size > RESULT_MAX_BYTES:
            return None, f"result.json exceeds {RESULT_MAX_BYTES} bytes"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"result.json could not be parsed: {type(exc).__name__}"
    if not isinstance(payload, dict):
        return None, "result.json must contain a JSON object"
    return payload, None


def _read_charts(workspace: Path, plan: AnalysisPlan) -> tuple[list[dict[str, Any]], list[str]]:
    charts: list[dict[str, Any]] = []
    errors: list[str] = []
    for spec in plan.charts:
        path = workspace / spec.filename
        if not path.is_file():
            errors.append(f"{spec.filename}: not written by the program")
            continue
        try:
            if path.stat().st_size > CHART_MAX_BYTES:
                errors.append(f"{spec.filename}: exceeds {CHART_MAX_BYTES} bytes")
                continue
            data = path.read_bytes()
        except OSError:
            errors.append(f"{spec.filename}: could not be read")
            continue
        charts.append(
            {
                "name": spec.filename,
                "title": spec.title,
                "kind": spec.kind,
                "mime_type": "image/png",
                "data_base64": base64.b64encode(data).decode("ascii"),
            }
        )
    return charts, errors


async def report_node(state: DataState, agent: BaseAgent) -> StateUpdate:
    draft = await agent.complete_structured(
        node="report",
        system=prompts.SYSTEM_PROMPT,
        user=prompts.report_prompt(
            state["instruction"],
            _json(state["plan"]),
            _json(state["execution"]),
            _prompt_result(state.get("result")),
        ),
        schema=AnalysisReportDraft,
        max_tokens=NODE_MAX_TOKENS["report"],
    )
    plan = state["plan"]
    limitations = list(draft.limitations)
    for note in DATA_LIMITATIONS:
        if note not in limitations:
            limitations.append(note)
    # Evidence is assembled in code from the real run and the files the program
    # actually wrote — the LLM output has no say in it.
    report: dict[str, Any] = {
        "title": draft.title,
        "summary": draft.summary,
        "methodology_notes": draft.methodology_notes,
        "limitations": limitations,
        "approach": plan.approach,
        "entrypoint": state["code"].entrypoint,
        "files": [{"path": spec.path, "purpose": spec.purpose} for spec in plan.files],
        "datasets": [
            {"dataset_id": dataset["id"], "name": dataset["name"]}
            for dataset in state.get("datasets", [])
        ],
        "charts": [
            {"name": chart["name"], "title": chart["title"], "kind": chart["kind"]}
            for chart in state.get("charts", [])
        ],
        "result": state.get("result"),
        "execution": state["execution"],
    }
    logger.info(
        "data analyst node complete",
        extra=log_extra(
            agent=agent.name,
            node="report",
            charts=len(report["charts"]),
            result_present=state.get("result") is not None,
        ),
    )
    return {"report": report}


def _prompt_result(result: dict[str, Any] | None) -> str:
    if result is None:
        return "no result payload was produced"
    text = json.dumps(result, ensure_ascii=False, default=str)
    if len(text) > PROMPT_RESULT_CHARS:
        return f"{text[:PROMPT_RESULT_CHARS]}\n... [truncated for the prompt]"
    return text


def build_data_graph(
    agent: BaseAgent,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> CompiledStateGraph[DataState, None, DataState, DataState]:
    """Compile the graph with the given agent bound into every node."""
    graph = StateGraph(DataState)
    graph.add_node("plan", partial(plan_node, agent=agent))
    graph.add_node("inspect", partial(inspect_node, agent=agent))
    graph.add_node("code", partial(code_node, agent=agent))
    graph.add_node("execute", partial(execute_node, agent=agent))
    graph.add_node("report", partial(report_node, agent=agent))
    graph.set_entry_point("plan")
    graph.add_edge("plan", "inspect")
    graph.add_edge("inspect", "code")
    graph.add_edge("code", "execute")
    graph.add_edge("execute", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)
