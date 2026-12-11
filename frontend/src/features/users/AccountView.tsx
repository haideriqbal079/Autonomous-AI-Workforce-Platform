import { useState } from "react";
import { api, type CurrentUser } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";

export default function AccountView({
  user,
  onBack,
}: {
  user: CurrentUser;
  onBack: () => void;
}) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent): Promise<void> {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (newPassword !== confirmPassword) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      await api.changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setNotice("Password updated. Use it the next time you sign in.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to change password");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="max-w-2xl mx-auto">
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold text-slate-50">Account Settings</h1>
          <p className="text-slate-400">Manage your personal account</p>
        </div>
        <Button onClick={onBack} variant="outline" size="sm">
          ← Back
        </Button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Profile Card */}
        <div className="lg:col-span-1">
          <Card>
            <div className="p-6">
              <div className="flex items-center gap-3 mb-6">
                <div className="w-12 h-12 rounded-full bg-gradient-to-br from-indigo-500 to-teal-500 flex items-center justify-center text-white font-bold text-lg">
                  {user.email.charAt(0).toUpperCase()}
                </div>
                <div>
                  <div className="font-semibold text-slate-200">{user.email}</div>
                  <div className="text-xs font-bold text-indigo-400 uppercase tracking-tighter">{user.role}</div>
                </div>
              </div>
              <div className="space-y-4 text-sm text-slate-400">
                <div className="flex items-center gap-3">
                  <span className="w-5 text-slate-500">📧</span>
                  <span>Email</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="w-5 text-slate-500">🎭</span>
                  <span>Role: {user.role}</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="w-5 text-slate-500">✅</span>
                  <span>Account Active</span>
                </div>
              </div>
            </div>
          </Card>
        </div>

        {/* Password Change */}
        <div className="lg:col-span-2">
          <Card>
            <div className="p-6">
              <h3 className="font-semibold text-slate-100 mb-6">Change Password</h3>

              {error && (
                <div className="mb-4 p-3 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
                  {error}
                </div>
              )}
              {notice && (
                <div className="mb-4 p-3 rounded-xl bg-emerald-900/20 border border-emerald-500/30 text-emerald-400 text-sm">
                  {notice}
                </div>
              )}

              <form onSubmit={submit} className="space-y-5">
                <Input
                  label="Current Password"
                  type="password"
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  required
                />
                <Input
                  label="New Password"
                  type="password"
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  helper="Minimum 10 characters"
                  required
                />
                <Input
                  label="Confirm New Password"
                  type="password"
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  required
                />
                <Button
                  type="submit"
                  loading={busy}
                  disabled={busy || !currentPassword || !newPassword || !confirmPassword || newPassword !== confirmPassword}
                  variant="gradient-primary"
                  size="lg"
                  fullWidth
                >
                  {busy ? "Saving…" : "Change Password"}
                </Button>
              </form>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}