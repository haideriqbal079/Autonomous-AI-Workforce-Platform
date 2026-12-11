import { useState } from "react";
import { Target } from "lucide-react";
import { api, setToken, type TokenResponse, type CurrentUser } from "../../api";

export default function LoginPage({ onAuthenticated }: { onAuthenticated: (user: CurrentUser) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) return;
    setBusy(true);
    setError("");
    try {
      const result = await api<TokenResponse>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), password })
      });
      setToken(result.access_token);
      onAuthenticated(result.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex flex-col items-center justify-center min-h-screen bg-[#0b1020] p-4">
      <div className="w-full max-w-md">
        <div className="login-brand flex items-center gap-3 mb-8">
          <div className="login-brand-logo w-12 h-12 rounded-xl bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center text-white shadow-lg shadow-indigo-500/30">
            <Target size={20} />
          </div>
          <div>
            <h2 className="font-bold text-xl text-white bg-gradient-to-r from-white to-cbd5e1 bg-clip-text text-transparent">
              AI<span className="text-indigo-400">Workforce</span>
            </h2>
            <small className="text-xs text-[#8190ad] font-bold uppercase tracking-wider">AUTONOMOUS PLATFORM</small>
          </div>
        </div>

        <h3 className="font-bold text-lg text-[#f8faff] mb-2">Welcome back</h3>
        <p className="text-[#9ba9c1] text-sm mb-6">Sign in to your autonomous workforce workspace.</p>

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-400 text-sm">
            {error}
          </div>
        )}

        <form onSubmit={submit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5">
              Email
            </label>
            <input
              type="email"
              autoComplete="username"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              required
              className="w-full h-11 px-4 rounded-xl text-white bg-[#10192b] border border-[#283650] focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#9ba9c1] uppercase tracking-tighter mb-1.5">
              Password
            </label>
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              required
              className="w-full h-11 px-4 rounded-xl text-white bg-[#10192b] border border-[#283650] focus:outline-none focus:border-indigo-500 focus:ring-1 focus:ring-indigo-500 disabled:opacity-50"
            />
          </div>
          <button
            type="submit"
            disabled={busy || !email.trim() || !password}
            className="w-full h-11 px-4 py-2 rounded-lg font-semibold bg-gradient-to-r from-indigo-500 to-purple-600 text-white hover:from-indigo-400 hover:to-purple-500 disabled:opacity-55 disabled:cursor-not-allowed transition-all"
          >
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <div className="mt-6 pt-6 border-t border-[#283650] text-[#9ba9c1] text-xs text-center">
          <p className="mb-3">New to the platform? Create your first admin user:</p>
          <code className="block mb-2 px-3 py-2 rounded-lg bg-[#10192b] border border-[#283650]/50 text-indigo-400 text-[10px] overflow-x-auto whitespace-pre-wrap">
            python -m app.cli create-user --email you@company.com --role admin --password-stdin
          </code>
        </div>
      </div>
    </div>
  );
}
