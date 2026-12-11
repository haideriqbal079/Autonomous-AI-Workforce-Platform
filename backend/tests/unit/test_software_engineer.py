"""Software Engineer agent unit tests: no LLM, no real Docker.

The graph runs against the canned ``FakeCodeGateway`` and the
``FakeSandboxClient``, so these tests verify the wiring and the honesty
contract: generated files reach the sandbox (never the host), execution
evidence is attached in code from the real result, and a failing program
completes with a report that says so.
"""

import pytest

from app.agents.orchestrator.scheduler import TaskView
from app.agents.shared.tasks import TaskContext
from app.agents.software_engineer.agent import SoftwareEngineerAgent
from app.agents.software_engineer.graph import SANDBOX_NOTE, build_software_graph
from app.agents.software_engineer.schemas import CodePlan, CodeSubmission
from app.integrations.sandbox import SandboxResult, SandboxSpec
from tests.fakes import (
    FakeCodeGateway,
    FakeSandboxClient,
    software_responses,
)

pytestmark = pytest.mark.unit


def _task() -> TaskView:
    import uuid

    return TaskView(id=uuid.uuid4(), title="Build greeter script", description="Print a greeting.")


def _agent(
    sandbox: SandboxResult | FakeSandboxClient | None = None,
) -> SoftwareEngineerAgent:
    if isinstance(sandbox, FakeSandboxClient):
        sandbox_client = sandbox
    else:
        sandbox_client = FakeSandboxClient(sandbox)
    return SoftwareEngineerAgent(
        FakeCodeGateway(software_responses()),
        sandbox=sandbox_client,
    )


class TestSchemas:
    def test_plan_entrypoint_must_be_a_planned_file(self) -> None:
        with pytest.raises(ValueError, match="entrypoint"):
            CodePlan(
                approach="a",
                files=[{"path": "main.py", "purpose": "p"}],
                entrypoint="run.py",
            )

    def test_submission_entrypoint_must_be_a_submitted_file(self) -> None:
        with pytest.raises(ValueError, match="entrypoint"):
            CodeSubmission(
                files=[{"path": "main.py", "content": "print(1)"}],
                entrypoint="other.py",
            )

    def test_rejects_directory_paths(self) -> None:
        with pytest.raises(ValueError, match="plain file name"):
            CodeSubmission(
                files=[{"path": "pkg/main.py", "content": "print(1)"}],
                entrypoint="pkg/main.py",
            )

    def test_language_is_pinned_to_python(self) -> None:
        with pytest.raises(ValueError):
            CodePlan(
                approach="a",
                language="javascript",  # type: ignore[arg-type]
                files=[{"path": "main.py", "purpose": "p"}],
                entrypoint="main.py",
            )

    def test_tolerates_list_purpose_from_model(self) -> None:
        plan = CodePlan(
            approach="a",
            files=[{"path": "main.py", "purpose": ["validate", "normalize"]}],
            entrypoint="main.py",
        )
        assert plan.files[0].purpose == "validate; normalize"


class TestGraph:
    async def test_happy_path_runs_generated_code_in_sandbox(self) -> None:
        sandbox = FakeSandboxClient(
            SandboxResult(
                exit_code=0,
                stdout="hello from the sandbox\n",
                stderr="",
                timed_out=False,
                duration_ms=12,
            )
        )
        agent = _agent(sandbox)
        final = await build_software_graph(agent).ainvoke(
            {
                "instruction": "Print a greeting.",
                "supplied_context": "",
            }
        )
        # Exactly one sandbox execution, running the entrypoint in a workspace.
        assert len(sandbox.specs) == 1
        spec: SandboxSpec = sandbox.specs[0]
        assert spec.command == ["python", "hello.py"]
        assert spec.workspace is not None
        # Assert against the snapshot the sandbox took *during* run(), not the
        # path: the workspace is ephemeral and is removed once execution ends
        # (see TestWorkspaceLifecycle for that contract).
        assert sandbox.workspace_snapshots == [
            {"hello.py": "print('hello from the sandbox')\n"}
        ]
        # Execution evidence is attached in code from the real result.
        execution = final["report"]["execution"]
        assert execution["exit_code"] == 0
        assert execution["stdout"] == "hello from the sandbox\n"
        assert execution["timed_out"] is False
        assert execution["command"] == ["python", "hello.py"]
        # Narrative + structural fields.
        report = final["report"]
        assert report["entrypoint"] == "hello.py"
        assert report["files"] == [{"path": "hello.py", "purpose": "Prints the greeting"}]
        assert SANDBOX_NOTE in report["limitations"]

    async def test_failing_program_completes_with_honest_report(self) -> None:
        sandbox = FakeSandboxClient(
            SandboxResult(
                exit_code=1,
                stdout="",
                stderr="Traceback ... RuntimeError: boom",
                timed_out=False,
                duration_ms=30,
            )
        )
        agent = _agent(sandbox)
        final = await build_software_graph(agent).ainvoke(
            {"instruction": "Print a greeting.", "supplied_context": ""}
        )
        # A failing program is NOT a task failure: the run completes and the
        # report carries the failure evidence verbatim.
        execution = final["report"]["execution"]
        assert execution["exit_code"] == 1
        assert "RuntimeError" in execution["stderr"]

    async def test_sandbox_infrastructure_failure_propagates(self) -> None:
        from app.integrations.sandbox import SandboxUnavailableError

        class Unavailable:
            async def run(self, spec: SandboxSpec) -> SandboxResult:
                raise SandboxUnavailableError("docker down")

        agent = SoftwareEngineerAgent(FakeCodeGateway(software_responses()), sandbox=Unavailable())
        with pytest.raises(SandboxUnavailableError):
            await build_software_graph(agent).ainvoke(
                {"instruction": "Print a greeting.", "supplied_context": ""}
            )


class TestWorkspaceLifecycle:
    """Regression coverage for the workspace hand-off: the files the agent
    generates must land in the exact directory the sandbox mounts, and that
    directory is ephemeral — removed as soon as the execution returns."""

    async def test_generated_files_are_present_at_the_sandbox_boundary(self) -> None:
        sandbox = FakeSandboxClient()
        await build_software_graph(_agent(sandbox)).ainvoke(
            {"instruction": "Print a greeting.", "supplied_context": ""}
        )
        spec: SandboxSpec = sandbox.specs[0]
        snapshot = sandbox.workspace_snapshots[0]
        assert snapshot == {"hello.py": "print('hello from the sandbox')\n"}
        # The command runs a file that really is inside the mounted workspace.
        assert spec.command[-1] in snapshot

    async def test_workspace_is_removed_after_execution(self) -> None:
        sandbox = FakeSandboxClient()
        await build_software_graph(_agent(sandbox)).ainvoke(
            {"instruction": "Print a greeting.", "supplied_context": ""}
        )
        workspace = sandbox.specs[0].workspace
        assert workspace is not None
        # Ephemeral by design: the path is dead once the run returns, so
        # observing the hand-off must happen at the boundary, not afterwards.
        assert not workspace.exists()


class TestExecuteTask:
    async def test_outcome_carries_code_files_and_report(self) -> None:
        outcome = await _agent(
            SandboxResult(exit_code=0, stdout="ok\n", stderr="", timed_out=False, duration_ms=5)
        ).execute_task(_task(), TaskContext(instruction="Print a greeting."))
        names = [draft.name for draft in outcome.artifacts]
        assert names == ["hello.py", "report.json"]
        kinds = [draft.kind for draft in outcome.artifacts]
        assert kinds == ["code_file", "report"]
        assert outcome.summary == (
            "Greeting script created and executed in the sandbox."
        )
        report_content = outcome.artifacts[1].content
        assert report_content["execution"]["exit_code"] == 0

    async def test_instruction_falls_back_to_task_title(self) -> None:
        outcome = await _agent().execute_task(_task(), TaskContext())
        assert outcome.artifacts  # ran to completion with the fallback instruction


class TestRebuildContract:
    async def test_with_tracking_preserves_the_injected_sandbox(self) -> None:
        from app.agents.shared.tracking import TrackingGateway
        from tests.fakes import FakeLlmCallSink, FakeResearchGateway, research_responses

        sandbox = FakeSandboxClient()
        agent = SoftwareEngineerAgent(
            FakeCodeGateway(software_responses()),
            model="custom-model",
            temperature=0.3,
            sandbox=sandbox,
        )
        tracking = TrackingGateway(
            FakeResearchGateway(research_responses()), FakeLlmCallSink()
        )
        rebuilt = agent.with_tracking(tracking)
        assert type(rebuilt) is SoftwareEngineerAgent
        assert rebuilt.gateway is tracking
        assert rebuilt.model == "custom-model"
        assert rebuilt.temperature == 0.3
        # A rebuild that fell back to the process-wide client would bypass
        # the test double and hit real Docker.
        assert rebuilt.sandbox is sandbox


class TestSupervisorDispatch:
    async def test_mixed_plan_dispatches_both_specialists(self) -> None:
        """A plan assigning research_analyst AND software_engineer routes each
        task to its own agent through the M2 dispatch contract, and the
        implementation's mandatory review + QA gates run before completion."""
        from langgraph.checkpoint.memory import MemorySaver

        from app.agents.code_reviewer.agent import CodeReviewerAgent
        from app.agents.orchestrator.graph import build_supervisor_graph, resume_command
        from app.agents.project_manager.agent import ProjectManagerAgent
        from app.agents.qa_engineer.agent import QaEngineerAgent
        from app.agents.research_analyst.agent import ResearchAnalystAgent
        from app.integrations.checkpoint import build_serde
        from app.workers.tasks import ORCHESTRATOR_STATE_TYPES
        from tests.fakes import (
            FakeLlmCallSink,
            FakeOrchestrationStore,
            FakePlanningGateway,
            FakeQaGateway,
            FakeResearchGateway,
            FakeReviewerGateway,
            gate_qa_responses,
            mixed_plan_payload,
            research_responses,
        )

        store = FakeOrchestrationStore()
        pm = ProjectManagerAgent(FakePlanningGateway([mixed_plan_payload()]))
        software = SoftwareEngineerAgent(
            FakeCodeGateway(software_responses()),
            sandbox=FakeSandboxClient(
                SandboxResult(
                    exit_code=0,
                    stdout="hello from the sandbox\n",
                    stderr="",
                    timed_out=False,
                    duration_ms=5,
                )
            ),
        )
        research = ResearchAnalystAgent(FakeResearchGateway(research_responses()))
        reviewer = CodeReviewerAgent(FakeReviewerGateway())
        qa = QaEngineerAgent(
            FakeQaGateway(gate_qa_responses()),
            sandbox=FakeSandboxClient(
                SandboxResult(
                    exit_code=0,
                    stdout="hello from the sandbox\n",
                    stderr="",
                    timed_out=False,
                    duration_ms=5,
                )
            ),
        )
        agents = {
            "software_engineer": software,
            "code_reviewer": reviewer,
            "qa_engineer": qa,
        }
        config = {"configurable": {"thread_id": "wf-se-test"}}
        graph = build_supervisor_graph(
            pm=pm,
            specialists=lambda name: agents.get(name, research),
            store=store,
            budget=None,
            call_sink_factory=lambda run_id: FakeLlmCallSink(),
            checkpointer=MemorySaver(serde=build_serde(ORCHESTRATOR_STATE_TYPES)),
        )
        await graph.ainvoke({"goal": "Research and build a greeter."}, config)
        store.decision = {"decision": "approved", "reason": "ok"}
        await graph.ainvoke(resume_command(store.decision), config)

        assert store.completed is True
        # The SE task produced its code file (the research tasks only produce
        # report.json): code_file artifacts prove the routing worked.
        assert store.artifact_names.count("hello.py") == 1
        assert store.artifact_names.count("report.json") == 3
        assert store.tasks["review-greeter"]["status"] == "done"
        assert store.tasks["verify-greeter"]["status"] == "done"
        passed = [
            payload for name, payload in store.gate_events if name == "gate_passed"
        ]
        assert [payload["state"] for payload in passed] == ["passed"]
        assert passed[0]["review_verdict"] == "approved_with_suggestions"
        assert passed[0]["verification_verdict"] == "passed"
