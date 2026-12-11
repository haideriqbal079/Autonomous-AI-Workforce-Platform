import { useState } from "react";
import { Link } from "react-router-dom";
import { api, setAccessToken, type CurrentUser } from "../../api/client";

interface LoginViewProps {
  onAuthenticated: (user: CurrentUser) => void;
}

export default function LoginView({ onAuthenticated }: LoginViewProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent): Promise<void> {
    event.preventDefault();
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
    <div className="flex min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-indigo-950">
      <div className="flex-1 flex items-center justify-center px-4">
        <div className="w-full max-w-md">
          {/* Hero branding */}
          <div className="text-center mb-10">
            <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center mx-auto mb-4 shadow-lg shadow-indigo-500/30">
              <span className="text-white font-bold text-xl">AI</span>
            </div>
            <h2 className="text-3xl font-bold text-white tracking-tight">Workforce Platform</h2>
            <p className="text-slate-400 text-sm mt-2">
              Autonomous AI agents at your command
            </p>
          </div>

          {/* Login card */}
          <div className="bg-slate-900 border border-slate-700 rounded-3xl p-8 shadow-2xl shadow-slate-900/50 backdrop-blur-md">
            <h3 className="text-lg font-semibold text-white mb-6">Welcome back</h3>

            {error && (
              <div className="mb-6 p-3.5 rounded-xl bg-red-900/20 border border-red-500/30 text-red-400 text-sm">
                {error}
              </div>
            )}

            <form onSubmit={submit} className="space-y-5">
              <div>
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                  Email
                </label>
                <input
                  type="email"
                  autoComplete="username"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-xl text-slate-100 text-sm placeholder-slate-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
                  placeholder="you@company.com"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-400 uppercase tracking-tighter mb-1.5">
                  Password
                </label>
                <input
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full px-3 py-2.5 bg-slate-800 border border-slate-700 rounded-lg text-slate-100 text-sm placeholder-slate-500 focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
                  placeholder="••••••••"
                  required
                />
              </div>

              <button
                type="submit"
                disabled={busy || !email.trim() || !password}
                className="w-full bg-gradient-to-br from-indigo-600 to-purple-600 text-white px-4 py-3 rounded-xl font-semibold text-sm hover:from-indigo-500 hover:to-purple-500 hover:shadow-lg shadow-indigo-500/30 transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {busy ? "Signing in…" : "Sign in"}
              </button>
            </form>

            <div className="mt-8 pt-6 border-t border-slate-800">
              <p className="text-xs text-slate-500 text-center mb-4">
                New to the platform?
              </p>
              <code className="block text-xs text-indigo-300 bg-slate-800 px-3 py-2 rounded-lg mb-3 overflow-x-auto whitespace-pre-wrap border border-slate-700/50">
                python -m app.cli create-user --email you@company.com --role admin --password-stdin
              </code>
              <Link to="/" className="block text-center text-sm text-indigo-400 hover:text-indigo-300">
                ← Back to platform
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}