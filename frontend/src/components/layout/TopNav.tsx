import { Bell } from "lucide-react";

interface TopNavProps {
  online: boolean | null;
  onLogout: () => void;
  page: string;
}

export function TopNav({ online, onLogout, page }: TopNavProps) {
  const dotColor = online === null ? "bg-amber-300" : online ? "bg-[#34d399]" : "bg-[#fb7185]";
  const textColor = online === null ? "text-amber-300" : online ? "text-[#34d399]" : "text-[#fb7185]";
  const label = online === null ? "Checking backend" : online ? "Backend connected" : "Backend offline";
  return (
    <header className="h-16 border-b border-[#283650] bg-[#0b1020]/93 flex items-center justify-between px-6 z-40 backdrop-blur-md sticky top-0">
      <div className="flex items-center gap-4">
        <button className="mobile-menu hidden md:flex items-center gap-2 p-2 rounded-xl text-[#9ba9c1] hover:text-white hover:bg-[#202d46] transition-colors" aria-label="Menu">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="3" x2="21" y1="12" y2="12" />
            <line x1="3" x2="21" y1="6" y2="6" />
            <line x1="3" x2="21" y1="18" y2="18" />
          </svg>
          <span className="text-sm font-medium text-[#f1f5ff] ml-2">Workspace</span>
        </button>
        <span className="text-xs text-[#9ba9c1]">/</span>
        <strong className="text-sm font-semibold text-[#f8faff]">{page}</strong>
      </div>

      <div className="flex items-center gap-3">
        <div className={`flex items-center gap-2 px-3 py-1.5 rounded-xl border border-[#283650] bg-[#141d31]`}>
          <div
            className={`w-2 h-2 rounded-full ${dotColor}`}
          />
          <span className={`text-[10px] font-medium ${textColor}`}>
            {label}
          </span>
        </div>
        <button className="p-2 rounded-xl text-[#9ba9c1] hover:text-white hover:bg-[#202d46] transition-colors" aria-label="Notifications">
          <Bell size={19} />
        </button>
        <button
          onClick={onLogout}
          className="px-4 py-2 rounded-lg border border-[#283650] text-xs font-semibold text-[#9ba9c1] hover:bg-[#202d46] hover:text-white transition-colors flex items-center gap-2"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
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
