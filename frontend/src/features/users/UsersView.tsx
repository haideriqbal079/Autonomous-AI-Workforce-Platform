import { useCallback, useEffect, useState } from "react";
import { api, type UserRead } from "../../api/client";

const ROLES = ["admin", "manager", "developer", "viewer"] as const;

/**
 * Administrator user management (``users:manage``). The server enforces every
 * rule (last active admin, no self-lockout, password policy); this view only
 * hides controls that would certainly fail and surfaces the server's message.
 */
export default function UsersView({
  onBack,
  currentUserId,
}: {
  onBack: () => void;
  currentUserId: string;
}) {
  const [users, setUsers] = useState<UserRead[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [role, setRole] = useState<string>("developer");
  const [password, setPassword] = useState("");
  const [creating, setCreating] = useState(false);

  const [resetFor, setResetFor] = useState<string | null>(null);
  const [resetPassword, setResetPassword] = useState("");

  const refresh = useCallback(async () => {
    try {
      const list = await api.listUsers();
      setUsers(list.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function createUser(): Promise<void> {
    if (!email.trim() || !password) return;
    setCreating(true);
    setError(null);
    setNotice(null);
    try {
      await api.createUser({ email: email.trim(), password, role });
      setEmail("");
      setPassword("");
      setRole("developer");
      setNotice("User created.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    } finally {
      setCreating(false);
    }
  }

  async function updateUser(
    user: UserRead,
    patch: { role?: string; is_active?: boolean },
  ): Promise<void> {
    setBusyId(user.id);
    setError(null);
    setNotice(null);
    try {
      await api.updateUser(user.id, patch);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    } finally {
      setBusyId(null);
    }
  }

  async function resetUserPassword(user: UserRead): Promise<void> {
    if (!resetPassword) return;
    setBusyId(user.id);
    setError(null);
    setNotice(null);
    try {
      await api.resetUserPassword(user.id, resetPassword);
      setResetFor(null);
      setResetPassword("");
      setNotice(`Password reset for ${user.email}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset password");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <main
      style={{
        fontFamily: "system-ui, sans-serif",
        maxWidth: 900,
        margin: "2rem auto",
        padding: "0 1rem",
      }}
    >
      <button type="button" onClick={onBack}>
        ← Projects
      </button>

      {error && <p style={{ color: "crimson" }}>⚠ {error}</p>}
      {notice && <p style={{ color: "green" }}>{notice}</p>}

      <h1>Users</h1>
      <p style={{ color: "#555" }}>
        Roles: <strong>admin</strong> manages users and sees everything;{" "}
        <strong>manager</strong> decides approvals; <strong>developer</strong> builds inside
        projects they own; <strong>viewer</strong> is read-only.
      </p>

      <section>
        <h2>Create a user</h2>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void createUser();
          }}
        >
          <input
            type="email"
            placeholder="email"
            aria-label="Email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />{" "}
          <select
            aria-label="Role"
            value={role}
            onChange={(event) => setRole(event.target.value)}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>{" "}
          <input
            type="password"
            placeholder="initial password"
            aria-label="Initial password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />{" "}
          <button type="submit" disabled={creating || !email.trim() || !password}>
            {creating ? "Creating…" : "Create"}
          </button>
        </form>
      </section>

      <section>
        <h2>Accounts</h2>
        {users === null ? (
          <p>Loading users…</p>
        ) : (
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.95em" }}>
            <thead>
              <tr style={{ textAlign: "left", borderBottom: "1px solid #ccc" }}>
                <th>Email</th>
                <th>Role</th>
                <th>Status</th>
                <th>Last login</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => {
                const isSelf = user.id === currentUserId;
                const busy = busyId === user.id;
                return (
                  <tr key={user.id} style={{ borderBottom: "1px solid #eee" }}>
                    <td>
                      {user.email} {isSelf && <span style={{ color: "#666" }}>(you)</span>}
                    </td>
                    <td>
                      <select
                        aria-label={`Role for ${user.email}`}
                        value={user.role}
                        disabled={busy || isSelf}
                        onChange={(event) => void updateUser(user, { role: event.target.value })}
                      >
                        {ROLES.map((r) => (
                          <option key={r} value={r}>
                            {r}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td style={{ color: user.is_active ? "green" : "crimson" }}>
                      {user.is_active ? "active" : "inactive"}
                    </td>
                    <td>
                      {user.last_login_at
                        ? new Date(user.last_login_at).toLocaleString()
                        : "never"}
                    </td>
                    <td>
                      <button
                        type="button"
                        disabled={busy || isSelf}
                        onClick={() => void updateUser(user, { is_active: !user.is_active })}
                      >
                        {user.is_active ? "Deactivate" : "Activate"}
                      </button>{" "}
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          setResetFor(resetFor === user.id ? null : user.id);
                          setResetPassword("");
                        }}
                      >
                        {resetFor === user.id ? "Cancel reset" : "Reset password"}
                      </button>
                      {resetFor === user.id && (
                        <div style={{ marginTop: 4 }}>
                          <input
                            type="password"
                            placeholder="new password"
                            aria-label={`New password for ${user.email}`}
                            autoComplete="new-password"
                            value={resetPassword}
                            onChange={(event) => setResetPassword(event.target.value)}
                          />{" "}
                          <button
                            type="button"
                            disabled={busy || !resetPassword}
                            onClick={() => void resetUserPassword(user)}
                          >
                            Save
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
