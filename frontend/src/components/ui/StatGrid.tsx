import { cn } from "../../lib/utils";
import { StatCard } from "./StatCard";
import {
  Building2,
  Monitor,
  ShieldAlert,
  PieChart,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

interface StatItem {
  title: string;
  value: string | number;
  note: string;
  icon: LucideIcon;
  color: "blue" | "purple" | "orange" | "green" | "red";
  onClick?: () => void;
}

interface StatGridProps {
  stats: StatItem[];
  className?: string;
}

export function StatGrid({ stats, className }: StatGridProps) {
  return (
    <div className={cn("stats-grid", className)}>
      {stats.map((stat) => (
        <StatCard
          key={stat.title}
          title={stat.title}
          value={stat.value}
          note={stat.note}
          icon={<stat.icon size={18} />}
          color={stat.color}
          onClick={stat.onClick}
        />
      ))}
    </div>
  );
}

export const DASHBOARD_STATS = [
  {
    title: "Total Projects",
    value: 0,
    note: "Saved in your workspace",
    icon: Building2,
    color: "blue" as const,
  },
  {
    title: "Workflows",
    value: 0,
    note: "Active workflow runs",
    icon: Monitor,
    color: "purple" as const,
  },
  {
    title: "Pending Approvals",
    value: 0,
    note: "Awaiting your decision",
    icon: ShieldAlert,
    color: "orange" as const,
  },
  {
    title: "Total Cost",
    value: "$0.0000",
    note: "LLM usage tracking",
    icon: PieChart,
    color: "green" as const,
  },
];
