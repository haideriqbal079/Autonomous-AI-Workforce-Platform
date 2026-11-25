import { useState } from "react";
import { api, type CurrentUser } from "../../api/client";

/** Self-service password change (requires the current password). */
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

  async function submit(): Promise<void> {
    setError(null);
    setNotice(null);
    if (newPassword !== confirmPassword) {
      setError("the new passwords do not match");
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
    <main
      style={{
        fontFamily: "system-ui, sans-serif",
        maxWidth: 420,
        margin: "2rem auto",
        padding: "0 1rem",
      }}
    >
      <button type="button" onClick={onBack}>
        ← Projects
      </button>
      <h1>Account</h1>
      <p>
        Signed in as <strong>{user.email}</strong> ({user.role}).
      </p>

      {error && <p style={{ color: "crimson" }}>⚠ {error}</p>}
      {notice && <p style={{ color: "green" }}>{notice}</p>}

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <p>
          <label>
            Current password
            <br />
            <input
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(event) => setCurrentPassword(event.target.value)}
              style={{ width: "100%" }}
              required
            />
          </label>
        </p>
        <p>
          <label>
            New password
            <br />
            <input
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(event) => setNewPassword(event.target.value)}
              style={{ width: "100%" }}
              required
            />
          </label>
        </p>
        <p>
          <label>
            Confirm new password
            <br />
            <input
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(event) => setConfirmPassword(event.target.value)}
              style={{ width: "100%" }}
              required
            />
          </label>
        </p>
        <button
          type="submit"
          disabled={busy || !currentPassword || !newPassword || !confirmPassword}
        >
          {busy ? "Saving…" : "Change password"}
        </button>
      </form>
    </main>
  );
}
