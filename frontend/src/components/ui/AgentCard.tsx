import React from "react";
import { cn } from "../../lib/utils";

interface AgentCardProps {
  displayName: string;
  description: string;
  status: "available" | "busy" | "idle";
  icon: React.ReactNode;
  color: string;
  onClick?: () => void;
  className?: string;
}

export function AgentCard({
  displayName,
  description,
  status,
  icon: Icon,
  color,
  onClick,
  className,
}: AgentCardProps) {
  const statusConfig = {
    available: { dotColor: "var(--green)", text: "Available" },
    busy: { dotColor: "#fb7185", text: "Busy" },
    idle: { dotColor: "var(--text-secondary)", text: "Idle" },
  };
  const s = statusConfig[status];

  return (
    <div
      className={cn("agent-card", className)}
      onClick={onClick}
      style={{ cursor: onClick ? "pointer" : "default" }}
    >
      <div className="agent-card-header">
        <div
          className="agent-card-icon"
          style={{ background: `${color}20`, color }}
        >
          {React.createElement(Icon as any, { size: 18 })}
        </div>
        <span className="status-dot" style={{ background: s.dotColor }} />
      </div>
      <h3>{displayName}</h3>
      <p>{description}</p>
      <div className="agent-card-status">
        <span className="status-dot" style={{ background: s.dotColor }} />
        <span className="status-text">{s.text}</span>
      </div>
    </div>
  );
}
