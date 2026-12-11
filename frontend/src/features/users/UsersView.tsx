import { useCallback, useEffect, useState } from "react";
import { api, type UserRead } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Select } from "../../components/ui/Select";

const ROLES = ["admin", "manager", "developer", "viewer"] as const;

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
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set());

  // Create user form
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("developer");
  const [password, setPassword] = useState("");
  const [creating, setCreating] = useState(false);

  // Reset password form
  const [resetFor, setResetFor] = useState<string | null>(null);
  const [resetPassword, setResetPassword] = useState("");

  const refresh = useCallback(async () => {
    try {
      setError(null);
      const list = await api.listUsers();
      setUsers(list.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function createUser(event: React.FormEvent): Promise<void> {
    event.preventDefault();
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

  async function updateUser(user: UserRead, patch: { role?: string; is_active?: boolean }): Promise<void> {
    setBusyIds((prev) => new Set([...prev, user.id]));
    setError(null);
    setNotice(null);
    try {
      await api.updateUser(user.id, patch);
      setNotice("User updated.");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(user.id);
        return next;
      });
    }
  }

  async function resetUserPassword(user: UserRead): Promise<void> {
    if (!resetPassword) return;
    setBusyIds((prev) => new Set([...prev, user.id]));
    setError(null);
    setNotice(null);
    try {
      await api.resetUserPassword(user.id, resetPassword);
      setResetFor(null);
      setResetPassword("");
      setNotice(`Password reset for ${user.email}.`);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to reset password");
    } finally {
      setBusyIds((prev) => {
        const next = new Set(prev);
        next.delete(user.id);
        return next;
      });
    }
  }

  return (
    <div className="max-w-4xl mx-auto">
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">User Management</h1>
          <p className="text-slate-400">Manage platform users and access</p>
        </div>
        <Button onClick={onBack} variant="outline" size="sm">
          ← Back
        </Button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-4 rounded-xl bg-emerald-900/20 border border-emerald-500/30 text-emerald-400 text-sm">
          {notice}
        </div>
      )}

      {/* Create User */}
      <Card>
        <div className="p-6 border-b border-slate-800">
          <h3 className="font-semibold text-slate-100">Create User</h3>
        </div>
        <div className="p-6">
          <form onSubmit={createUser} className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Email
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@example.com"
                className="px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                required
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Role
              </label>
              <Select
                value={role}
                onChange={(e) => setRole(e.target.value)}
              >
                {ROLES.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </Select>
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                Password
              </label>
              <input
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••"
                className="px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                required
              />
            </div>
            <Button type="submit" loading={creating} disabled={creating || !email.trim() || !password} variant="gradient-primary" size="sm">
              Create User
            </Button>
          </form>
        </div>
      </Card>

      {/* Users List */}
      <Card>
        <div className="p-6 border-b border-slate-800">
          <h3 className="font-semibold text-slate-100">Accounts</h3>
        </div>
        <div className="p-6">
          {users === null ? (
            <div className="h-40 flex items-center justify-center text-slate-500">
              Loading users…
            </div>
          ) : users.length === 0 ? (
            <div className="text-center py-10 text-slate-500">
              No users found.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left">
                    <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Email</th>
                    <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Role</th>
                    <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Status</th>
                    <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Last Login</th>
                    <th className="pb-3 text-right text-xs font-bold text-slate-500 uppercase tracking-tighter">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800">
                  {users.map((user) => {
                    const isSelf = user.id === currentUserId;
                    const busy = busyIds.has(user.id);
                    return (
                      <tr key={user.id} className="hover:bg-slate-800/30 transition-colors">
                        <td className="py-3">
                          <div className="text-sm text-slate-200">{user.email}</div>
                          {isSelf && <span className="text-[10px] text-indigo-400 font-bold ml-1">(you)</span>}
                        </td>
                        <td className="py-3">
                          <Select
                            value={user.role}
                            onChange={(e) => void updateUser(user, { role: e.target.value })}
                            disabled={busy || isSelf}
                          >
                            {ROLES.map((r) => (
                              <option key={r} value={r}>
                                {r}
                              </option>
                            ))}
                          </Select>
                        </td>
                        <td className="py-3">
                          <span className={`text-xs font-medium ${user.is_active ? "text-emerald-400" : "text-red-400"}`}>
                            {user.is_active ? "Active" : "Inactive"}
                          </span>
                        </td>
                        <td className="py-3 text-xs text-slate-500">
                          {user.last_login_at ? new Date(user.last_login_at).toLocaleString() : "Never"}
                        </td>
                        <td className="py-3 text-right">
                          <div className="flex items-center gap-1">
                            <button
                              disabled={busy || isSelf}
                              onClick={() => void updateUser(user, { is_active: !user.is_active })}
                              className="px-2 py-1.5 rounded text-[10px] font-medium transition-colors"
                              style={{
                                backgroundColor: user.is_active ? "rgba(239, 68, 68, 0.2)" : "rgba(16, 185, 129, 0.2)",
                                color: user.is_active ? "var(--color-red-400)" : "var(--color-emerald-400)",
                              }}
                            >
                              {user.is_active ? "Deactivate" : "Activate"}
                            </button>
                            <button
                              disabled={busy}
                              onClick={() => {
                                setResetFor(resetFor === user.id ? null : user.id);
                                setResetPassword("");
                              }}
                              className="px-2 py-1.5 rounded text-[10px] font-medium text-slate-400 hover:text-white hover:bg-slate-700 transition-colors"
                            >
                              {resetFor === user.id ? "Cancel Reset" : "Reset Password"}
                            </button>
                            {resetFor === user.id && (
                              <div className="flex items-center gap-2 mt-2">
                                <input
                                  type="password"
                                  placeholder="New password"
                                  autoComplete="new-password"
                                  value={resetPassword}
                                  onChange={(e) => setResetPassword(e.target.value)}
                                  className="px-2 py-1.5 bg-slate-800 border border-slate-700 rounded text-sm text-slate-100 w-24"
                                />
                                <button
                                  disabled={busy || !resetPassword}
                                  onClick={() => void resetUserPassword(user)}
                                  className="px-3 py-1.5 rounded bg-indigo-600 text-white text-[10px] font-medium hover:bg-indigo-500 transition-colors disabled:opacity-50"
                                >
                                  Save
                                </button>
                              </div>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
}

