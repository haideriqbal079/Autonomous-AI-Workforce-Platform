import { useEffect, useState } from "react";
import { api, setAccessToken, getAccessToken, type CurrentUser } from "./api/client";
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
import { ComingSoon } from "./components/ui/ComingSoon";

export default function App() {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [checking, setChecking] = useState(true);
  const [page, setPage] = useState("Dashboard");
  const [menuOpen, setMenuOpen] = useState(false);
  const [online, setOnline] = useState(false);
  const [error, setError] = useState("");

  // ==========================================
  // AUTH
  // ==========================================

  useEffect(() => {
    let cancelled = false;
    async function restore() {
      if (!getAccessToken()) {
        setChecking(false);
        return;
      }
      try {
        const me = await api.me();
        if (!cancelled) setUser(me);
        if (!cancelled) setOnline(true);
      } catch {
        if (!cancelled) setOnline(false);
        setAccessToken(null);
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

  const signOut = async () => {
    try {
      await api.logout();
    } catch {
      /* ignore logout errors */
    }
    setAccessToken(null);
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
        <LoginPage onAuthenticated={setUser} />
      </div>
    );
  }

  const visiblePages = [
    "Dashboard",
    "Generate Task",
    "All Projects",
    "Approvals",
    "AI Workforce",
    "Costs",
    "Audit Log",
    "Settings",
    ...(canManageUsers ? ["Users"] : []),
  ];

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
            <div className="error-message">
              {error}
              <button onClick={() => setError("")}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" />
                  <line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
          )}

          {page === "Dashboard" && <DashboardPage setPage={setPage} />}
          {page === "Generate Task" && <GenerateTaskPage setPage={setPage} />}
          {page === "All Projects" && <ProjectsPage setPage={setPage} />}
          {page === "Approvals" && <ApprovalsPage />}
          {page === "AI Workforce" && <WorkforcePage setPage={setPage} />}
          {page === "Costs" && <CostsPage />}
          {page === "Audit Log" && <AuditPage />}
          {page === "Users" && canManageUsers && <UsersPage />}
          {page === "Settings" && <SettingsPage onBack={() => setPage("Dashboard")} />}
          {page.startsWith("Workflow:") && (
            <WorkflowDetailPage
              workflowId={page.slice("Workflow:".length)}
              onBack={() => setPage("Dashboard")}
            />
          )}
          {!(
            visiblePages.includes(page) ||
            page.startsWith("Workflow:")
          ) && (
            <ComingSoon page={page} onBack={() => setPage("Dashboard")} />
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
