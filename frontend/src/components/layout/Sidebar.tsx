import { useCallback } from "react";
import {
  LayoutDashboard, Sparkles, Building2, ShieldAlert, Users,
  Settings, Target, PieChart, Activity, PlugZap, ListTodo
} from "lucide-react";
import type { CurrentUser } from "../../api";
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
  { name: "My Tasks", icon: ListTodo },
  { name: "All Projects", icon: Building2 },
  { name: "Approvals", icon: ShieldAlert },
  { name: "AI Workforce", icon: Users },
  { name: "Costs", icon: PieChart },
  { name: "Audit Log", icon: Activity },
  { name: "MCP Tools", icon: PlugZap },
  { name: "Settings", icon: Settings }
];

export function Sidebar({
  user,
  onLogout,
  collapsed,
  setCollapsed,
  page,
  setPage,
  canManageUsers
}: SidebarProps) {
  const toggleCollapse = useCallback(() => setCollapsed(!collapsed), [setCollapsed, collapsed]);

  const navItemClass = (isActive: boolean) =>
    `flex items-center gap-3 px-3 py-2.5 rounded-xl text-[#9ba9c1] hover:text-white hover:bg-[#202d46] transition-all duration-200 ${isActive ? "bg-gradient-to-r from-indigo-500/20 to-purple-600/20 text-indigo-400 border-r-2 border-indigo-500 shadow-lg shadow-indigo-500/20" : ""}`;

  return (
    <aside className={`fixed left-0 top-0 h-screen border-r border-[#283650] bg-[#0e1527] z-50 transition-all duration-300 ${collapsed ? "w-20" : "w-64"}`}>
      <div className="flex flex-col h-full">
        {/* Brand */}
        <div className="h-16 border-b border-[#283650] flex items-center justify-between px-4">
          <button
            onClick={toggleCollapse}
            className="ml-2 mr-1 p-2 rounded-xl text-[#9ba9c1] hover:text-white hover:bg-[#202d46] transition-colors"
            aria-label="Toggle sidebar"
          >
            {collapsed ? "›" : "‹"}
          </button>
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center font-bold text-white shadow-lg shadow-indigo-500/30">
              <Target size={16} />
            </div>
            {!collapsed && (
              <div>
                <h2 className="font-bold text-lg tracking-tight text-white bg-gradient-to-r from-white to-cbd5e1 bg-clip-text text-transparent">
                  AI<span className="text-indigo-400">Workforce</span>
                </h2>
                <small className="text-xs text-[#8190ad] font-bold uppercase tracking-wider">AUTONOMOUS PLATFORM</small>
              </div>
            )}
          </div>
          <button
            onClick={onLogout}
            className="p-2 rounded-xl text-[#9ba9c1] hover:text-red-400 hover:bg-[#202d46] transition-colors"
            aria-label="Sign out"
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <polyline points="16 17 21 12 16 7" />
              <line x1="21" x2="9" y1="12" y2="12" />
            </svg>
          </button>
        </div>

        {/* Navigation */}
        <nav className="flex-1 px-2 py-4 overflow-y-auto">
          <div className="px-3">
            <h2 className="text-[10px] font-bold uppercase text-[#72819c] tracking-wider mb-3">
              Workspace
            </h2>
          </div>
          <div className="space-y-1">
            {NAV_ITEMS.map((item) => {
              const isActive = page === item.name || (item.name === "My Tasks" && (page.startsWith("My Tasks:") || page.startsWith("Workflow:")));
              const Icon = item.icon;
              return (
                <button
                  key={item.name}
                  onClick={() => { setPage(item.name); setCollapsed(false); }}
                  className={navItemClass(isActive)}
                >
                  <Icon size={18} />
                  {!collapsed && <span>{item.name}</span>}
                  {item.ai && !collapsed && (
                    <span className="ml-auto px-2 py-0.5 rounded text-[9px] font-bold bg-indigo-500 text-white">AI</span>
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
                {!collapsed && <span>Users</span>}
              </button>
            )}
          </div>
        </nav>

        <div className="px-3">
          <h2 className="text-[10px] font-bold uppercase text-[#72819c] tracking-wider mb-3 mt-8">
            Preferences
          </h2>
        </div>
        <button
          onClick={() => { setPage("Settings"); setCollapsed(false); }}
          className={navItemClass(page === "Settings")}
        >
          <Settings size={18} />
          {!collapsed && <span>Settings</span>}
        </button>

        {/* User Profile */}
        <div className="p-4 border-t border-[#283650] mt-auto">
          <div className="flex items-center gap-3 p-3 rounded-xl bg-[#202d46]/50">
            <div className="w-10 h-10 rounded-full bg-gradient-to-br from-indigo-600 to-teal-600 flex items-center justify-center text-white font-bold shadow-lg shadow-indigo-500/30">
              {user.email.charAt(0).toUpperCase()}
            </div>
            <div className="flex-1 min-w-0">
              <div className="text-sm font-semibold text-white truncate">{user.email}</div>
              <div className="text-[10px] text-[#74839e] uppercase tracking-tighter">{user.role}</div>
            </div>
          </div>
        </div>
      </div>
    </aside>
  );
}
