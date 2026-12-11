import React from "react";
import { cn } from "../../lib/utils";

interface StatCardProps {
  title: string;
  value: string | number;
  note: string;
  icon: React.ReactNode;
  color?: "blue" | "purple" | "orange" | "green" | "red";
  onClick?: () => void;
  className?: string;
}

const colorMap: Record<string, { icon: string; bg: string; border: string }> = {
  blue: { icon: "#93c5fd", bg: "rgba(59, 130, 246, 0.17)", border: "#53618a" },
  purple: { icon: "#c4b5fd", bg: "rgba(139, 92, 246, 0.18)", border: "#53618a" },
  orange: { icon: "#fbbf64", bg: "rgba(251, 191, 100, 0.13)", border: "#53618a" },
  green: { icon: "#34d399", bg: "rgba(52, 211, 153, 0.13)", border: "#53618a" },
  red: { icon: "#fb7185", bg: "rgba(251, 113, 133, 0.13)", border: "#53618a" },
};

export function StatCard({
  title,
  value,
  note,
  icon: Icon,
  color = "blue",
  onClick,
  className,
}: StatCardProps) {
  const c = colorMap[color];

  return (
    <div
      className={cn(
        "stat-card",
        onClick && "cursor-pointer",
        className,
      )}
      onClick={onClick}
      style={{ cursor: onClick ? "pointer" : "default" }}
    >
      <div className="stat-top">
        <span>{title}</span>
        <div className="stat-icon" style={{ color: c.icon, background: c.bg }}>
          {React.createElement(Icon as any, { size: 18 })}
        </div>
      </div>
      <strong className="stat-value">{value}</strong>
      <small className="stat-note">{note}</small>
      {onClick && (
        <span className="card-action">
          View {title.toLowerCase()}
          <svg
            width="12"
            height="12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M5 12h14" />
            <path d="m12 5 7 7-7 7" />
          </svg>
        </span>
      )}
    </div>
  );
}
