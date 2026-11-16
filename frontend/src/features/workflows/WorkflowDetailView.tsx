import { useCallback, useEffect, useState } from "react";
import { api, type WorkflowDetailResponse, type WorkflowEventMessage } from "../../api/client";
import { useWorkflowEvents } from "./useWorkflowEvents";

const EVENT_LABELS: Record<string, string> = {
  workflow_created: "Workflow created",
  workflow_started: "Workflow started",
  workflow_resumed: "Workflow resumed",
  node_started: "Node started",
  node_completed: "Node completed",
  plan_created: "Plan created",
  task_started: "Task started",
  task_completed: "Task completed",
  task_failed: "Task failed",
  approval_requested: "Approval requested",
  approval_decided: "Approval decided",
  research_completed: "Workflow completed",
  research_failed: "Workflow failed",
  workflow_cancelled: "Workflow cancelled",
};

function describeEvent(event: WorkflowEventMessage): string {
  const payload = event.payload;
  switch (event.event_type) {
    case "node_started":
    case "node_completed":
      return typeof payload.node === "string" ? payload.node : "";
    case "plan_created": {
      const tasks = Array.isArray(payload.tasks) ? payload.tasks.length : null;
      return typeof payload.revision === "number"
        ? `revision ${payload.revision}${tasks !== null ? `, ${tasks} task(s)` : ""}`
        : "";
    }
    case "task_started":
    case "task_completed":
    case "task_failed":
      return typeof payload.task === "string"
        ? payload.task
        : typeof payload.task_id === "string"
          ? payload.task_id
          : "";
    case "approval_requested":
    case "approval_decided":
      return [
        typeof payload.action === "string" ? payload.action : "",
        typeof payload.decision === "string" ? payload.decision : "",
        typeof payload.reason === "string" && payload.reason ? `("${payload.reason}")` : "",
      ]
        .filter(Boolean)
        .join(" ");
    case "research_completed":
      return "";
    case "research_failed":
      return typeof payload.error === "string" ? payload.error : "";
    case "workflow_cancelled":
      return typeof payload.reason === "string" ? payload.reason : "";
    default:
      return "";
  }
}

const TASK_STATUS_COLORS: Record<string, string> = {
  pending: "#888",
  ready: "#888",
  running: "#0a58ca",
  done: "green",
  failed: "crimson",
};

export default function WorkflowDetailView({
  workflowId,
  onBack,
}: {
  workflowId: string;
  onBack: () => void;
}) {
  const [detail, setDetail] = useState<WorkflowDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resuming, setResuming] = useState(false);
  const { events, status, terminal } = useWorkflowEvents(workflowId);

  const refresh = useCallback(async () => {
    try {
      setDetail(await api.getWorkflow(workflowId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflow");
    }
  }, [workflowId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Refresh the snapshot on node/terminal events so status, artifacts and
  // usage stay current without polling.
  useEffect(() => {
    if (events.length > 0) void refresh();
  }, [events, refresh]);

  async function resume(): Promise<void> {
    setResuming(true);
    try {
      setDetail(await api.resumeWorkflow(workflowId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resume failed");
    } finally {
      setResuming(false);
    }
  }

  const running = detail?.lock_held ?? false;
  const resumable = detail !== null && !terminal && !running;

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 720, margin: "2rem auto", padding: "0 1rem" }}>
      <button type="button" onClick={onBack}>← Projects</button>

      {error && <p style={{ color: "crimson" }}>⚠ {error}</p>}

      {detail === null ? (
        <p>Loading workflow…</p>
      ) : (
        <>
          <h1>Workflow</h1>
          <p style={{ whiteSpace: "pre-wrap" }}>{detail.goal}</p>
          <p>
            status <strong>{detail.status}</strong>
            {" · usage " }
            {detail.usage.calls} LLM calls · {detail.usage.total_tokens} tokens
            {running && <span style={{ color: "green" }}> · running…</span>}
            {" · stream "}
            <span style={{ color: status === "open" ? "green" : "gray" }}>{status}</span>
          </p>

          {detail.plan && (
            <section>
              <h2>Plan (revision {detail.plan.revision})</h2>
              {detail.plan.summary && <p style={{ color: "#555" }}>{detail.plan.summary}</p>}
            </section>
          )}

          {detail.tasks.length > 0 && (
            <section>
              <h2>Task DAG</h2>
              <ul>
                {detail.tasks.map((task) => (
                  <li key={task.id}>
                    <strong>{task.title}</strong>{" "}
                    <span style={{ color: TASK_STATUS_COLORS[task.status] ?? "inherit" }}>
                      {task.status}
                    </span>{" "}
                    <span style={{ color: "#555" }}>
                      {task.assigned_agent} · attempt {task.attempt}
                      {task.depends_on.length > 0 &&
                        ` · after ${task.depends_on.length} dependent task(s)`}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {resumable && (
            <p>
              <button type="button" onClick={() => void resume()} disabled={resuming}>
                {resuming ? "Resuming…" : "Resume run"}
              </button>
            </p>
          )}

          {detail.artifacts.length > 0 && (
            <section>
              <h2>Artifacts</h2>
              <ul>
                {detail.artifacts.map((artifact) => (
                  <li key={artifact.id}>
                    <strong>{artifact.kind}</strong> {artifact.path}
                    {artifact.summary && <div style={{ color: "#555" }}>{artifact.summary}</div>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {detail.agent_runs.length > 0 && (
            <section>
              <h2>Agent runs</h2>
              <ul>
                {detail.agent_runs.map((run) => (
                  <li key={run.id}>
                    <strong>{run.agent}</strong> — {run.status}
                    {run.error && <div style={{ color: "crimson" }}>{run.error}</div>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section>
            <h2>Event stream</h2>
            {events.length === 0 ? (
              <p>Waiting for events…</p>
            ) : (
              <ol style={{ lineHeight: 1.6 }}>
                {events.map((event) => {
                  const isTerminal = event.event_type === "research_completed";
                  const isFailure = event.event_type === "research_failed";
                  return (
                    <li
                      key={event.id}
                      style={{
                        color: isFailure ? "crimson" : isTerminal ? "green" : "inherit",
                      }}
                    >
                      <strong>{EVENT_LABELS[event.event_type] ?? event.event_type}</strong>
                      {describeEvent(event) && <> — {describeEvent(event)}</>}
                      <div style={{ color: "#888", fontSize: "0.85em" }}>{event.created_at}</div>
                    </li>
                  );
                })}
              </ol>
            )}
          </section>
        </>
      )}
    </main>
  );
}
