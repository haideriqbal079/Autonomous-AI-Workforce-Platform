import { cn } from "../../lib/utils";

interface PriorityBadgeProps {
  priority: string;
  className?: string;
}

const config: Record<string, { label: string; textColor: string; bgVar: string }> = {
  high: { label: "High", textColor: "#fda4af", bgVar: "var(--red-soft)" },
  medium: { label: "Medium", textColor: "#fcd34d", bgVar: "var(--orange-soft)" },
  low: { label: "Low", textColor: "#6ee7b7", bgVar: "var(--green-soft)" },
  pending: { label: "Pending", textColor: "var(--text-secondary)", bgVar: "transparent" },
  approved: { label: "Approved", textColor: "#6ee7b7", bgVar: "var(--green-soft)" },
  rejected: { label: "Rejected", textColor: "#fda4af", bgVar: "var(--red-soft)" },
  running: { label: "Running", textColor: "#3b82f6", bgVar: "transparent" },
  done: { label: "Done", textColor: "#6ee7b7", bgVar: "var(--green-soft)" },
  failed: { label: "Failed", textColor: "#fda4af", bgVar: "var(--red-soft)" },
  planning: { label: "Planning", textColor: "var(--text-secondary)", bgVar: "transparent" },
};

export function PriorityBadge({ priority, className }: PriorityBadgeProps) {
  const c = config[priority] ?? config["pending"];

  return (
    <span
      className={cn(
        "priority-badge",
        `priority-${priority.toLowerCase()}`,
        className,
      )}
      style={{ color: c.textColor, background: c.bgVar }}
    >
      {c.label}
    </span>
  );
}
