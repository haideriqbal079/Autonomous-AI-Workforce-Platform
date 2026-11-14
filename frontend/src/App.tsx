import { useEffect, useState } from "react";
import { api, type HealthResponse, type ProjectList, type ReadinessResponse } from "./api/client";

interface AppState {
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  projects: ProjectList | null;
  error: string | null;
}

const initialState: AppState = { health: null, readiness: null, projects: null, error: null };

export default function App() {
  const [state, setState] = useState<AppState>(initialState);
  const [newProjectName, setNewProjectName] = useState("");

  useEffect(() => {
    void refresh();
  }, []);

  async function refresh(): Promise<void> {
    try {
      const [health, readiness, projects] = await Promise.all([
        api.health(),
        api.readiness(),
        api.listProjects(),
      ]);
      setState({ health, readiness, projects, error: null });
    } catch (err) {
      setState((prev) => ({
        ...prev,
        error: err instanceof Error ? err.message : "Unknown error contacting the API",
      }));
    }
  }

  async function createProject(): Promise<void> {
    if (!newProjectName.trim()) return;
    try {
      await api.createProject({ name: newProjectName.trim() });
      setNewProjectName("");
      await refresh();
    } catch (err) {
      setState((prev) => ({
        ...prev,
        error: err instanceof Error ? err.message : "Failed to create project",
      }));
    }
  }

  const ready = state.readiness?.status === "ok";

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", maxWidth: 720, margin: "2rem auto", padding: "0 1rem" }}>
      <h1>Autonomous AI Workforce Platform</h1>
      <p>
        API <strong>{state.health?.version ?? "…"}</strong> · environment{" "}
        <strong>{state.health?.environment ?? "…"}</strong> ·{" "}
        <span style={{ color: ready ? "green" : "crimson" }}>
          {state.readiness ? (ready ? "all services ready" : "services degraded") : "checking…"}
        </span>
      </p>

      {state.error && <p style={{ color: "crimson" }}>⚠ {state.error}</p>}

      <section>
        <h2>Projects</h2>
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
        {state.projects ? (
          state.projects.total === 0 ? (
            <p>No projects yet — create the first one.</p>
          ) : (
            <ul>
              {state.projects.items.map((p) => (
                <li key={p.id}>
                  {p.name}
                  {p.description ? ` — ${p.description}` : ""}
                </li>
              ))}
            </ul>
          )
        ) : (
          <p>Loading projects…</p>
        )}
      </section>
    </main>
  );
}
