import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, type ProjectList, type ProjectRead } from "../../api";

interface ProjectsPageProps {
  setPage: (page: string) => void;
}

export default function ProjectsPage({ setPage }: ProjectsPageProps) {
  const [projects, setProjects] = useState<ProjectRead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadProjects = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api<ProjectList>("/api/projects");
      setProjects(data.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void loadProjects(); }, [loadProjects]);

  return (
    <section className="panel items-panel">
      <div className="panel-heading">
        <div>
          <h3 className="font-semibold text-slate-100">Project Database</h3>
          <p className="text-slate-500 text-sm">Search and manage your workspace projects.</p>
        </div>
        <button
          className="secondary-btn"
          onClick={() => void loadProjects()}
          disabled={loading}
        >
          <RefreshCw size={15} className={loading ? "animate-spin" : ""} />
          {loading ? "Loading…" : "Refresh"}
        </button>
      </div>

      {error && (
        <div className="p-4 mb-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}

      {loading ? (
        <div className="h-64 flex items-center justify-center text-slate-500">
          Loading projects…
        </div>
      ) : projects.length === 0 ? (
        <div className="flex flex-col items-center justify-center p-12 text-center">
          <div className="w-16 h-16 rounded-xl bg-[#141d31] border border-[#283650] flex items-center justify-center text-2xl mb-4">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 11v1a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-1a1 1 0 0 1 1-1h3a1 1 0 0 1 1 1z" />
              <path d="M2 11v7c0 3.5 3 7 7 7h7c-3.5 0-6-3.5-6-7z" />
            </svg>
          </div>
          <strong className="text-white">No projects yet</strong>
          <p className="text-slate-500 text-sm mt-2">Create your first project to get started.</p>
          <button
            className="primary-btn mt-4"
            onClick={() => setPage("Generate Task")}
          >
            <SparklesIcon size={16} />
            Create Task
          </button>
        </div>
      ) : (
        <div className="table-scroll">
          <table className="lead-table">
            <thead>
              <tr>
                <th>Project</th>
                <th>Description</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {projects.map((p) => (
                <tr
                  key={p.id}
                  onClick={() => setPage(`My Tasks:${p.id}`)}
                  title="View tasks for this project"
                  className="cursor-pointer hover:bg-[#1e293b]/50 transition-colors"
                >
                  <td>
                    <div className="company-cell">
                      <div className="company-avatar">
                        {p.name.charAt(0).toUpperCase()}
                      </div>
                      <div>
                        <strong className="text-sm text-slate-200">{p.name}</strong>
                        {p.description && <small className="text-slate-500">{p.description}</small>}
                      </div>
                    </div>
                  </td>
                  <td className="text-sm text-slate-300">{p.description || "—"}</td>
                  <td className="text-sm text-slate-500">{new Date(p.created_at).toLocaleDateString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function SparklesIcon({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 1l3 1m-3 8l3 1m-3 8l3 1m-3 8l3 1m0-21l3 1m-3 8l3 1m-3 8l3 1m-3 8l3 1m0-21l3 1" />
    </svg>
  );
}
