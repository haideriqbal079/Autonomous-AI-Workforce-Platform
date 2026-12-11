"""Debug harness for the M2 generalized dispatch path (run from ``backend/``).

Verifies by hand what the unit tests assert: the supervisor graph dispatches
a stub specialist through ``execute_task`` → TaskOutcome → store, with
composed instructions and upstream artifact summaries.

Run: ``backend$ .venv\\Scripts\\python.exe scripts\\debug_dispatch.py``

Notes:
- ``StubSpecialist.__init__`` accepts/forwards ``model``/``temperature`` —
  ``BaseAgent.with_tracking`` rebuilds the agent with those kwargs, so a stub
  with a narrow constructor fails with TypeError mid-dispatch.
- The checkpointer is built with the app's serde allowlist
  (``build_serde(ORCHESTRATOR_STATE_TYPES)``) — a bare MemorySaver warns
  "Deserializing unregistered type TaskPlan" and will be rejected in a future
  langgraph version.
"""

import asyncio
from typing import Any

from langgraph.checkpoint.memory import MemorySaver

from app.agents.orchestrator.graph import build_supervisor_graph, resume_command
from app.agents.project_manager.agent import ProjectManagerAgent
from app.agents.shared.base import BaseAgent
from app.agents.shared.tasks import ArtifactDraft, TaskContext, TaskOutcome
from app.integrations.checkpoint import build_serde
from app.workers.tasks import ORCHESTRATOR_STATE_TYPES
from tests.fakes import (
    FakeLlmCallSink,
    FakeOrchestrationStore,
    FakePlanningGateway,
    FakeResearchGateway,
    dependent_plan_payload,
    research_responses,
)

CONFIG = {"configurable": {"thread_id": "wf-debug"}}


class StubSpecialist(BaseAgent):
    """Minimal specialist double: no LLM, records the dispatch context."""

    name = "research_analyst"

    received: list[tuple[Any, dict[str, str]]] = []

    def __init__(self, gateway: Any, **kwargs: Any) -> None:
        # ``**kwargs`` is required: with_tracking() rebuilds this agent with
        # model=.../temperature=... and a narrow __init__ breaks the dispatch.
        super().__init__(gateway, **kwargs)

    async def execute_task(self, task: Any, context: TaskContext) -> TaskOutcome:
        StubSpecialist.received.append((task, dict(context)))
        slug = task.title.lower().replace(" ", "-")
        return TaskOutcome(
            summary=f"stub result for {task.title}",
            artifacts=[
                ArtifactDraft(
                    name=f"{slug}-notes.txt",
                    kind="data",
                    content={"title": task.title},
                ),
                ArtifactDraft(name="report.json", kind="report", content={"done": True}),
            ],
        )


async def main() -> None:
    store = FakeOrchestrationStore()
    pm = ProjectManagerAgent(FakePlanningGateway([dependent_plan_payload()]))
    specialist = StubSpecialist(FakeResearchGateway(research_responses()))
    # Same serde allowlist the worker uses (see app/integrations/checkpoint.py)
    # so Pydantic state types deserialize without the strict-msgpack warning.
    serde = build_serde(ORCHESTRATOR_STATE_TYPES)
    checkpointer: MemorySaver = MemorySaver(serde=serde)  # type: ignore[call-arg]
    graph = build_supervisor_graph(
        pm=pm,
        specialists=lambda name: specialist,
        store=store,
        budget=None,
        call_sink_factory=lambda run_id: FakeLlmCallSink(),
        checkpointer=checkpointer,
    )

    await graph.ainvoke({"goal": "Assess the pilot.", "context": "ctx"}, CONFIG)
    state = await graph.aget_state(CONFIG)
    print("parked at:", state.next)
    store.decision = {"decision": "approved", "reason": "ok"}
    await graph.ainvoke(resume_command(store.decision), CONFIG)

    print("completed:", store.completed)
    print("artifact names:", store.artifact_names)
    for task, context in StubSpecialist.received:
        print(
            f"dispatch: {task.title!r} | instruction={context.get('instruction', '')!r} "
            f"| supplied_context={context.get('supplied_context', '')!r}"
        )
    for task_state in store.tasks.values():
        print(
            "task:", task_state["title"], "status:", task_state["status"],
            "error:", task_state.get("error"),
        )


if __name__ == "__main__":
    asyncio.run(main())
