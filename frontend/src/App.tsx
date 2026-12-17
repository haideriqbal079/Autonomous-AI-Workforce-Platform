import { useEffect, useState } from "react";
import { api, setToken, getToken, type CurrentUser } from "./api";
import { Sidebar } from "./components/layout/Sidebar";
import { TopNav } from "./components/layout/TopNav";
import LoginPage from "./components/pages/LoginPage";
import DashboardPage from "./components/pages/DashboardPage";
import GenerateTaskPage from "./components/pages/GenerateTaskPage";
import ProjectsPage from "./components/pages/ProjectsPage";
import ApprovalsPage from "./components/pages/ApprovalsPage";
import WorkforcePage from "./components/pages/WorkforcePage";
import CostsPage from "./components/pages/CostsPage";
import AuditPage from "./components/pages/AuditPage";
import UsersPage from "./components/pages/UsersPage";
import SettingsPage from "./components/pages/SettingsPage";
import WorkflowDetailPage from "./components/pages/WorkflowDetailPage";
import MCPToolsPage from "./components/pages/MCPToolsPage";
import MyTasksPage from "./components/pages/MyTasksPage";

export default function App() {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [checking, setChecking] = useState(true);
  const [page, setPage] = useState("Dashboard");
  const [menuOpen, setMenuOpen] = useState(false);
  const [online, setOnline] = useState<boolean | null>(null);
  const [error, setError] = useState("");

  // ==========================================
  // AUTH
  // ==========================================

  useEffect(() => {
    let cancelled = false;
    async function restore() {
      if (!getToken()) {
        setChecking(false);
        return;
      }
      try {
        const me = await api<CurrentUser>("/api/auth/me");
        if (!cancelled) setUser(me);
      } catch {
        setToken(null);
      } finally {
        if (!cancelled) setChecking(false);
      }
    }
    void restore();
    const onUnauth = () => {
      setUser(null);
      setPage("Login");
    };
    window.addEventListener("awf:unauthorized", onUnauth as EventListener);
    return () => {
      cancelled = true;
      window.removeEventListener("awf:unauthorized", onUnauth as EventListener);
    };
  }, []);

  // Backend connectivity is independent of whether a login token exists.
  // Health is public, so the header can show the actual API state on the login
  // screen and after a fresh login instead of deriving it from session restore.
  useEffect(() => {
    let cancelled = false;
    const checkBackend = async () => {
      try {
        const health = await api<{ status: string }>("/api/health");
        if (!cancelled) setOnline(health.status === "ok");
      } catch {
        if (!cancelled) setOnline(false);
      }
    };
    void checkBackend();
    const interval = window.setInterval(() => { void checkBackend(); }, 15_000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, []);

  const handleAuthenticated = (authenticatedUser: CurrentUser) => {
    setUser(authenticatedUser);
    setOnline(true);
  };

  const signOut = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      /* ignore logout errors */
    }
    setToken(null);
    setUser(null);
    setPage("Login");
    setError("");
  };

  const canManageUsers = user?.role === "admin";

  if (checking) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen bg-[#0b1020]">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500/30 border-t-indigo-500 rounded-full mb-4"></div>
        <p className="text-slate-500">Loading session…</p>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="flex flex-col items-center justify-center min-h-screen bg-[#0b1020]">
        <LoginPage onAuthenticated={handleAuthenticated} />
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        user={user}
        onLogout={signOut}
        collapsed={menuOpen}
        setCollapsed={setMenuOpen}
        page={page}
        setPage={setPage}
        canManageUsers={canManageUsers}
      />

      {menuOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/55"
          onClick={() => setMenuOpen(false)}
        />
      )}

      <main className="main-area">
        <TopNav
          online={online}
          onLogout={signOut}
          page={page}
        />

        <div className="content">
          {error && (
            <div className="mb-6 p-4 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm">
              {error}
              <button
                onClick={() => setError("")}
                className="ml-4 text-red-400 hover:text-red-300"
              >
                ✕
              </button>
            </div>
          )}

          {page === "Dashboard" && <DashboardPage setPage={setPage} />}
          {page === "Generate Task" && <GenerateTaskPage setPage={setPage} />}
          {(page === "My Tasks" || page.startsWith("My Tasks:")) && (
            <MyTasksPage
              setPage={setPage}
              projectId={page.startsWith("My Tasks:") ? page.slice("My Tasks:".length) : undefined}
            />
          )}
          {page.startsWith("Generate Task:") && (
            <GenerateTaskPage
              setPage={setPage}
              defaultAgent={page.slice("Generate Task:".length)}
            />
          )}
          {page === "All Projects" && <ProjectsPage setPage={setPage} />}
          {page === "Approvals" && <ApprovalsPage />}
          {page === "AI Workforce" && <WorkforcePage setPage={setPage} />}
          {page === "Costs" && <CostsPage />}
          {page === "Audit Log" && <AuditPage />}
          {page === "MCP Tools" && <MCPToolsPage />}
          {page === "Users" && canManageUsers && <UsersPage />}
          {page === "Settings" && <SettingsPage onBack={() => setPage("Dashboard")} />}
          {page.startsWith("Workflow:") && (
            <WorkflowDetailPage
              workflowId={page.slice("Workflow:".length)}
              onBack={() => setPage("My Tasks")}
            />
          )}
          {!(
            page === "Dashboard" ||
            page === "Generate Task" ||
            page === "My Tasks" ||
            page.startsWith("My Tasks:") ||
            page.startsWith("Generate Task:") ||
            page === "All Projects" ||
            page === "Approvals" ||
            page === "AI Workforce" ||
            page === "Costs" ||
            page === "Audit Log" ||
            page === "MCP Tools" ||
            page === "Settings" ||
            (canManageUsers && page === "Users") ||
            page.startsWith("Workflow:")
          ) && (
            <section className="panel coming-soon">
              <div>
                <div className="w-8 h-8 rounded-full bg-indigo-500/10 text-indigo-400 flex items-center justify-center text-xs font-bold mb-4">
                  ✦
                </div>
                <h2 className="text-2xl font-bold text-slate-50">{page}</h2>
                <p className="text-slate-500 text-sm">
                  This workspace module is part of the next development phase.
                </p>
                <button
                  className="primary-btn"
                  onClick={() => setPage("Dashboard")}
                >
                  Back to dashboard
                </button>
              </div>
            </section>
          )}

          <footer className="footer">
            <span>© 2026 AI Workforce Platform</span>
            <span>Powered by autonomous agents ✦</span>
          </footer>
        </div>
      </main>
    </div>
  );
}
