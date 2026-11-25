import { useState } from "react";
import { api, setAccessToken, type CurrentUser } from "../../api/client";

/**
 * Login screen. The token is stored by the API client so every subsequent
 * request and the workflow WebSocket carry it; the backend is the authority on
 * permissions, this form only handles credentials.
 */
export default function LoginView({
  onAuthenticated,
}: {
  onAuthenticated: (user: CurrentUser) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(): Promise<void> {
    if (!email.trim() || !password) return;
    setBusy(true);
    setError(null);
    try {
      const result = await api.login(email.trim(), password);
      setAccessToken(result.access_token);
      setPassword("");
      onAuthenticated(result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main
      style={{
        fontFamily: "system-ui, sans-serif",
        maxWidth: 380,
        margin: "5rem auto",
        padding: "0 1rem",
      }}
    >
      <h1>Autonomous AI Workforce Platform</h1>
      <h2>Sign in</h2>
      {error && <p style={{ color: "crimson" }}>⚠ {error}</p>}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <p>
          <label>
            Email
            <br />
            <input
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              style={{ width: "100%" }}
              required
            />
          </label>
        </p>
        <p>
          <label>
            Password
            <br />
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              style={{ width: "100%" }}
              required
            />
          </label>
        </p>
        <button type="submit" disabled={busy || !email.trim() || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
      <p style={{ color: "#666", fontSize: "0.85em", marginTop: "2rem" }}>
        First run? Create an administrator on the server:
        <br />
        <code>python -m app.cli create-user --email you@example.com --role admin --password-stdin</code>
      </p>
    </main>
  );
}
