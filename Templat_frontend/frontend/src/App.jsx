import { useEffect, useState } from "react";
import {
  LayoutDashboard, Users, Target, Sparkles, Mail,
  Building2, Settings, Bell, Search, Plus,
  ArrowUpRight, TrendingUp, Globe, RefreshCw,
  Menu, X, Zap, CircleCheck, Clock3
} from "lucide-react";

import {
  AreaChart, Area, XAxis, YAxis, Tooltip,
  ResponsiveContainer, CartesianGrid
} from "recharts";

import "./index.css";
import "./style.css";

const API = "http://127.0.0.1:8000";

// ==========================================
// GENERAL HELPERS
// ==========================================

function toDateKey(value) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "";

  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0")
  ].join("-");
}

function getWebsiteUrl(website) {
  if (!website || typeof website !== "string") return null;

  const trimmed = website.trim();
  if (!trimmed) return null;

  const candidate = /^https?:\/\//i.test(trimmed)
    ? trimmed
    : `https://${trimmed}`;

  try {
    const parsed = new URL(candidate);

    if (
      parsed.protocol !== "http:" &&
      parsed.protocol !== "https:"
    ) {
      return null;
    }

    return parsed.href;
  } catch {
    return null;
  }
}

function formatLabel(value) {
  if (!value) return "Not specified";

  return String(value)
    .replaceAll("_", " ")
    .replace(/\b\w/g, char => char.toUpperCase());
}

// ==========================================
// MAIN APP
// ==========================================

export default function App() {
  const [page, setPage] = useState("Overview");
  const [leads, setLeads] = useState([]);
  const [activity, setActivity] = useState([]);

  const [online, setOnline] = useState(false);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);

  const [error, setError] = useState("");

  const [request, setRequest] = useState(
    "Find US healthcare technology companies that need AI/ML solutions and software agencies interested in AI outsourcing partnerships."
  );

  const [search, setSearch] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [dateFilter, setDateFilter] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);

  const [outreachRefresh, setOutreachRefresh] = useState(0);
  const [companyRefresh, setCompanyRefresh] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [confirmingItem, setConfirmingItem] = useState(null);
  const [deletingItem, setDeletingItem] = useState(null);
  // ==========================================
  // API REQUEST HANDLER
  // ==========================================

  async function api(path, options = {}) {
    const response = await fetch(`${API}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {})
      },
      ...options
    });

    if (!response.ok) {
      let message = "Something went wrong.";

      try {
        const errorData = await response.json();

        message =
          errorData.detail ||
          errorData.message ||
          JSON.stringify(errorData);
      } catch {
        message = await response.text();
      }

      throw new Error(message);
    }

    return response.status === 204
      ? null
      : response.json();
  }

  // ==========================================
  // LOAD LEADS
  // ==========================================

  async function loadLeads() {
    setLoading(true);

    try {
      const data = await api("/api/leads/");

      setLeads(
        Array.isArray(data)
          ? data
          : data?.leads || []
      );

      setOnline(true);
      setError("");
    } catch (err) {
      setOnline(false);
      setError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  }

  // ==========================================
  // LOAD ACTIVITY
  // ==========================================

  async function loadActivity() {
    try {
      const data = await api("/api/dashboard/activity");
      const rows = Array.isArray(data) ? data : [];

      setActivity(
        rows.map(row => {
          const rawDate =
            row.dateKey ||
            row.date ||
            row.created_at ||
            row.createdAt;

          return {
            ...row,
            dateKey: rawDate ? toDateKey(rawDate) : ""
          };
        })
      );
    } catch (err) {
      console.error("Failed to load dashboard activity:", err);
    }
  }

  // ==========================================
  // INITIAL DATA LOAD
  // ==========================================

  useEffect(() => {
    loadLeads();
    loadActivity();
  }, []);

  // ==========================================
  // PAGE-SPECIFIC REFRESH
  // ==========================================

  async function refreshCurrentPage() {
    if (refreshing) return;

    setRefreshing(true);
    setError("");

    try {
      if (page === "Outreach Center") {
        // The Outreach component reloads its history
        // when this refresh key changes.
        setOutreachRefresh(value => value + 1);

        // Also refresh leads used in the outreach selector.
        await loadLeads();
      } else if (page === "Company Intelligence") {
        await Promise.all([
          loadLeads(),
          loadActivity()
        ]);

        // The Company Intelligence component reloads
        // its saved report when this key changes.
        setCompanyRefresh(value => value + 1);
      } else {
        await Promise.all([
          loadLeads(),
          loadActivity()
        ]);
      }
    } catch (err) {
      setError(err.message || "Refresh failed.");
    } finally {
      setRefreshing(false);
    }
  }

  // ==========================================
  // GENERATE LEADS
  // ==========================================

  async function generateLeads(e) {
    e.preventDefault();

    setGenerating(true);
    setError("");

    try {
      await api("/api/agent/generate", {
        method: "POST",
        body: JSON.stringify({
          user_request: request
        })
      });

      await loadLeads();
      await loadActivity();

      setPriorityFilter("ALL");
      setDateFilter("");
      setSearch("");

      setPage("All Leads");
    } catch (err) {
      setError(err.message);
    } finally {
      setGenerating(false);
    }
  }

  // ==========================================
  // UPDATE LEAD STATUS
  // ==========================================

  async function updateStatus(id, status) {
    try {
      await api(`/api/leads/${id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status })
      });

      await loadLeads();
    } catch (err) {
      setError(err.message);
    }
  }

  // ==========================================
  // PRIORITY COUNTS
  // ==========================================

  const high = leads.filter(
    lead => String(lead.priority || "").toUpperCase() === "HIGH"
  ).length;

  const medium = leads.filter(
    lead => String(lead.priority || "").toUpperCase() === "MEDIUM"
  ).length;

  const low = leads.filter(
    lead => String(lead.priority || "").toUpperCase() === "LOW"
  ).length;

  // ==========================================
  // DATE FILTERING
  // ==========================================

  function getLeadDate(lead) {
    const value =
      lead.created_at ||
      lead.createdAt ||
      lead.created_on;

    if (!value) return null;

    const parsed = new Date(value);

    return Number.isNaN(parsed.getTime())
      ? null
      : parsed;
  }

  // ==========================================
  // SEARCH AND FILTER
  // ==========================================

  const filtered = leads.filter(lead => {
    const matchesSearch = (
      lead.company_name || ""
    )
      .toLowerCase()
      .includes(search.toLowerCase());

    const matchesPriority =
      priorityFilter === "ALL" ||
      String(lead.priority || "").toUpperCase() === priorityFilter;

    const created = getLeadDate(lead);

    const matchesDate =
      !dateFilter ||
      (created && toDateKey(created) === dateFilter);

    return (
      matchesSearch &&
      matchesPriority &&
      matchesDate
    );
  });

  // ==========================================
  // NAVIGATION
  // ==========================================

  const navigation = [
    { name: "Overview", icon: LayoutDashboard },
    { name: "Generate Leads", icon: Sparkles },
    { name: "All Leads", icon: Users },
    { name: "Company Intelligence", icon: Building2 },
    { name: "Outreach Center", icon: Mail }
  ];

  // ==========================================
  // FILTER HELPERS
  // ==========================================

  function filterByPriority(priority) {
    setPriorityFilter(priority);
    setDateFilter("");
    setSearch("");
    setPage("All Leads");
  }

  function clearFilters() {
    setPriorityFilter("ALL");
    setDateFilter("");
    setSearch("");
  }

  // ==========================================
  // MAIN UI
  // ==========================================

  return (
    <div className="app-shell">

      {/* SIDEBAR */}

      <aside className={`sidebar ${menuOpen ? "sidebar-open" : ""}`}>

        <div className="brand">
          <div className="brand-logo">
            <Target size={23} />
          </div>

          <div>
            <h2>LeadGen<span>AI</span></h2>
            <small>INTELLIGENCE PLATFORM</small>
          </div>

          <button
            className="close-menu"
            onClick={() => setMenuOpen(false)}
          >
            <X />
          </button>
        </div>

        <div className="workspace">
          <div className="workspace-logo">
            <Zap size={18} />
          </div>

          <div>
            <strong>My Workspace</strong>
            <small>Professional plan</small>
          </div>
        </div>

        <p className="nav-heading">WORKSPACE</p>

        <nav>
          {navigation.map(({ name, icon: Icon }) => (
            <button
              key={name}
              className={`nav-link ${page === name ? "active" : ""}`}
              onClick={() => {
                setPage(name);
                setMenuOpen(false);
              }}
            >
              <Icon size={18} />
              <span>{name}</span>

              {name === "Generate Leads" && (
                <span className="ai-tag">AI</span>
              )}
            </button>
          ))}
        </nav>

        <p className="nav-heading preferences">
          PREFERENCES
        </p>

        <button
          className={`nav-link ${page === "Settings" ? "active" : ""}`}
          onClick={() => setPage("Settings")}
        >
          <Settings size={18} />
          <span>Settings</span>
        </button>

        <div className="sidebar-bottom">

          <div className="upgrade-card">
            <Sparkles size={22} />
            <h4>Grow with AI</h4>

            <p>
              Discover new opportunities with intelligent research.
            </p>

            <button onClick={() => setPage("Generate Leads")}>
              Explore AI tools
              <ArrowUpRight size={15} />
            </button>
          </div>

          <div className="profile">
            <div className="avatar">HI</div>

            <div>
              <strong>Workspace Admin</strong>
              <small>Administrator</small>
            </div>
          </div>

        </div>
      </aside>

      {menuOpen && (
        <div
          className="overlay"
          onClick={() => setMenuOpen(false)}
        />
      )}

      {/* MAIN AREA */}

      <main className="main-area">

        <header className="topbar">

          <div className="breadcrumb">
            <button
              className="mobile-menu"
              onClick={() => setMenuOpen(true)}
            >
              <Menu />
            </button>

            Workspace
            <span>/</span>
            <strong>{page}</strong>
          </div>

          <div className="topbar-actions">

            <div className={`connection ${online ? "online" : "offline"}`}>
              <i />
              {online ? "Backend connected" : "Backend offline"}
            </div>

            <button className="notification">
              <Bell size={19} />
            </button>

            <div className="avatar">HI</div>

          </div>
        </header>

        <div className="content">

          {error && (
            <div className="error-message">
              {error}

              <button onClick={() => setError("")}>
                <X size={16} />
              </button>
            </div>
          )}

          {/* PAGE HEADING */}

          <div className="page-heading">

            <div>
              <div className="eyebrow">
                ✦ AI-POWERED BUSINESS DEVELOPMENT
              </div>

              <h1>
                {page === "Overview"
                  ? "Dashboard overview"
                  : page}
              </h1>

              <p>
                Discover opportunities. Build relationships. Grow smarter.
              </p>
            </div>

            <div className="heading-buttons">

              <button
                className="secondary-btn"
                onClick={refreshCurrentPage}
                disabled={refreshing}
              >
                <RefreshCw
                  size={16}
                  className={refreshing ? "ci-spin" : ""}
                />
                {refreshing ? "Refreshing..." : "Refresh"}
              </button>

              <button
                className="primary-btn"
                onClick={() => setPage("Generate Leads")}
              >
                <Plus size={17} />
                Generate leads
              </button>

            </div>
          </div>

          {/* ======================================
              OVERVIEW PAGE
          ====================================== */}

          {page === "Overview" && (
            <>

              <section className="hero-banner">

                <div className="hero-text">

                  <div className="hero-label">
                    <Sparkles size={14} />
                    YOUR AI RESEARCH ASSISTANT
                  </div>

                  <h2>
                    Find your next <span>big opportunity.</span>
                  </h2>

                  <p>
                    Let your AI agent discover, research and qualify
                    potential clients while you focus on growing your business.
                  </p>

                  <button onClick={() => setPage("Generate Leads")}>
                    Start discovering
                    <ArrowUpRight size={16} />
                  </button>

                </div>

                <div className="hero-visual">
                  <div className="hero-orbit orbit-a" />
                  <div className="hero-orbit orbit-b" />

                  <div className="hero-target">
                    <Target size={55} />
                  </div>

                  <div className="floating-card float-a">
                    <Building2 size={17} />
                    Company discovery
                    <CircleCheck size={15} />
                  </div>

                  <div className="floating-card float-b">
                    <Sparkles size={17} />
                    AI qualification
                    <CircleCheck size={15} />
                  </div>
                </div>

              </section>

              {/* STAT CARDS */}

              <section className="stats-grid">

                <Stat
                  title="Total leads discovered"
                  value={leads.length}
                  note="Saved in your workspace"
                  icon={Users}
                  color="blue"
                  onClick={() => filterByPriority("ALL")}
                />

                <Stat
                  title="High priority"
                  value={high}
                  note="Strong opportunities"
                  icon={Target}
                  color="purple"
                  onClick={() => filterByPriority("HIGH")}
                />

                <Stat
                  title="Medium priority"
                  value={medium}
                  note="Worth further research"
                  icon={TrendingUp}
                  color="orange"
                  onClick={() => filterByPriority("MEDIUM")}
                />

                <Stat
                  title="Low priority"
                  value={low}
                  note="Lower qualification score"
                  icon={Clock3}
                  color="green"
                  onClick={() => filterByPriority("LOW")}
                />

              </section>

              {/* CHART AND DISTRIBUTION */}

              <section className="dashboard-grid">

                <div className="panel">

                  <div className="panel-heading">
                    <div>
                      <h3>Lead discovery activity</h3>
                      <p>Actual database activity</p>
                    </div>

                    <span className="period-label">
                      Last 7 days
                    </span>
                  </div>

                  <div className="chart-total">
                    {leads.length}
                    <small>leads currently saved</small>
                  </div>

                  <div className="chart">

                    <ResponsiveContainer width="100%" height="100%">

                      <AreaChart
                        data={activity}
                        onClick={(chartData) => {
                          const point =
                            chartData?.activePayload?.[0]?.payload;

                          const rawDate =
                            point?.dateKey ||
                            point?.date ||
                            point?.created_at;

                          if (rawDate) {
                            const key = toDateKey(rawDate);

                            if (key) {
                              setDateFilter(key);
                              setPriorityFilter("ALL");
                              setSearch("");
                              setPage("All Leads");
                            }
                          }
                        }}
                        style={{ cursor: "pointer" }}
                      >

                        <defs>
                          <linearGradient
                            id="leadFill"
                            x1="0"
                            y1="0"
                            x2="0"
                            y2="1"
                          >
                            <stop
                              offset="0%"
                              stopColor="#8977ff"
                              stopOpacity={0.35}
                            />
                            <stop
                              offset="100%"
                              stopColor="#8977ff"
                              stopOpacity={0}
                            />
                          </linearGradient>
                        </defs>

                        <CartesianGrid
                          stroke="#293047"
                          strokeDasharray="3 5"
                          vertical={false}
                        />

                        <XAxis
                          dataKey="day"
                          axisLine={false}
                          tickLine={false}
                          tick={{
                            fill: "#858eaa",
                            fontSize: 11
                          }}
                        />

                        <YAxis
                          axisLine={false}
                          tickLine={false}
                          tick={{
                            fill: "#858eaa",
                            fontSize: 11
                          }}
                          allowDecimals={false}
                        />

                        <Tooltip
                          contentStyle={{
                            background: "#171d30",
                            border: "1px solid #343c55",
                            borderRadius: 9,
                            color: "#fff"
                          }}
                        />

                        <Area
                          type="monotone"
                          dataKey="leads"
                          stroke="#9482ff"
                          strokeWidth={3}
                          fill="url(#leadFill)"
                        />

                      </AreaChart>

                    </ResponsiveContainer>

                  </div>
                </div>

                {/* PRIORITY DISTRIBUTION */}

                <div className="panel distribution">

                  <div className="panel-heading">
                    <div>
                      <h3>Lead distribution</h3>
                      <p>By priority level</p>
                    </div>
                  </div>

                  <div className="distribution-content">

                    <div className="distribution-number">
                      {leads.length}
                      <small>Total leads</small>
                    </div>

                    <div className="distribution-bars">

                      <PriorityBar
                        label="High"
                        value={high}
                        total={leads.length}
                        color="purple"
                        onClick={() => filterByPriority("HIGH")}
                      />

                      <PriorityBar
                        label="Medium"
                        value={medium}
                        total={leads.length}
                        color="orange"
                        onClick={() => filterByPriority("MEDIUM")}
                      />

                      <PriorityBar
                        label="Low"
                        value={low}
                        total={leads.length}
                        color="green"
                        onClick={() => filterByPriority("LOW")}
                      />

                    </div>
                  </div>
                </div>

              </section>

              {/* RECENT LEADS */}

              <section className="panel recent-panel">

                <div className="panel-heading">
                  <div>
                    <h3>Recently discovered leads</h3>
                    <p>Your latest company research results</p>
                  </div>

                  <button
                    className="view-all"
                    onClick={() => {
                      clearFilters();
                      setPage("All Leads");
                    }}
                  >
                    View all leads
                    <ArrowUpRight size={15} />
                  </button>
                </div>

                <LeadTable
                  leads={leads.slice(0, 5)}
                  onStatus={updateStatus}
                />

                {!leads.length && (
                  <EmptyState
                    loading={loading}
                    onClick={() => setPage("Generate Leads")}
                  />
                )}

              </section>

            </>
          )}

          {/* ======================================
              GENERATE LEADS PAGE
          ====================================== */}

          {page === "Generate Leads" && (

            <section className="generator-grid">

              <div className="panel generator-panel">

                <div className="generator-title">
                  <div className="generator-icon">
                    <Sparkles size={23} />
                  </div>

                  <div>
                    <h2>AI Lead Discovery</h2>
                    <p>
                      Tell your agent what kind of companies you want to find.
                    </p>
                  </div>
                </div>

                <form onSubmit={generateLeads}>

                  <label>Describe your ideal leads</label>

                  <textarea
                    value={request}
                    onChange={e => setRequest(e.target.value)}
                    rows={7}
                  />

                  <p className="helper-text">
                    Include industry, location, company size and services.
                  </p>

                  <button
                    className="primary-btn generate-btn"
                    disabled={generating || !online}
                  >
                    {generating
                      ? "Researching companies..."
                      : (
                        <>
                          <Sparkles size={17} />
                          Start AI research
                          <ArrowUpRight size={16} />
                        </>
                      )}
                  </button>

                  {!online && (
                    <p className="helper-text">
                      Start your FastAPI backend to generate leads.
                    </p>
                  )}

                </form>

              </div>

              <div className="panel process-panel">

                <h3>How your AI agent works</h3>
                <p>Your multi-step intelligent research workflow.</p>

                {[
                  ["01", "Strategic planning", "Creates targeted search queries", Search],
                  ["02", "Web research", "Collects company information", Globe],
                  ["03", "AI analysis", "Identifies business opportunities", Sparkles],
                  ["04", "Lead qualification", "Scores and prioritizes prospects", Target]
                ].map(([n, title, desc, Icon]) => (

                  <div className="process-step" key={n}>
                    <span>{n}</span>
                    <Icon size={19} />

                    <div>
                      <strong>{title}</strong>
                      <small>{desc}</small>
                    </div>
                  </div>

                ))}

                <div className="secure-note">
                  <CircleCheck size={17} />
                  Leads are saved in your database.
                </div>

              </div>

            </section>
          )}

          {/* ======================================
              ALL LEADS PAGE
          ====================================== */}

          {page === "All Leads" && (

            <section className="panel leads-panel">

              <div className="panel-heading">

                <div>
                  <h3>Lead database</h3>
                  <p>
                    Search and manage your discovered companies.
                  </p>
                </div>

                <button
                  className="secondary-btn"
                  onClick={refreshCurrentPage}
                  disabled={refreshing}
                >
                  <RefreshCw
                    size={15}
                    className={refreshing ? "ci-spin" : ""}
                  />
                  {refreshing ? "Refreshing..." : "Refresh"}
                </button>

              </div>

              <div className="search-field">
                <Search size={17} />

                <input
                  placeholder="Search companies..."
                  value={search}
                  onChange={e => setSearch(e.target.value)}
                />
              </div>

              <div className="active-filters">

                <span>
                  Showing {filtered.length} of {leads.length} leads
                </span>

                {priorityFilter !== "ALL" && (
                  <span className="filter-chip">
                    {priorityFilter} priority
                  </span>
                )}

                {dateFilter && (
                  <span className="filter-chip">
                    {dateFilter}
                  </span>
                )}

                {(priorityFilter !== "ALL" || dateFilter || search) && (
                  <button
                    className="clear-filters"
                    onClick={clearFilters}
                  >
                    Clear filters ×
                  </button>
                )}

              </div>

              <LeadTable
                leads={filtered}
                onStatus={updateStatus}
                full
              />

              {!filtered.length && (
                <EmptyState
                  loading={loading}
                  onClick={() => setPage("Generate Leads")}
                />
              )}

            </section>
          )}

          {/* ======================================
              COMPANY INTELLIGENCE PAGE
          ====================================== */}

          {page === "Company Intelligence" && (
            <CompanyIntelligencePage
              api={api}
              refreshKey={companyRefresh}
              onSaved={async () => {
                await loadLeads();
                await loadActivity();
              }}
            />
          )}

          {/* ======================================
              OUTREACH CENTER PAGE
          ====================================== */}

          {page === "Outreach Center" && (
            <OutreachCenterPage
              api={api}
              leads={leads}
              refreshKey={outreachRefresh}
            />
          )}
{/* ======================================
    SETTINGS PAGE
====================================== */}

{page === "Settings" && (
  <SettingsPage api={api} />
)}
          {/* ======================================
              OTHER PAGES
          ====================================== */}

          {page !== "Overview" &&
            page !== "Generate Leads" &&
            page !== "All Leads" &&
            page !== "Company Intelligence" &&
            page !== "Outreach Center" && 
            page !== "Outreach Center" &&
            page !== "Settings" && 
            
            (

              <section className="panel coming-soon">

                <div>
                  <Sparkles size={30} />
                </div>

                <h2>{page}</h2>

                <p>
                  This workspace module is part of the next development phase.
                </p>

                <button
                  className="primary-btn"
                  onClick={() => setPage("Overview")}
                >
                  Back to dashboard
                </button>

              </section>
            )}

          {/* FOOTER */}

          <footer className="footer">
            <span>© 2026 LeadGen AI</span>
            <span>Powered by intelligent research ✦</span>
          </footer>

        </div>
      </main>
    </div>
  );
}

// ==========================================
// COMPANY INTELLIGENCE COMPONENT
// ==========================================

function CompanyIntelligencePage({ api, onSaved, refreshKey }) {
  const [companyName, setCompanyName] = useState("");
  const [website, setWebsite] = useState("");

  const [report, setReport] = useState(null);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const [savedId, setSavedId] = useState(null);

  const [retrieveId, setRetrieveId] = useState("");
  const [retrieving, setRetrieving] = useState(false);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // ------------------------------------------
  // RESTORE REPORT FROM DATABASE RESPONSE
  // ------------------------------------------

  function normalizeSavedReport(data) {
    const details = data.details || {};

    return {
      company_name: data.company_name,
      website: data.website,
      company_type: data.company_type,
      business_description: data.business_description,
      total_score: data.total_score,
      priority: data.priority,
      confidence: data.confidence,
      source_urls: data.source_urls || [],
      ...details,
      qualification: details.qualification || {
        total_score: data.total_score,
        priority: data.priority,
        confidence: data.confidence
      }
    };
  }

  // ------------------------------------------
  // RESEARCH COMPANY
  // ------------------------------------------

  async function researchCompany(e) {
    e.preventDefault();

    if (!companyName.trim()) {
      setError("Please enter a company name.");
      return;
    }

    setLoading(true);
    setError("");
    setSuccess("");
    setReport(null);
    setSavedId(null);

    try {
      const data = await api("/api/intelligence/research", {
        method: "POST",
        body: JSON.stringify({
          company_name: companyName.trim(),
          website: website.trim() || null
        })
      });

      if (!data?.found || !data?.company) {
        setReport(null);
        setError(
          data?.message ||
          "No reliable company intelligence was found. Try another company or provide its official website."
        );
        return;
      }

      setReport(data.company);

      setSuccess(
        `Research completed successfully for ${data.company.company_name || companyName}.`
      );
    } catch (err) {
      setError(err.message || "Company research failed.");
    } finally {
      setLoading(false);
    }
  }

  // ------------------------------------------
  // SAVE INTELLIGENCE
  // ------------------------------------------

  async function saveIntelligence() {
    if (!report) return;

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      const data = await api("/api/intelligence/save", {
        method: "POST",
        body: JSON.stringify({
          company: report
        })
      });

      setSavedId(data.id);

      setSuccess(
        `Company intelligence saved successfully. Database ID: ${data.id}`
      );

      if (onSaved) {
        await onSaved();
      }
    } catch (err) {
      setError(err.message || "Could not save company intelligence.");
    } finally {
      setSaving(false);
    }
  }

  // ------------------------------------------
  // RETRIEVE SAVED INTELLIGENCE
  // ------------------------------------------

  async function retrieveIntelligence(e) {
    e.preventDefault();

    const id = retrieveId.trim();

    if (!id) {
      setError("Please enter a saved database ID.");
      return;
    }

    setRetrieving(true);
    setError("");
    setSuccess("");
    setReport(null);

    try {
      const data = await api(
        `/api/intelligence/${encodeURIComponent(id)}`
      );

      setReport(normalizeSavedReport(data));
      setSavedId(data.id);

      setSuccess(
        `Saved company intelligence retrieved successfully. Database ID: ${data.id}`
      );
    } catch (err) {
      setError(
        err.message ||
        "Could not retrieve this record. Please check the database ID."
      );
    } finally {
      setRetrieving(false);
    }
  }

  // ------------------------------------------
  // REFRESH SAVED INTELLIGENCE
  // ------------------------------------------

  async function refreshSavedIntelligence() {
    if (!savedId) {
      setSuccess(
        report
          ? "This report has not been saved yet. Save it to enable database refresh."
          : "Company Intelligence page refreshed."
      );
      return;
    }

    setLoading(true);
    setError("");
    setSuccess("");

    try {
      const data = await api(
        `/api/intelligence/${encodeURIComponent(savedId)}`
      );

      setReport(normalizeSavedReport(data));
      setSavedId(data.id);

      setSuccess("Saved company intelligence refreshed successfully.");
    } catch (err) {
      setError(err.message || "Could not refresh saved intelligence.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (refreshKey > 0) {
      refreshSavedIntelligence();
    }
  }, [refreshKey]);

  // ------------------------------------------
  // REPORT VALUES
  // ------------------------------------------

  const qualification = report?.qualification || {};

  const score = Number(
    qualification.total_score ??
    report?.total_score ??
    0
  );

  const priority = (
    qualification.priority ||
    report?.priority ||
    "NOT RATED"
  ).toUpperCase();

  const confidence = (
    qualification.confidence ||
    report?.confidence ||
    "N/A"
  ).toUpperCase();

  const sourceUrls = Array.isArray(report?.source_urls)
    ? report.source_urls
    : [];

  const independentSources =
    qualification.independent_source_count ??
    report?.independent_source_count ??
    sourceUrls.length;

  const signals = [
    {
      key: "services",
      title: "Company Services",
      description: "Products and services offered by the company.",
      icon: Building2
    },
    {
      key: "verified_ai_signals",
      title: "Verified AI Signals",
      description: "Evidence of AI, machine learning, or data capabilities.",
      icon: Sparkles
    },
    {
      key: "buying_signals",
      title: "Buying Signals",
      description: "Indicators of potential demand or purchasing intent.",
      icon: TrendingUp
    },
    {
      key: "hiring_signals",
      title: "Hiring Signals",
      description: "Relevant hiring activity and skill requirements.",
      icon: Users
    },
    {
      key: "potential_opportunities",
      title: "Potential Opportunities",
      description: "Possible AI/ML services or business opportunities.",
      icon: Target
    },
    {
      key: "partnership_signals",
      title: "Partnership Signals",
      description: "Possible collaboration and outsourcing opportunities.",
      icon: Globe
    }
  ];

  // ------------------------------------------
  // NORMALIZE REPORT LIST ITEMS
  // ------------------------------------------

  function getItemText(item) {
    if (typeof item === "string") return item;
    if (typeof item === "number") return String(item);

    if (item && typeof item === "object") {
      return (
        item.description ||
        item.signal ||
        item.title ||
        item.name ||
        item.text ||
        item.evidence ||
        JSON.stringify(item)
      );
    }

    return "";
  }

  function getSignalItems(key) {
    const value = report?.[key];

    if (Array.isArray(value)) return value;

    if (typeof value === "string" && value.trim()) {
      return [value];
    }

    return [];
  }

  function getEvidenceItems() {
    const evidence = report?.evidence;

    if (Array.isArray(evidence)) return evidence;

    if (typeof evidence === "string" && evidence.trim()) {
      return [evidence];
    }

    if (evidence && typeof evidence === "object") {
      return Object.entries(evidence).map(([key, value]) => ({
        title: formatLabel(key),
        description: getItemText(value)
      }));
    }

    return [];
  }

  // ==========================================
  // COMPANY INTELLIGENCE UI
  // ==========================================

  return (
    <div className="ci-page">

      {/* RESEARCH FORM */}

      <section className="panel ci-search-panel">

        <div className="ci-section-heading">
          <div className="ci-heading-icon">
            <Building2 size={25} />
          </div>

          <div>
            <h2>Company Intelligence Research</h2>
            <p>
              Research a company to discover its business profile,
              AI capabilities, buying signals, and potential opportunities.
            </p>
          </div>
        </div>

        <form className="ci-form" onSubmit={researchCompany}>

          <div className="ci-input-group">
            <label htmlFor="ci-company-name">
              Company Name *
            </label>

            <input
              id="ci-company-name"
              type="text"
              placeholder="e.g. Butterfly Network"
              value={companyName}
              onChange={e => setCompanyName(e.target.value)}
              required
            />
          </div>

          <div className="ci-input-group">
            <label htmlFor="ci-company-website">
              Company Website
            </label>

            <input
              id="ci-company-website"
              type="text"
              placeholder="e.g. https://www.butterflynetwork.com"
              value={website}
              onChange={e => setWebsite(e.target.value)}
            />

            <small>
              Providing the official website can improve research accuracy.
            </small>
          </div>

          <button
            type="submit"
            className="primary-btn ci-research-btn"
            disabled={loading || !companyName.trim()}
          >
            {loading ? (
              <>
                <RefreshCw size={17} className="ci-spin" />
                Researching company...
              </>
            ) : (
              <>
                <Search size={17} />
                Research Company
                <ArrowUpRight size={16} />
              </>
            )}
          </button>

        </form>

        {loading && (
          <div className="ci-loading">
            <div className="ci-loading-track">
              <i />
            </div>

            <strong>AI research is in progress</strong>

            <p>
              Collecting company information, analyzing signals,
              and evaluating potential opportunities.
            </p>
          </div>
        )}

        {error && (
          <div className="ci-alert ci-alert-error">
            <X size={17} />
            <span>{error}</span>
          </div>
        )}

        {success && (
          <div className="ci-alert ci-alert-success">
            <CircleCheck size={17} />
            <span>{success}</span>
          </div>
        )}

      </section>

      {/* RETRIEVE SAVED REPORT */}

      <section className="panel ci-retrieve-panel">

        <div>
          <h3>Retrieve Saved Intelligence</h3>
          <p>
            Enter a database ID to load a previously saved company report.
          </p>
        </div>

        <form
          className="ci-retrieve-form"
          onSubmit={retrieveIntelligence}
        >
          <input
            type="number"
            min="1"
            placeholder="Enter database ID"
            value={retrieveId}
            onChange={e => setRetrieveId(e.target.value)}
          />

          <button
            type="submit"
            className="secondary-btn"
            disabled={retrieving || !retrieveId.trim()}
          >
            {retrieving ? (
              <>
                <RefreshCw size={15} className="ci-spin" />
                Retrieving...
              </>
            ) : (
              <>
                <Search size={15} />
                Retrieve
              </>
            )}
          </button>
        </form>

      </section>

      {/* REPORT */}

      {report ? (
        <div className="ci-report">

          {/* COMPANY PROFILE */}

          <section className="panel ci-company-card">

            <div className="ci-company-top">

              <div className="ci-company-identity">

                <div className="ci-company-avatar">
                  <Building2 size={27} />
                </div>

                <div>
                  <div className="ci-company-label">
                    COMPANY PROFILE
                  </div>

                  <h2>
                    {report.company_name || "Company"}
                  </h2>

                  {getWebsiteUrl(report.website) ? (
                    <a
                      className="ci-website-link"
                      href={getWebsiteUrl(report.website)}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      <Globe size={13} />
                      {report.website}
                      <ArrowUpRight size={13} />
                    </a>
                  ) : (
                    <span className="ci-muted">
                      Website not available
                    </span>
                  )}
                </div>

              </div>

              <span
                className={`ci-priority ci-${priority.toLowerCase()}`}
              >
                {priority} PRIORITY
              </span>

            </div>

            <p className="ci-description">
              {report.business_description ||
                report.description ||
                "No business description is available in this report."}
            </p>

            <div className="ci-company-meta">

              <span>
                <Building2 size={14} />
                {formatLabel(report.company_type)}
              </span>

              <span>
                <Globe size={14} />
                {independentSources} independent sources
              </span>

              {savedId && (
                <span>
                  <CircleCheck size={14} />
                  Saved record ID: {savedId}
                </span>
              )}

            </div>

          </section>

          {/* QUALIFICATION METRICS */}

          <section className="ci-metrics-grid">

            <div className="panel ci-metric-card">
              <span>Qualification Score</span>

              <strong>
                {score}
                <small>/100</small>
              </strong>

              <div className="ci-score-track">
                <i
                  style={{
                    width: `${Math.max(0, Math.min(100, score))}%`
                  }}
                />
              </div>

              <small>Overall company qualification</small>
            </div>

            <div className="panel ci-metric-card">
              <span>Priority</span>

              <strong className="ci-metric-text">
                {priority}
              </strong>

              <small>Based on qualification analysis</small>
            </div>

            <div className="panel ci-metric-card">
              <span>Research Confidence</span>

              <strong className="ci-metric-text">
                {confidence}
              </strong>

              <small>AI research confidence level</small>
            </div>

            <div className="panel ci-metric-card">
              <span>Independent Sources</span>

              <strong>{independentSources}</strong>

              <small>Sources used for research</small>
            </div>

          </section>

          {/* SIGNALS */}

          <section className="ci-signals-grid">

            {signals.map(({ key, title, description, icon: Icon }) => {
              const items = getSignalItems(key);

              return (
                <div
                  className="panel ci-signal-card"
                  key={key}
                >

                  <div className="ci-signal-heading">
                    <div className="ci-signal-icon">
                      <Icon size={19} />
                    </div>

                    <div>
                      <h3>{title}</h3>
                      <p>{description}</p>
                    </div>
                  </div>

                  {items.length ? (
                    <ul className="ci-signal-list">
                      {items.map((item, index) => (
                        <li key={`${key}-${index}`}>
                          <CircleCheck size={15} />
                          <span>{getItemText(item)}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="ci-empty">
                      No information available in this category.
                    </p>
                  )}

                </div>
              );
            })}

          </section>

          {/* EVIDENCE */}

          <section className="panel ci-evidence-panel">

            <div className="ci-report-heading">
              <div>
                <h3>Research Evidence</h3>
                <p>
                  Supporting evidence collected during company research.
                </p>
              </div>

              <span className="ci-source-count">
                {getEvidenceItems().length} ITEMS
              </span>
            </div>

            {getEvidenceItems().length ? (
              <ul className="ci-evidence-list">
                {getEvidenceItems().map((item, index) => (
                  <li key={`evidence-${index}`}>
                    <CircleCheck size={16} />

                    <span>
                      {typeof item === "object" && item !== null ? (
                        <>
                          {item.title && (
                            <strong>{item.title}: </strong>
                          )}
                          {getItemText(item)}
                        </>
                      ) : (
                        getItemText(item)
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="ci-empty">
                No separate evidence entries were included in this report.
              </p>
            )}

          </section>

          {/* SOURCES */}

          <section className="panel ci-sources-panel">

            <div className="ci-report-heading">
              <div>
                <h3>Research Sources</h3>
                <p>
                  Websites and pages referenced during company research.
                </p>
              </div>

              <span className="ci-source-count">
                {sourceUrls.length} SOURCES
              </span>
            </div>

            {sourceUrls.length ? (
              <div className="ci-source-list">

                {sourceUrls.map((source, index) => {
                  const sourceUrl =
                    typeof source === "string"
                      ? source
                      : source?.url || source?.source_url || "";

                  const validUrl = getWebsiteUrl(sourceUrl);

                  return (
                    <div
                      className="ci-source-item"
                      key={`source-${index}`}
                    >
                      <Globe size={15} />

                      {validUrl ? (
                        <a
                          href={validUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          <span>{sourceUrl}</span>
                          <ArrowUpRight size={14} />
                        </a>
                      ) : (
                        <span>{getItemText(source)}</span>
                      )}
                    </div>
                  );
                })}

              </div>
            ) : (
              <p className="ci-empty">
                No source URLs were included in this report.
              </p>
            )}

          </section>

          {/* SAVE REPORT */}

          <section className="panel ci-save-panel">

            <div>
              <h3>
                {savedId
                  ? "Intelligence Saved"
                  : "Save Company Intelligence"}
              </h3>

              <p>
                {savedId
                  ? `This report is saved in your database with ID ${savedId}.`
                  : "Save this research report to your LeadGen AI database so you can retrieve and manage it later."}
              </p>
            </div>

            <button
              className="primary-btn"
              onClick={saveIntelligence}
              disabled={saving || Boolean(savedId)}
            >
              {saving ? (
                <>
                  <RefreshCw size={16} className="ci-spin" />
                  Saving...
                </>
              ) : savedId ? (
                <>
                  <CircleCheck size={16} />
                  Saved · ID {savedId}
                </>
              ) : (
                <>
                  <Plus size={17} />
                  Save Intelligence
                </>
              )}
            </button>

          </section>

        </div>
      ) : (
        !loading && (
          <section className="panel ci-empty-state">

            <div className="ci-empty-icon">
              <Sparkles size={30} />
            </div>

            <h3>No Company Report Yet</h3>

            <p>
              Enter a company name above and click Research Company.
              Your AI agent will analyze the company and display its
              profile, business signals, opportunities, and qualification.
            </p>

          </section>
        )
      )}

    </div>
  );
}
// ==========================================
// STATISTIC CARD
// ==========================================

function Stat({
  title,
  value,
  note,
  icon: Icon,
  color,
  onClick
}) {
  return (
    <button
      type="button"
      className="stat-card interactive-card"
      onClick={onClick}
      title={`View ${title}`}
      aria-label={`View ${title}: ${value} leads`}
    >
      <div className="stat-top">
        <span>{title}</span>

        <div className={`stat-icon ${color}`}>
          <Icon size={19} />
        </div>
      </div>

      <strong className="stat-value">{value}</strong>

      <small className="stat-note">{note}</small>

      <span className="card-action">
        View leads
        <ArrowUpRight size={12} />
      </span>
    </button>
  );
}

// ==========================================
// PRIORITY BAR
// ==========================================

function PriorityBar({
  label,
  value,
  total,
  color,
  onClick
}) {
  return (
    <button
      type="button"
      className="priority-bar interactive-priority"
      onClick={onClick}
      title={`Filter ${label} priority leads`}
      aria-label={`Show ${value} ${label} priority leads`}
    >
      <div>
        <span>{label}</span>
        <strong>{value}</strong>
      </div>

      <div className="bar-track">
        <i
          className={color}
          style={{
            width: `${total ? (value / total) * 100 : 0}%`
          }}
        />
      </div>
    </button>
  );
}

// ==========================================
// EMPTY STATE
// ==========================================

function EmptyState({ loading, onClick }) {
  return (
    <div className="empty-state">

      <Building2 size={30} />

      <strong>
        {loading
          ? "Loading leads..."
          : "No leads found yet"}
      </strong>

      <p>
        Start an AI research run to discover potential clients.
      </p>

      <button
        className="primary-btn"
        onClick={onClick}
      >
        <Sparkles size={16} />
        Discover leads
      </button>

    </div>
  );
}

// ==========================================
// LEAD TABLE
// ==========================================

function LeadTable({ leads, onStatus }) {
  if (!leads.length) return null;

  return (
    <div className="table-scroll">

      <table className="lead-table">

        <thead>
          <tr>
            <th>COMPANY</th>
            <th>TYPE</th>
            <th>PRIORITY</th>
            <th>SCORE</th>
            <th>STATUS</th>
          </tr>
        </thead>

        <tbody>

          {leads.map(lead => {
            const websiteUrl = getWebsiteUrl(lead.website);

            return (
              <tr key={lead.id}>

                <td>
                  <div className="company-cell">

                    <div className="company-avatar">
                      {(lead.company_name || "C")[0]}
                    </div>

                    <div>
                      <strong>{lead.company_name}</strong>

                      {websiteUrl ? (
                        <a
                          className="company-website"
                          href={websiteUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          onClick={event => event.stopPropagation()}
                        >
                          {lead.website}
                          <ArrowUpRight size={12} />
                        </a>
                      ) : (
                        <small>Website unavailable</small>
                      )}
                    </div>

                  </div>
                </td>

                <td>
                  {(lead.company_type || "Prospect").replaceAll("_", " ")}
                </td>

                <td>
                  <span
                    className={`priority ${String(
                      lead.priority || "LOW"
                    ).toLowerCase()}`}
                  >
                    {lead.priority || "N/A"}
                  </span>
                </td>

                <td>
                  <strong>
                    {lead.total_score ?? 0}
                    <small>/100</small>
                  </strong>
                </td>

                <td>
                  <select
                    value={lead.status || "NEW"}
                    onChange={e => onStatus(lead.id, e.target.value)}
                  >
                    <option value="NEW">New</option>
                    <option value="CONTACTED">Contacted</option>
                    <option value="QUALIFIED">Qualified</option>
                    <option value="REJECTED">Rejected</option>
                  </select>
                </td>

              </tr>
            );
          })}

        </tbody>

      </table>

    </div>
  );
}

// ==========================================

// ==========================================
// OUTREACH CENTER
// ==========================================

function OutreachCenterPage({ api, leads, refreshKey }) {
  const [outreach, setOutreach] = useState([]);
  const [deletingItem, setDeletingItem] = useState(null);
  const [selectedLead, setSelectedLead] = useState("");
  const [recipientEmail, setRecipientEmail] = useState("");
  const [purpose, setPurpose] = useState("INITIAL_OUTREACH");
  const [tone, setTone] = useState("PROFESSIONAL");

  const [generated, setGenerated] = useState(null);
  const [editingId, setEditingId] = useState(null);

  const [subject, setSubject] = useState("");
  const [emailBody, setEmailBody] = useState("");

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [refreshingHistory, setRefreshingHistory] = useState(false);
  const [sendingId, setSendingId] = useState(null);

  // IN-APP EMAIL CONFIRMATION
  const [confirmingItem, setConfirmingItem] = useState(null);

  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  // ------------------------------------------
  // LOAD OUTREACH HISTORY
  // ------------------------------------------

  async function loadOutreach() {
    setRefreshingHistory(true);

    try {
      const data = await api("/api/outreach/");

      setOutreach(
        Array.isArray(data)
          ? data
          : data?.outreach || []
      );

      return true;
    } catch (err) {
      setError(err.message || "Could not load outreach history.");
      return false;
    } finally {
      setRefreshingHistory(false);
    }
  }

  // ------------------------------------------
  // REFRESH WHEN PARENT REFRESH KEY CHANGES
  // ------------------------------------------

  useEffect(() => {
    loadOutreach();
  }, [refreshKey]);

  // ------------------------------------------
  // GENERATE EMAIL
  // ------------------------------------------

  async function generateEmail(e) {
    e.preventDefault();

    if (!selectedLead) {
      setError("Please select a saved lead.");
      return;
    }

    setLoading(true);
    setError("");
    setSuccess("");
    setGenerated(null);
    setEditingId(null);

    try {
      const data = await api("/api/outreach/generate", {
        method: "POST",
        body: JSON.stringify({
          lead_id: Number(selectedLead),
          recipient_email: recipientEmail.trim() || null,
          purpose,
          tone
        })
      });

      setGenerated(data);
      setSubject(data.subject || "");
      setEmailBody(data.email_body || "");

      setRecipientEmail(data.recipient_email || recipientEmail);

      setSuccess("Your personalized email has been generated.");
    } catch (err) {
      setError(err.message || "Email generation failed.");
    } finally {
      setLoading(false);
    }
  }

  // ------------------------------------------
  // SAVE NEW EMAIL DRAFT
  // ------------------------------------------

  async function saveDraft() {
    if (!generated || !subject.trim() || !emailBody.trim()) {
      setError("Subject and email body are required.");
      return;
    }

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      await api("/api/outreach/", {
        method: "POST",
        body: JSON.stringify({
          lead_id: Number(generated.lead_id),
          recipient_email: recipientEmail.trim() || null,
          purpose: generated.purpose,
          tone: generated.tone,
          original_subject: generated.subject,
          original_body: generated.email_body,
          subject: subject.trim(),
          email_body: emailBody.trim()
        })
      });

      setSuccess("Email draft saved successfully.");

      setGenerated(null);
      setSubject("");
      setEmailBody("");

      await loadOutreach();
    } catch (err) {
      setError(err.message || "Could not save email draft.");
    } finally {
      setSaving(false);
    }
  }

  // ------------------------------------------
  // EDIT SAVED DRAFT
  // ------------------------------------------

  function editDraft(item) {
    if (item.status === "SENT") {
      setError("Sent emails cannot be edited.");
      return;
    }

    setEditingId(item.id);
    setGenerated(null);

    setSubject(item.subject || "");
    setEmailBody(item.email_body || "");
    setRecipientEmail(item.recipient_email || "");

    setError("");
    setSuccess("");
  }

  // ------------------------------------------
  // UPDATE EXISTING DRAFT
  // ------------------------------------------

  async function updateDraft() {
    if (!subject.trim() || !emailBody.trim()) {
      setError("Subject and email body are required.");
      return;
    }

    if (!recipientEmail.trim()) {
      setError("Please enter a recipient email address.");
      return;
    }

    setSaving(true);
    setError("");
    setSuccess("");

    try {
      await api(`/api/outreach/${editingId}`, {
        method: "PATCH",
        body: JSON.stringify({
          recipient_email: recipientEmail.trim(),
          subject: subject.trim(),
          email_body: emailBody.trim()
        })
      });

      setSuccess("Draft updated successfully.");

      setEditingId(null);
      setSubject("");
      setEmailBody("");

      await loadOutreach();
    } catch (err) {
      setError(err.message || "Could not update draft.");
    } finally {
      setSaving(false);
    }
  }

  // ------------------------------------------
  // SEND EMAIL THROUGH GMAIL
  // ------------------------------------------

  async function sendOutreachEmail(item) {
    if (!item.recipient_email) {
      setError("Add a recipient email before sending this draft.");
      return false;
    }

    if (!item.subject?.trim() || !item.email_body?.trim()) {
      setError("The email subject and body are required.");
      return false;
    }

    setSendingId(item.id);
    setError("");
    setSuccess("");

    try {
      await api(`/api/outreach/${item.id}/send`, {
        method: "POST"
      });

      await loadOutreach();

      setSuccess(`Email successfully sent to ${item.recipient_email}.`);

      return true;

    } catch (err) {
      setError(err.message || "Email delivery failed.");
      return false;

    } finally {
      setSendingId(null);
    }
  }

  // ------------------------------------------
  // CONFIRM AND SEND EMAIL
  // ------------------------------------------

  async function confirmAndSendEmail() {
    if (!confirmingItem) return;

    const item = confirmingItem;

    const sent = await sendOutreachEmail(item);

    if (sent) {
      setConfirmingItem(null);
    }
  }

  // ------------------------------------------
  // UPDATE OUTREACH STATUS
  // ------------------------------------------

  async function updateOutreachStatus(id, status) {
    setError("");
    setSuccess("");

    try {
      await api(`/api/outreach/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status })
      });

      await loadOutreach();
      setSuccess("Outreach status updated.");
    } catch (err) {
      setError(err.message || "Could not update outreach status.");
    }
  }

  // ------------------------------------------
  // DELETE OUTREACH RECORD
  // ------------------------------------------

  
async function deleteDraft(id) {
  setError("");
  setSuccess("");

  try {
    await api(`/api/outreach/${id}`, {
      method: "DELETE"
    });

    setDeletingItem(null);

    await loadOutreach();

    setSuccess("Outreach record deleted successfully.");
  } catch (err) {
    setError(err.message || "Could not delete outreach record.");
  }
}

  // ------------------------------------------
  // CANCEL EMAIL EDITOR
  // ------------------------------------------

  function cancelEditor() {
    setGenerated(null);
    setEditingId(null);

    setSubject("");
    setEmailBody("");

    setError("");
    setSuccess("");
  }

  // ==========================================
  // OUTREACH CENTER UI
  // ==========================================

  return (
    <div className="outreach-page">

      {/* INTRO */}

      <section className="panel outreach-intro">

        <div className="outreach-intro-icon">
          <Mail size={25} />
        </div>

        <div>
          <h2>AI Outreach Center</h2>

          <p>
            Generate personalized emails using your saved company
            intelligence. Review, edit, save, and send your emails.
          </p>
        </div>

      </section>

      {/* ERROR MESSAGE */}

      {error && (
        <div className="error-message">
          {error}

          <button onClick={() => setError("")}>
            <X size={16} />
          </button>
        </div>
      )}

      {/* SUCCESS MESSAGE */}

      {success && (
        <div className="outreach-success">
          <CircleCheck size={17} />
          {success}
        </div>
      )}

      {/* EMAIL GENERATOR */}

      <section className="panel outreach-generator">

        <div className="panel-heading">

          <div>
            <h3>Generate Personalized Email</h3>

            <p>
              Select a saved lead and configure your outreach message.
            </p>
          </div>

          <Sparkles size={22} />

        </div>

        <form onSubmit={generateEmail}>

          <div className="outreach-form-grid">

            <div className="outreach-field">
              <label>Select saved company *</label>

              <select
                value={selectedLead}
                onChange={e => setSelectedLead(e.target.value)}
                required
              >
                <option value="">Choose a company</option>

                {leads.map(lead => (
                  <option key={lead.id} value={lead.id}>
                    {lead.company_name} · #{lead.id}
                  </option>
                ))}

              </select>
            </div>

            <div className="outreach-field">
              <label>Recipient email</label>

              <input
                type="email"
                placeholder="contact@company.com"
                value={recipientEmail}
                onChange={e => setRecipientEmail(e.target.value)}
              />
            </div>

            <div className="outreach-field">
              <label>Outreach purpose</label>

              <select
                value={purpose}
                onChange={e => setPurpose(e.target.value)}
              >
                <option value="INITIAL_OUTREACH">
                  Initial outreach
                </option>

                <option value="PARTNERSHIP">
                  Partnership proposal
                </option>

                <option value="FOLLOW_UP">
                  Follow-up email
                </option>
              </select>
            </div>

            <div className="outreach-field">
              <label>Email tone</label>

              <select
                value={tone}
                onChange={e => setTone(e.target.value)}
              >
                <option value="PROFESSIONAL">Professional</option>
                <option value="FRIENDLY">Friendly</option>
                <option value="PERSUASIVE">Persuasive</option>
              </select>
            </div>

          </div>

          <button
            className="primary-btn outreach-generate-btn"
            type="submit"
            disabled={loading || !leads.length}
          >
            {loading ? (
              <>
                <RefreshCw size={16} className="ci-spin" />
                Generating email...
              </>
            ) : (
              <>
                <Sparkles size={17} />
                Generate AI Email
              </>
            )}
          </button>

          {!leads.length && (
            <p className="helper-text">
              Save a company as a lead before generating outreach.
            </p>
          )}

        </form>

      </section>

      {/* EMAIL EDITOR */}

      {(generated || editingId !== null) && (
        <section className="panel outreach-editor">

          <div className="panel-heading">

            <div>
              <h3>
                {editingId !== null
                  ? "Edit Saved Draft"
                  : "Review Generated Email"}
              </h3>

              <p>
                Make any necessary changes before saving.
              </p>
            </div>

            <Mail size={22} />

          </div>

          <div className="outreach-field">
            <label>Recipient email *</label>

            <input
              type="email"
              value={recipientEmail}
              onChange={e => setRecipientEmail(e.target.value)}
              placeholder="contact@company.com"
              required
            />
          </div>

          <div className="outreach-field">
            <label>Email subject *</label>

            <input
              value={subject}
              onChange={e => setSubject(e.target.value)}
              maxLength={500}
              required
            />
          </div>

          <div className="outreach-field">
            <label>Email body *</label>

            <textarea
              rows={13}
              value={emailBody}
              onChange={e => setEmailBody(e.target.value)}
              required
            />
          </div>

          <div className="outreach-editor-actions">

            <button
              className="secondary-btn"
              onClick={cancelEditor}
              type="button"
            >
              Cancel
            </button>

            <button
              className="primary-btn"
              onClick={
                editingId !== null
                  ? updateDraft
                  : saveDraft
              }
              disabled={saving}
              type="button"
            >
              {saving ? (
                "Saving..."
              ) : (
                <>
                  <CircleCheck size={16} />
                  {editingId !== null
                    ? "Update Draft"
                    : "Save Draft"}
                </>
              )}
            </button>

          </div>

        </section>
      )}

      {/* OUTREACH HISTORY */}

      <section className="panel outreach-history">

        <div className="panel-heading">

          <div>
            <h3>Outreach History</h3>

            <p>
              Review, send, and manage your saved outreach emails.
            </p>
          </div>

          <button
            className="secondary-btn"
            onClick={loadOutreach}
            disabled={refreshingHistory}
          >
            <RefreshCw
              size={15}
              className={refreshingHistory ? "ci-spin" : ""}
            />

            {refreshingHistory ? "Refreshing..." : "Refresh"}
          </button>

        </div>

        {!outreach.length ? (
          <div className="outreach-empty">

            <Mail size={28} />

            <strong>
              {refreshingHistory
                ? "Loading outreach records..."
                : "No outreach records yet"}
            </strong>

            <p>
              Your saved email drafts will appear here.
            </p>

          </div>
        ) : (

          <div className="outreach-list">

            {outreach.map(item => {

              const isSending = sendingId === item.id;
              const canSend = ["DRAFT", "APPROVED"].includes(item.status);
              const isSent = item.status === "SENT";

              return (
                <article
                  className="outreach-record"
                  key={item.id}
                >

                  {/* RECORD DETAILS */}

                  <div className="outreach-record-main">

                    <div className="outreach-record-icon">
                      <Mail size={19} />
                    </div>

                    <div className="outreach-record-info">

                      <strong>{item.subject}</strong>

                      <span>
                        {leads.find(
                          lead => Number(lead.id) === Number(item.lead_id)
                        )?.company_name || `Lead #${item.lead_id}`}
                      </span>

                      <small>
                        {formatLabel(item.purpose)} · {formatLabel(item.tone)}
                      </small>

                      <small>
                        To: {item.recipient_email || "Recipient not provided"}
                      </small>

                    </div>

                  </div>

                  {/* RECORD ACTIONS */}

                  <div className="outreach-record-actions">

                    <select
                      value={item.status || "DRAFT"}
                      onChange={e =>
                        updateOutreachStatus(item.id, e.target.value)
                      }
                      aria-label={`Status for ${item.subject}`}
                      disabled={isSending}
                    >
                      <option value="DRAFT">Draft</option>
                      <option value="APPROVED">Approved</option>

                      <option value="SENT" disabled>
                        Sent
                      </option>

                      <option value="REPLIED">Replied</option>

                      <option value="FOLLOW_UP_REQUIRED">
                        Follow-up required
                      </option>

                      <option value="NOT_INTERESTED">
                        Not interested
                      </option>
                    </select>

                    {!isSent && (
                      <button
                        className="secondary-btn"
                        onClick={() => editDraft(item)}
                        title="Edit email"
                        disabled={isSending}
                      >
                        Edit
                      </button>
                    )}

                    {canSend && (
                      <button
                        className="primary-btn"
                        onClick={() => {
                          setError("");
                          setSuccess("");
                          setConfirmingItem(item);
                        }}
                        disabled={
                          isSending ||
                          !item.recipient_email
                        }
                        title={
                          !item.recipient_email
                            ? "Add a recipient email before sending"
                            : "Send email through Gmail"
                        }
                      >
                        {isSending ? (
                          <>
                            <RefreshCw
                              size={15}
                              className="ci-spin"
                            />
                            Sending...
                          </>
                        ) : (
                          <>
                            <Mail size={15} />
                            Send Email
                          </>
                        )}
                      </button>
                    )}

                    {isSent && (
                      <span className="outreach-sent-label">
                        <CircleCheck size={15} />
                        Sent
                      </span>
                    )}

                    <button
                      className="outreach-delete-btn"
                      onClick={() => deleteDraft(item.id)}
                      title="Delete email"
                      disabled={isSending}
                    >
                      <X size={17} />
                    </button>

                  </div>

                </article>
              );
            })}

          </div>
        )}

      </section>

      {/* ======================================
          IN-APP EMAIL CONFIRMATION MODAL
      ====================================== */}

      {confirmingItem && (
        <div
          className="email-confirm-overlay"
          onClick={e => {
            if (e.target === e.currentTarget && sendingId === null) {
              setConfirmingItem(null);
            }
          }}
        >
          <div
            className="email-confirm-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="email-confirm-title"
          >

            <div className="email-confirm-icon">
              <Mail size={26} />
            </div>

            <h2 id="email-confirm-title">
              Confirm Email Delivery
            </h2>

            <p className="email-confirm-description">
              Are you sure you want to send this email?
            </p>

            <div className="email-confirm-details">

              <div>
                <span>Recipient</span>
                <strong>
                  {confirmingItem.recipient_email}
                </strong>
              </div>

              <div>
                <span>Subject</span>
                <strong>
                  {confirmingItem.subject}
                </strong>
              </div>

            </div>

            <p className="email-confirm-warning">
              Once sent, this email will be delivered to the recipient.
            </p>

            <div className="email-confirm-actions">

              <button
                className="secondary-btn"
                onClick={() => setConfirmingItem(null)}
                disabled={sendingId !== null}
              >
                Cancel
              </button>

              <button
                className="primary-btn"
                onClick={confirmAndSendEmail}
                disabled={sendingId === confirmingItem.id}
              >
                {sendingId === confirmingItem.id ? (
                  <>
                    <RefreshCw size={15} className="ci-spin" />
                    Sending...
                  </>
                ) : (
                  <>
                    <Mail size={15} />
                    Confirm & Send
                  </>
                )}
              </button>

            </div>

          </div>
        </div>
      )}

    </div>
  );
}

// ==========================================
// SETTINGS PAGE
// ==========================================

const DEFAULT_SETTINGS = {
  workspace_name: "LeadGen AI Workspace",
  admin_name: "",
  admin_email: "",
  target_country: "United States",
  industries: [],
  company_types: [],
  minimum_lead_score: 50,
  research_depth: "STANDARD",
  auto_save_leads: true,
  default_email_tone: "PROFESSIONAL",
  default_email_purpose: "INITIAL_OUTREACH",
  notify_lead_generation: true,
  notify_research_complete: true,
  notify_email_sent: true,
};

function SettingsPage({ api }) {
  const [settings, setSettings] = useState(DEFAULT_SETTINGS);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadSettings() {
      try {
        setLoading(true);
        setLoadError("");

        const data = await api("/api/settings");

        if (!active) return;

        setSettings({
          ...DEFAULT_SETTINGS,
          ...data,
          industries: data.industries || [],
          company_types: data.company_types || [],
        });
      } catch (err) {
        if (!active) return;

        setLoadError(
          err.message || "Could not load settings from the server."
        );
      } finally {
        if (active) setLoading(false);
      }
    }

    loadSettings();

    return () => {
      active = false;
    };
  }, [api]);

  function updateSetting(field, value) {
    setSettings((previous) => ({
      ...previous,
      [field]: value,
    }));

    setMessage("");
    setError("");
  }

  function updateList(field, value) {
    const values = value
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);

    updateSetting(field, values);
  }

  async function handleSave(event) {
    event.preventDefault();

    setSaving(true);
    setMessage("");
    setError("");

    try {
      const payload = {
        ...settings,
        minimum_lead_score: Number(settings.minimum_lead_score),
      };

      const result = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      });

      if (result) {
        setSettings({
          ...DEFAULT_SETTINGS,
          ...result,
          industries: result.industries || [],
          company_types: result.company_types || [],
        });
      }

      setMessage("Your settings have been saved successfully.");
      setLoadError("");
    } catch (err) {
      setError(
        err.message || "Unable to save settings. Please try again."
      );
    } finally {
      setSaving(false);
    }
  }

  function handleReset() {
    const confirmed = window.confirm(
      "Reset all settings to their default values? Remember to save to apply them."
    );

    if (!confirmed) return;

    setSettings({ ...DEFAULT_SETTINGS });
    setMessage("");
    setError("");
  }

  if (loading) {
    return (
      <div className="settings-page">
        <div className="settings-loading">
          <div className="settings-loader"></div>
          <p>Loading workspace settings...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="settings-page">

      {/* PAGE HEADER */}

      <div className="settings-header">
        <div>
          <div className="settings-eyebrow">WORKSPACE CONFIGURATION</div>
          <h1>Settings</h1>
          <p>
            Manage your workspace, lead generation preferences,
            outreach defaults, and notifications.
          </p>
        </div>

        <div className="settings-header-icon">
          <Settings size={25} />
        </div>
      </div>

      {/* SERVER STATUS */}

      {loadError && (
        <div className="settings-alert settings-alert-warning">
          <strong>Settings could not be loaded.</strong>
          <span>{loadError}</span>
          <span>
            You can still edit the default values, but saving requires
            a working backend connection.
          </span>
        </div>
      )}

      {message && (
        <div className="settings-alert settings-alert-success">
          <strong>Success</strong>
          <span>{message}</span>
        </div>
      )}

      {error && (
        <div className="settings-alert settings-alert-error">
          <strong>Unable to save settings</strong>
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleSave}>

        {/* WORKSPACE PROFILE */}

        <section className="panel settings-section">

          <div className="settings-section-heading">
            <div className="settings-section-icon">
              <Building2 size={21} />
            </div>

            <div>
              <h2>Workspace Profile</h2>
              <p>Manage your workspace and administrator information.</p>
            </div>
          </div>

          <div className="settings-fields-grid">

            <div className="settings-field">
              <label>Workspace Name</label>
              <input
                type="text"
                value={settings.workspace_name}
                maxLength={255}
                required
                onChange={(e) =>
                  updateSetting("workspace_name", e.target.value)
                }
                placeholder="Enter workspace name"
              />
            </div>

            <div className="settings-field">
              <label>Administrator Name</label>
              <input
                type="text"
                value={settings.admin_name || ""}
                maxLength={255}
                onChange={(e) =>
                  updateSetting("admin_name", e.target.value)
                }
                placeholder="Enter administrator name"
              />
            </div>

            <div className="settings-field settings-field-full">
              <label>Administrator Email</label>
              <input
                type="email"
                value={settings.admin_email || ""}
                onChange={(e) =>
                  updateSetting("admin_email", e.target.value)
                }
                placeholder="admin@example.com"
              />
              <small>
                Used as the workspace administrator contact.
              </small>
            </div>

          </div>
        </section>

        {/* LEAD GENERATION PREFERENCES */}

        <section className="panel settings-section">

          <div className="settings-section-heading">
            <div className="settings-section-icon">
              <Target size={21} />
            </div>

            <div>
              <h2>Lead Generation Preferences</h2>
              <p>
                Configure the default criteria used when generating leads.
              </p>
            </div>
          </div>

          <div className="settings-fields-grid">

            <div className="settings-field">
              <label>Target Country</label>
              <input
                type="text"
                value={settings.target_country}
                maxLength={100}
                onChange={(e) =>
                  updateSetting("target_country", e.target.value)
                }
                placeholder="United States"
              />
            </div>

            <div className="settings-field">
              <label>Minimum Lead Score</label>

              <div className="settings-score-control">
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={settings.minimum_lead_score}
                  onChange={(e) =>
                    updateSetting(
                      "minimum_lead_score",
                      Number(e.target.value)
                    )
                  }
                />

                <span>{settings.minimum_lead_score}/100</span>
              </div>

              <small>
                Minimum qualification score for preferred leads.
              </small>
            </div>

            <div className="settings-field settings-field-full">
              <label>Target Industries</label>
              <input
                type="text"
                value={(settings.industries || []).join(", ")}
                onChange={(e) =>
                  updateList("industries", e.target.value)
                }
                placeholder="Healthcare Technology, SaaS, FinTech"
              />
              <small>
                Separate multiple industries with commas.
              </small>
            </div>

            <div className="settings-field settings-field-full">
              <label>Company Types</label>
              <input
                type="text"
                value={(settings.company_types || []).join(", ")}
                onChange={(e) =>
                  updateList("company_types", e.target.value)
                }
                placeholder="Healthcare Companies, Software Agencies"
              />
              <small>
                Separate multiple company types with commas.
              </small>
            </div>

            <div className="settings-field">
              <label>Research Depth</label>
              <select
                value={settings.research_depth}
                onChange={(e) =>
                  updateSetting("research_depth", e.target.value)
                }
              >
                <option value="BASIC">Basic</option>
                <option value="STANDARD">Standard</option>
                <option value="DEEP">Deep</option>
              </select>
              <small>
                Controls the default depth of company research.
              </small>
            </div>

            <div className="settings-field settings-field-toggle">
              <div>
                <label>Automatically Save Leads</label>
                <small>
                  Save generated leads automatically to your database.
                </small>
              </div>

              <label className="settings-switch">
                <input
                  type="checkbox"
                  checked={settings.auto_save_leads}
                  onChange={(e) =>
                    updateSetting("auto_save_leads", e.target.checked)
                  }
                />
                <span></span>
              </label>
            </div>

          </div>
        </section>

        {/* EMAIL SETTINGS */}

        <section className="panel settings-section">

          <div className="settings-section-heading">
            <div className="settings-section-icon">
              <Mail size={21} />
            </div>

            <div>
              <h2>Email Settings</h2>
              <p>
                Configure default outreach email behavior and writing style.
              </p>
            </div>
          </div>

          <div className="settings-fields-grid">

            <div className="settings-field">
              <label>Default Email Tone</label>
              <select
                value={settings.default_email_tone}
                onChange={(e) =>
                  updateSetting("default_email_tone", e.target.value)
                }
              >
                <option value="PROFESSIONAL">Professional</option>
                <option value="FRIENDLY">Friendly</option>
                <option value="PERSUASIVE">Persuasive</option>
              </select>
            </div>

            <div className="settings-field">
              <label>Default Email Purpose</label>
              <select
                value={settings.default_email_purpose}
                onChange={(e) =>
                  updateSetting("default_email_purpose", e.target.value)
                }
              >
                <option value="INITIAL_OUTREACH">Initial Outreach</option>
                <option value="FOLLOW_UP">Follow Up</option>
                <option value="PARTNERSHIP">Partnership</option>
              </select>
            </div>

          </div>

          <div className="settings-email-note">
            <Mail size={17} />
            <div>
              <strong>SMTP Configuration</strong>
              <p>
                Email credentials remain managed through your backend
                environment variables. They are never displayed here.
              </p>
            </div>
          </div>

        </section>

        {/* NOTIFICATIONS */}

        <section className="panel settings-section">

          <div className="settings-section-heading">
            <div className="settings-section-icon">
              <Bell size={21} />
            </div>

            <div>
              <h2>Notifications</h2>
              <p>
                Choose which application events should trigger notifications.
              </p>
            </div>
          </div>

          <div className="settings-notification-list">

            <div className="settings-notification-item">
              <div>
                <strong>Lead Generation Updates</strong>
                <p>
                  Receive notifications when lead generation completes.
                </p>
              </div>

              <label className="settings-switch">
                <input
                  type="checkbox"
                  checked={settings.notify_lead_generation}
                  onChange={(e) =>
                    updateSetting(
                      "notify_lead_generation",
                      e.target.checked
                    )
                  }
                />
                <span></span>
              </label>
            </div>

            <div className="settings-notification-item">
              <div>
                <strong>Research Completion</strong>
                <p>
                  Receive updates when company intelligence research finishes.
                </p>
              </div>

              <label className="settings-switch">
                <input
                  type="checkbox"
                  checked={settings.notify_research_complete}
                  onChange={(e) =>
                    updateSetting(
                      "notify_research_complete",
                      e.target.checked
                    )
                  }
                />
                <span></span>
              </label>
            </div>

            <div className="settings-notification-item">
              <div>
                <strong>Email Delivery Updates</strong>
                <p>
                  Receive notifications when an outreach email is sent.
                </p>
              </div>

              <label className="settings-switch">
                <input
                  type="checkbox"
                  checked={settings.notify_email_sent}
                  onChange={(e) =>
                    updateSetting(
                      "notify_email_sent",
                      e.target.checked
                    )
                  }
                />
                <span></span>
              </label>
            </div>

          </div>

        </section>

        {/* ACTIONS */}

        <div className="settings-actions">
          <button
            type="button"
            className="secondary-btn"
            onClick={handleReset}
            disabled={saving}
          >
            Reset Defaults
          </button>

          <button
            type="submit"
            className="primary-btn"
            disabled={saving}
          >
            {saving ? "Saving Settings..." : "Save Changes"}
          </button>
        </div>

      </form>

    </div>
  );
}
