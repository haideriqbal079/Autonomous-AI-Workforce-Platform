/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        slate: {
          950: "#020617",
          900: "#0f172a",
          800: "#1e293b",
          700: "#334155",
          600: "#475569",
          500: "#64748b",
          400: "#94a3b8",
          300: "#cbd5e1",
          200: "#e2e8f0",
          100: "#f1f5f9",
          50: "#f8fafc",
        },
        indigo: {
          500: "#6366f1",
          600: "#4f46e5",
        },
        blue: {
          500: "#3b82f6",
          600: "#2563eb",
        },
        purple: {
          500: "#a855f7",
          600: "#9333ea",
        },
        teal: {
          500: "#14b8a6",
          600: "#0d9488",
        },
        amber: {
          500: "#f59e0b",
          600: "#d97706",
        },
        emerald: {
          500: "#10b981",
          600: "#059669",
        },
        red: {
          500: "#ef4444",
          600: "#dc2626",
        },
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "Arial", "sans-serif"],
      },
      animation: {
        "ci-spin": "spin 1s linear infinite",
      },
    },
  },
  plugins: [],
}
