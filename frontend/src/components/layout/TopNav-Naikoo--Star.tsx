import { Bell } from "lucide-react";

interface TopNavProps {
  online: boolean;
  onLogout: () => void;
  page: string;
}

export function TopNav({ online, onLogout, page }: TopNavProps) {
  return (
    <header className="topbar">
      <div className="breadcrumb">
        <button
          className="mobile-menu"
          aria-label="Menu"
        >
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <line x1="3" x2="21" y1="12" y2="12" />
            <line x1="3" x2="21" y1="6" y2="6" />
            <line x1="3" x2="21" y1="18" y2="18" />
          </svg>
        </button>
        Workspace
        <span className="text-[#283650]">/</span>
        <strong>{page}</strong>
      </div>

      <div className="topbar-actions">
        <div className={`connection ${online ? "online" : "offline"}`}>
          <i />
          {online ? "Backend connected" : "Backend offline"}
        </div>
        <button className="notification" aria-label="Notifications">
          <Bell size={19} />
        </button>
        <button
          onClick={onLogout}
          className="px-4 py-2 rounded-lg border border-[#283650] text-xs font-semibold text-[#9ba9c1] hover:bg-[#202d46] hover:text-white transition-colors flex items-center gap-2"
        >
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
            <polyline points="16 17 21 12 16 7" />
            <line x1="21" x2="9" y1="12" y2="12" />
          </svg>
          <span className="hidden sm:inline">Sign out</span>
        </button>
      </div>
    </header>
  );
}
