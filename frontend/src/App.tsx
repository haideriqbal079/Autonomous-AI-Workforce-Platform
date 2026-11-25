import { useCallback, useEffect, useState } from "react";
import {
  api,
  AUTH_UNAUTHORIZED_EVENT,
  clearAccessToken,
  getAccessToken,
  type CurrentUser,
  type WorkflowCreatedResponse,
} from "./api/client";
import ApprovalsView from "./features/approvals/ApprovalsView";
import LoginView from "./features/auth/LoginView";
import ProjectsView from "./features/projects/ProjectsView";
import AccountView from "./features/users/AccountView";
import UsersView from "./features/users/UsersView";
import WorkflowDetailView from "./features/workflows/WorkflowDetailView";

type Route =
  | { view: "projects" }
  | { view: "workflow"; id: string }
  | { view: "approvals" }
  | { view: "users" }
  | { view: "account" };

// Minimal hash router (#/workflows/:id, #/approvals, #/users, #/account) — no
// routing dependency yet; swap for a real router when views multiply.
function routeFromHash(): Route {
  if (/^#\/approvals$/.test(window.location.hash)) return { view: "approvals" };
  if (/^#\/users$/.test(window.location.hash)) return { view: "users" };
  if (/^#\/account$/.test(window.location.hash)) return { view: "account" };
  const match = /^#\/workflows\/([\w-]+)$/.exec(window.location.hash);
  return match ? { view: "workflow", id: match[1] } : { view: "projects" };
}

function roleAllows(role: string, allowed: string[]): boolean {
  return allowed.includes(role);
}

export default function App() {
  const [route, setRoute] = useState(routeFromHash);
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    const onHashChange = () => setRoute(routeFromHash());
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // Restore an existing session (token in storage) and react to expired or
  // revoked credentials signalled by the API client.
  useEffect(() => {
    let cancelled = false;
    async function restore(): Promise<void> {
      if (!getAccessToken()) {
        setChecking(false);
        return;
      }
      try {
        const me = await api.me();
        if (!cancelled) setUser(me);
      } catch {
        /* 401 already cleared the token and notified the app */
      } finally {
        if (!cancelled) setChecking(false);
      }
    }
    void restore();
    const onUnauthorized = () => setUser(null);
    window.addEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
    return () => {
      cancelled = true;
      window.removeEventListener(AUTH_UNAUTHORIZED_EVENT, onUnauthorized);
    };
  }, []);

  const signOut = useCallback(async (): Promise<void> => {
    try {
      await api.logout();
    } catch {
      /* the token may already be invalid; clearing locally is enough */
    }
    clearAccessToken();
    setUser(null);
    window.location.hash = "";
  }, []);

  if (checking) {
    return <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>Checking session…</main>;
  }
  if (!user) {
    return <LoginView onAuthenticated={setUser} />;
  }

  const canWrite = roleAllows(user.role, ["admin", "manager", "developer"]);
  const canDecide = roleAllows(user.role, ["admin", "manager"]);
  const canManageUsers = roleAllows(user.role, ["admin"]);

  return (
    <div>
      <header
        style={{
          fontFamily: "system-ui, sans-serif",
          display: "flex",
          gap: "1rem",
          alignItems: "center",
          justifyContent: "flex-end",
          padding: "0.5rem 1rem",
          borderBottom: "1px solid #ddd",
          background: "#fafafa",
        }}
      >
        <span>
          {user.email} · <strong>{user.role}</strong>
        </span>
        <a href="#/approvals">Approvals</a>
        {canManageUsers && <a href="#/users">Users</a>}
        <a href="#/account">Account</a>
        <button type="button" onClick={() => void signOut()}>
          Sign out
        </button>
      </header>
      {route.view === "workflow" ? (
        <WorkflowDetailView
          workflowId={route.id}
          canResume={canWrite}
          onBack={() => {
            window.location.hash = "";
          }}
        />
      ) : route.view === "approvals" ? (
        <ApprovalsView
          canDecide={canDecide}
          onBack={() => {
            window.location.hash = "";
          }}
        />
      ) : route.view === "account" ? (
        <AccountView
          user={user}
          onBack={() => {
            window.location.hash = "";
          }}
        />
      ) : route.view === "users" && canManageUsers ? (
        <UsersView
          currentUserId={user.id}
          onBack={() => {
            window.location.hash = "";
          }}
        />
      ) : (
        <ProjectsView
          canWrite={canWrite}
          onWorkflowCreated={(workflow: WorkflowCreatedResponse) => {
            window.location.hash = `#/workflows/${workflow.workflow_id}`;
          }}
        />
      )}
    </div>
  );
}
