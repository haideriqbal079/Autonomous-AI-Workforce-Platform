import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, X } from "lucide-react";
import { api, type UserList, type UserRead } from "../../api";

const ROLES = ["admin", "manager", "developer", "viewer"] as const;

export default function UsersPage() {
  const [users, setUsers] = useState<UserRead[]>([]);
  const [error, setError] = useState("");
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set());
  const [newEmail, setNewEmail] = useState("");
  const [newRole, setNewRole] = useState("developer");
  const [newPassword, setNewPassword] = useState("");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    try {
      const data = await api<UserList>("/api/auth/users");
      setUsers(data.items || []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const createUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEmail.trim() || !newPassword) return;
    setCreating(true);
    setError("");
    try {
      await api<UserRead>("/api/auth/users", {
        method: "POST",
        body: JSON.stringify({ email: newEmail.trim(), password: newPassword, role: newRole }),
      });
      setNewEmail("");
      setNewPassword("");
      setNewRole("developer");
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    } finally {
      setCreating(false);
    }
  };

  const updateUser = async (userId: string, patch: { role?: string; is_active?: boolean }) => {
    setBusyIds((prev) => new Set([...prev, userId]));
    setError("");
    try {
      await api<UserRead>(`/api/auth/users/${userId}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      });
      void load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user");
    } finally {
      setBusyIds((prev) => { const next = new Set(prev); next.delete(userId); return next; });
    }
  };

  return (
    <div className="space-y-6">
      <div className="page-heading">
        <div>
          <div className="eyebrow">
            ✦ ACCESS CONTROL
          </div>
          <h1>User Management</h1>
          <p>Manage platform users and access.</p>
        </div>
        <div className="heading-buttons">
          <button
            className="secondary-btn"
            onClick={() => void load()}
          >
            <ArrowUpRight size={15} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="error-message">
          {error}
          <button onClick={() => setError("")}>
            <X size={16} />
          </button>
        </div>
      )}

      {/* Create User */}
      <div className="panel">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Create User</h3>
          </div>
        </div>
        <div className="p-4">
          <form onSubmit={createUser} className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">Email</label>
              <input
                type="email"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                placeholder="name@example.com"
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                required
              />
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">Role</label>
              <select
                value={newRole}
                onChange={(e) => setNewRole(e.target.value)}
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
              >
                {ROLES.map((r) => (<option key={r} value={r}>{r}</option>))}
              </select>
            </div>
            <div className="flex flex-col">
              <label className="text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">Password</label>
              <input
                type="password"
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                placeholder="••••••••••"
                className="w-full px-3 py-2.5 bg-[#10192b] border border-[#283650] rounded-xl text-slate-100 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500"
                required
              />
            </div>
            <button type="submit" disabled={creating || !newEmail.trim() || !newPassword} className="primary-btn" style={{ alignSelf: "end" }}>
              {creating ? "Creating…" : "Create User"}
            </button>
          </form>
        </div>
      </div>

      {/* Users List */}
      <div className="panel mt-4 p-4">
        <div className="panel-heading">
          <div>
            <h3 className="font-semibold text-slate-100">Accounts</h3>
          </div>
        </div>
        <div className="p-4">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left">
                  <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Email</th>
                  <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Role</th>
                  <th className="pb-3 text-xs font-bold text-slate-500 uppercase tracking-tighter">Status</th>
                  <th className="pb-3 text-right text-xs font-bold text-slate-500 uppercase tracking-tighter">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#283650]">
                {users.map((user) => {
                  const busy = busyIds.has(user.id);
                  return (
                    <tr key={user.id} className="hover:bg-[#1e293b]/50 transition-colors">
                      <td className="py-3">
                        <div className="text-sm text-slate-200">{user.email}</div>
                      </td>
                      <td className="py-3">
                        <select
                          value={user.role}
                          onChange={(e) => void updateUser(user.id, { role: e.target.value })}
                          disabled={busy}
                          className="w-full px-2 py-1 bg-[#10192b] border border-[#283650] rounded text-xs text-slate-100 focus:outline-none focus:border-indigo-500"
                        >
                          {ROLES.map((r) => (<option key={r} value={r}>{r}</option>))}
                        </select>
                      </td>
                      <td className="py-3">
                        <span className={`text-xs font-medium ${user.is_active ? "text-emerald-400" : "text-red-400"}`}>
                          {user.is_active ? "Active" : "Inactive"}
                        </span>
                      </td>
                      <td className="py-3 text-right">
                        <div className="flex items-center gap-1">
                          <button
                            disabled={busy}
                            onClick={() => void updateUser(user.id, { is_active: !user.is_active })}
                            className="px-2 py-1.5 rounded text-[10px] font-medium transition-colors"
                            style={{ backgroundColor: user.is_active ? "rgba(239, 68, 68, 0.2)" : "rgba(16, 185, 129, 0.2)", color: user.is_active ? "var(--color-red-400)" : "var(--color-emerald-400)" }}
                          >
                            {user.is_active ? "Deactivate" : "Activate"}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
