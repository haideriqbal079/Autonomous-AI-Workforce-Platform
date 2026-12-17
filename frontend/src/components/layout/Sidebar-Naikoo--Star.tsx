import {
  LayoutDashboard,
  Sparkles,
  Building2,
  ShieldAlert,
  Users,
  Settings,
  Target,
  Activity,
  PieChart,
  Zap,
  X,
  FileCode,
  Shield,
  Globe,
} from "lucide-react";
import type { CurrentUser } from "../../api/client";
import type { LucideIcon } from "lucide-react";

interface SidebarProps {
  user: CurrentUser;
  onLogout: () => void;
  collapsed: boolean;
  setCollapsed: (collapsed: boolean) => void;
  page: string;
  setPage: (page: string) => void;
  canManageUsers: boolean;
}

const NAV_ITEMS: Array<{
  name: string;
  icon: LucideIcon;
  ai?: boolean;
}> = [
  { name: "Dashboard", icon: LayoutDashboard },
  { name: "Generate Task", icon: Sparkles, ai: true },
  { name: "All Projects", icon: Building2 },
  { name: "Approvals", icon: ShieldAlert },
  { name: "AI Workforce", icon: Users },
  { name: "Artifacts", icon: FileCode },
  { name: "Reviews", icon: Shield },
  { name: "MCP Tools", icon: Globe },
  { name: "Costs", icon: PieChart },
  { name: "Audit Log", icon: Activity },
  { name: "Settings", icon: Settings },
];

export function Sidebar({
  user,
  onLogout,
  collapsed,
  setCollapsed,
  page,
  setPage,
  canManageUsers,
}: SidebarProps) {
  const navItemClass = (isActive: boolean) =>
    `nav-link ${isActive ? "active" : ""}`;

  return (
    <aside className={`sidebar ${collapsed ? "sidebar-open" : ""}`}>
      <div className="brand">
        <div className="flex items-center gap-2">
          <div className="brand-logo">
            <Target size={23} />
          </div>
          {!collapsed && (
            <div>
              <h2>
                AI<span className="text-indigo-400">Workforce</span>
              </h2>
              <small>AUTONOMOUS PLATFORM</small>
            </div>
          )}
        </div>
        {!collapsed && (
          <button
            className="close-menu"
            onClick={() => setCollapsed(false)}
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        )}
        <button
          onClick={onLogout}
          className="ml-auto p-2 rounded-xl text-[#9ba9c1] hover:text-red-400 hover:bg-[#202d46] transition-colors"
          aria-label="Sign out"
        >
          <X size={18} />
        </button>
      </div>

      {!collapsed && (
        <>
          <div className="workspace">
            <div className="workspace-logo">
              <Zap size={18} />
            </div>
            <div>
              <strong>My Workspace</strong>
              <small>Autonomous platform</small>
            </div>
          </div>

          <p className="nav-heading">WORKSPACE</p>

          <nav>
            {NAV_ITEMS.map((item) => {
              const isActive = page === item.name;
              const Icon = item.icon;
              return (
                <button
                  key={item.name}
                  className={navItemClass(isActive)}
                  onClick={() => { setPage(item.name); setCollapsed(false); }}
                >
                  <Icon size={18} />
                  <span>{item.name}</span>
                  {item.ai && (
                    <span className="ai-tag">AI</span>
                  )}
                </button>
              );
            })}
            {canManageUsers && (
              <button
                onClick={() => { setPage("Users"); setCollapsed(false); }}
                className={navItemClass(page === "Users")}
              >
                <Users size={18} />
                <span>Users</span>
              </button>
            )}
          </nav>

          <p className="nav-heading preferences">PREFERENCES</p>

          <button
            onClick={() => { setPage("Settings"); setCollapsed(false); }}
            className={navItemClass(page === "Settings")}
          >
            <Settings size={18} />
            <span>Settings</span>
          </button>

          <div className="sidebar-bottom">
            <div className="upgrade-card">
              <Sparkles size={22} />
              <h4>Scale with AI</h4>
              <p>
                Autonomous agents that plan, build, review, and deliver software.
              </p>
              <button onClick={() => setPage("Generate Task")}>
                Start a new project
                <svg
                  width="15"
                  height="15"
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
              </button>
            </div>

            <div className="profile">
              <div className="avatar">{user.email.charAt(0).toUpperCase()}</div>
              <div>
                <strong>{user.email}</strong>
                <small>{user.role}</small>
              </div>
            </div>
          </div>
        </>
      )}
    </aside>
  );
}
