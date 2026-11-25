import { useEffect, useState } from "react";
import {
  api,
  type HealthResponse,
  type ProjectList,
  type ProjectRead,
  type ReadinessResponse,
  type WorkflowCreatedResponse,
} from "../../api/client";

export default function ProjectsView({
  onWorkflowCreated,
  canWrite = true,
}: {
  onWorkflowCreated: (workflow: WorkflowCreatedResponse) => void;
  canWrite?: boolean;
}) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const [projects, setProjects] = useState<ProjectList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newProjectName, setNewProjectName] = useState("");
  const [selectedProject, setSelectedProject] = useState<ProjectRead | null>(null);
  const [goal, setGoal] = useState("");
  const [submitting, setSubmitting] = useState(false);

  async function refresh(): Promise<void> {
    try {
      const [h, r, p] = await Promise.all([api.health(), api.readiness(), api.listProjects()]);
      setHealth(h);
      setReadiness(r);
      setProjects(p);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error contacting the API");
    }
  }

  useEffect(() => {
    void refresh();
  }, []);

  async function createProject(): Promise<void> {
    if (!newProjectName.trim()) return;
    try {
      await api.createProject({ name: newProjectName.trim() });
      setNewProjectName("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create project");
    }
  }

  async function startResearch(): Promise<void> {
    if (!selectedProject || goal.trim().length < 10) return;
    setSubmitting(true);
    try {
      const created = await api.createWorkflow({ project_id: selectedProject.id, goal: goal.trim() });
      onWorkflowCreated(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start workflow");
    } finally {
      setSubmitting(false);
    }
  }

  const ready = readiness?.status === "ok";

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 720, margin: "2rem auto", padding: "0 1rem" }}>
      <h1>Autonomous AI Workforce Platform</h1>
      <p>
        <a href="#/approvals">Approval inbox →</a>
      </p>
      <p>
        API <strong>{health?.version ?? "…"}</strong> · environment{" "}
        <strong>{health?.environment ?? "…"}</strong> ·{" "}
        <span style={{ color: ready ? "green" : "crimson" }}>
          {readiness ? (ready ? "all services ready" : "services degraded") : "checking…"}
        </span>
      </p>

      {error && <p style={{ color: "crimson" }}>⚠ {error}</p>}

      {!canWrite && (
        <p style={{ color: "#666" }}>
          Your role is read-only. Ask an administrator for developer or manager access to create
          projects and run workflows.
        </p>
      )}

      <section>
        <h2>Projects</h2>
        {canWrite && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void createProject();
            }}
          >
            <input
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              placeholder="New project name"
              aria-label="New project name"
            />
            <button type="submit" disabled={!newProjectName.trim()}>
              Create
            </button>
            <button type="button" onClick={() => void refresh()} style={{ marginLeft: 8 }}>
              Refresh
            </button>
          </form>
        )}
        {projects === null ? (
          <p>Loading projects…</p>
        ) : projects.total === 0 ? (
          <p>No projects yet — create the first one.</p>
        ) : (
          <ul>
            {projects.items.map((project) => (
              <li key={project.id}>
                <label>
                  <input
                    type="radio"
                    name="project"
                    checked={selectedProject?.id === project.id}
                    onChange={() => setSelectedProject(project)}
                  />{" "}
                  <strong>{project.name}</strong>
                  {project.description ? ` — ${project.description}` : ""}
                </label>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section>
        <h2>Start a research workflow</h2>
        {!canWrite ? (
          <p>Read-only role: workflow creation is disabled.</p>
        ) : !selectedProject ? (
          <p>Select a project above first.</p>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void startResearch();
            }}
          >
            <p>
              Project: <strong>{selectedProject.name}</strong>
            </p>
            <textarea
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              placeholder="Research goal (min. 10 characters)…"
              aria-label="Research goal"
              rows={3}
              style={{ width: "100%" }}
            />
            <button type="submit" disabled={submitting || goal.trim().length < 10}>
              {submitting ? "Starting…" : "Run research"}
            </button>
          </form>
        )}
      </section>
    </main>
  );
}
