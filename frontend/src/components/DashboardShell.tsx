import React, { useEffect, useRef, useState } from "react";
import {
  BarChart3,
  Compass,
  CreditCard,
  FileText,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  PlusCircle,
  Settings,
  Sparkles,
  Users,
} from "lucide-react";
import { api } from "../api";
import { Campaign, CampaignPlan, CheckoutSession, User } from "../types";
import { AccountSettings } from "./AccountSettings";
import { CampaignWizard } from "./CampaignWizard";
import { CheckoutPage } from "./CheckoutPage";
import { CreatorDiscoveryPanel } from "./CreatorDiscoveryPanel";
import { SpendingPlanDashboard } from "./SpendingPlanDashboard";
import { SubscriptionPage } from "./SubscriptionPage";

interface DashboardShellProps {
  user: User;
  onLogout: () => void;
  onUserUpdate: (u: User) => void;
}

type NavTab = "overview" | "create" | "edit" | "campaigns" | "discovery" | "creators" | "insights" | "reports" | "subscription" | "checkout" | "settings" | "plan_detail";

const SIDEBAR_WIDTH_KEY = "sir_sidebar_width";
const SIDEBAR_DEFAULT_WIDTH = 256;
const SIDEBAR_MIN_WIDTH = 180;
const SIDEBAR_MAX_WIDTH = 380;

const clampSidebarWidth = (w: number): number =>
  Math.min(SIDEBAR_MAX_WIDTH, Math.max(SIDEBAR_MIN_WIDTH, Math.round(w)));

const loadSavedSidebarWidth = (): number => {
  try {
    const raw = window.localStorage.getItem(SIDEBAR_WIDTH_KEY);
    if (!raw) return SIDEBAR_DEFAULT_WIDTH;
    const parsed = Number(raw);
    return Number.isFinite(parsed) ? clampSidebarWidth(parsed) : SIDEBAR_DEFAULT_WIDTH;
  } catch {
    return SIDEBAR_DEFAULT_WIDTH;
  }
};

export const DashboardShell: React.FC<DashboardShellProps> = ({ user, onLogout, onUserUpdate }) => {
  const [tab, setTab] = useState<NavTab>("overview");
  const [sidebarWidth, setSidebarWidth] = useState<number>(loadSavedSidebarWidth);
  const [isResizing, setIsResizing] = useState(false);
  const dragStartRef = useRef<{ x: number; width: number } | null>(null);
  const [dash, setDash] = useState<any>(null);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [creators, setCreators] = useState<any[]>([]);
  const [creatorPage, setCreatorPage] = useState(1);
  const [creatorTotal, setCreatorTotal] = useState(0);
  const [creatorTotalPages, setCreatorTotalPages] = useState(1);
  const [domainNote, setDomainNote] = useState<string | null>(null);
  const [domainFilter, setDomainFilter] = useState("All");
  const [searchQ, setSearchQ] = useState("");
  const [activeCampaign, setActiveCampaign] = useState<Campaign | null>(null);
  const [activePlan, setActivePlan] = useState<CampaignPlan | null>(null);
  const [planVersions, setPlanVersions] = useState<any[]>([]);
  const [activeMessages, setActiveMessages] = useState<any[]>([]);
  const [subInfo, setSubInfo] = useState<any>(null);
  const [plansCatalog, setPlansCatalog] = useState<any>(null);
  const [checkoutSession, setCheckoutSession] = useState<CheckoutSession | null>(null);
  const [subMsg, setSubMsg] = useState<string | null>(null);

  const loadDashboard = async () => {
    const [d, c, s, p] = await Promise.all([api.dashboard(), api.listCampaigns(), api.getSubscription(), api.getPlans()]);
    setDash(d);
    setCampaigns(c.campaigns);
    setSubInfo(s);
    setPlansCatalog(p);
  };

  useEffect(() => {
    loadDashboard().catch(() => {});
  }, []);

  useEffect(() => {
    if (tab === "creators") {
      api
        .creators(domainFilter, searchQ, creatorPage, 24)
        .then((r) => {
          setCreators(r.creators);
          setCreatorTotal(r.total);
          setCreatorTotalPages(r.total_pages);
          setDomainNote(r.domain_coverage_note);
        })
        .catch(() => {});
    }
  }, [tab, domainFilter, searchQ, creatorPage]);

  const openCampaignPlan = async (id: number) => {
    const res = await api.getCampaign(id);
    setActiveCampaign(res.campaign);
    setActivePlan(res.latest_plan);
    setPlanVersions(res.plan_versions || []);
    setActiveMessages(res.messages || []);
    setTab("plan_detail");
    loadDashboard().catch(() => {});
  };

  const handleSelectVersion = async (version: number) => {
    if (!activeCampaign) return;
    const res = await api.getPlanVersion(activeCampaign.id, version);
    setActivePlan(res.plan);
  };

  const handleStartCheckout = async (planKey: string) => {
    setSubMsg(null);
    try {
      const co = await api.checkout(planKey);
      setCheckoutSession(co);
      setTab("checkout");
    } catch (err: any) {
      setSubMsg(err.message || "Unable to initiate checkout.");
    }
  };

  const handleCancelSubscription = async () => {
    try {
      const res = await api.cancelSubscription();
      setSubMsg(res.message);
      await loadDashboard();
      onUserUpdate(await api.me());
    } catch (err: any) {
      setSubMsg(err.message || "Cancel failed.");
    }
  };

  const navItems: { id: NavTab; label: string; icon: React.ReactNode }[] = [
    { id: "overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
    { id: "create", label: "Create Campaign", icon: <PlusCircle className="h-4 w-4" /> },
    { id: "campaigns", label: "My Campaigns", icon: <FolderKanban className="h-4 w-4" /> },
    { id: "discovery", label: "Creator Discovery", icon: <Compass className="h-4 w-4" /> },
    { id: "creators", label: "Creator Recommendations", icon: <Users className="h-4 w-4" /> },
    { id: "insights", label: "AI Insights", icon: <BarChart3 className="h-4 w-4" /> },
    { id: "reports", label: "Reports", icon: <FileText className="h-4 w-4" /> },
    { id: "subscription", label: "Subscription", icon: <CreditCard className="h-4 w-4" /> },
    { id: "settings", label: "Settings", icon: <Settings className="h-4 w-4" /> },
  ];

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_WIDTH_KEY, String(sidebarWidth));
    } catch {
      // Ignore storage quota/access errors
    }
  }, [sidebarWidth]);

  useEffect(() => {
    if (!isResizing) return;

    const handleMouseMove = (e: MouseEvent) => {
      if (!dragStartRef.current) return;
      const delta = e.clientX - dragStartRef.current.x;
      setSidebarWidth(clampSidebarWidth(dragStartRef.current.width + delta));
    };

    const handleMouseUp = () => {
      setIsResizing(false);
      dragStartRef.current = null;
    };

    const prevUserSelect = document.body.style.userSelect;
    const prevCursor = document.body.style.cursor;
    document.body.style.userSelect = "none";
    document.body.style.cursor = "col-resize";

    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      document.body.style.userSelect = prevUserSelect;
      document.body.style.cursor = prevCursor;
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [isResizing]);

  const handleResizeStart = (e: React.MouseEvent<HTMLDivElement>) => {
    e.preventDefault();
    dragStartRef.current = { x: e.clientX, width: sidebarWidth };
    setIsResizing(true);
  };

  const handleResizeKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 32 : 16;
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      setSidebarWidth((w) => clampSidebarWidth(w - step));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      setSidebarWidth((w) => clampSidebarWidth(w + step));
    } else if (e.key === "Home") {
      e.preventDefault();
      setSidebarWidth(SIDEBAR_MIN_WIDTH);
    } else if (e.key === "End") {
      e.preventDefault();
      setSidebarWidth(SIDEBAR_MAX_WIDTH);
    }
  };

  const totalDatasetCreators = dash?.dataset_overview?.total_creators;

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-800">
      {/* Sidebar */}
      <aside
        style={{ width: `${sidebarWidth}px` }}
        className="hidden shrink-0 flex-col border-r border-slate-200 bg-white p-5 lg:flex"
      >
        <div className="pb-6">
          <button
            type="button"
            onClick={() => setTab("overview")}
            aria-label="Go to Spend It Right Overview"
            className="flex w-full cursor-pointer items-center gap-2.5 rounded-xl p-1 -m-1 text-left transition hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400/60"
          >
            <div className="coral-gradient flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-white"><Sparkles className="h-5 w-5" /></div>
            <div className="min-w-0">
              <p className="truncate text-sm font-extrabold text-slate-900">SPEND IT RIGHT</p>
              <p className="truncate text-[11px] text-slate-500">{user.role === "evaluator" ? "IITG Evaluator Demo" : `${user.subscription.plan} (${user.subscription.status})`}</p>
            </div>
          </button>
        </div>
        <nav className="flex-1 space-y-1">
          {navItems.map((n) => (
            <button
              key={n.id}
              onClick={() => setTab(n.id)}
              className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-left text-sm font-semibold transition ${tab === n.id || (tab === "edit" && n.id === "create") || (tab === "checkout" && n.id === "subscription") ? "bg-rose-50 text-rose-600" : "text-slate-600 hover:bg-slate-50"}`}
            >
              <span className="shrink-0">{n.icon}</span>
              <span className="leading-snug">{n.label}</span>
            </button>
          ))}
        </nav>
        <button onClick={onLogout} className="mt-4 flex items-center gap-2 rounded-xl border border-slate-200 px-3.5 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50">
          <LogOut className="h-4 w-4" /> Sign Out
        </button>
      </aside>

      {/* Draggable Sidebar Divider (desktop lg+) */}
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label="Resize sidebar"
        aria-valuemin={SIDEBAR_MIN_WIDTH}
        aria-valuemax={SIDEBAR_MAX_WIDTH}
        aria-valuenow={sidebarWidth}
        tabIndex={0}
        title="Drag to resize sidebar (or use Left/Right arrow keys)"
        onMouseDown={handleResizeStart}
        onKeyDown={handleResizeKeyDown}
        className={`hidden w-1.5 shrink-0 cursor-col-resize select-none transition-colors lg:block ${
          isResizing
            ? "bg-rose-300/80"
            : "bg-transparent hover:bg-rose-200/70 focus-visible:bg-rose-300/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400/50"
        }`}
      />

      {/* Main Content */}
      <main className="min-w-0 flex-1 p-6 lg:p-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3 lg:hidden">
          <button
            type="button"
            onClick={() => setTab("overview")}
            aria-label="Go to Spend It Right Overview"
            className="cursor-pointer rounded-lg px-1 py-0.5 font-extrabold text-slate-900 transition hover:bg-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400/60"
          >
            SPEND IT RIGHT
          </button>
          <div className="flex flex-wrap gap-2">
            {navItems.slice(0, 5).map((n) => (
              <button key={n.id} onClick={() => setTab(n.id)} className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold">{n.label}</button>
            ))}
            <button onClick={() => setTab("subscription")} className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold">Billing</button>
            <button onClick={() => setTab("settings")} className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-semibold">Settings</button>
          </div>
        </div>

        {tab === "overview" && (
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h1 className="text-2xl font-bold text-slate-900">Welcome, {user.name}</h1>
                <p className="text-sm text-slate-500">Evidence-based creator investment workspace</p>
              </div>
              <button onClick={() => setTab("create")} className="coral-gradient inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white shadow-sm">
                <PlusCircle className="h-4 w-4" /> New Campaign
              </button>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="card-hover rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <p className="text-xs text-slate-500">Verified Creators</p>
                <p className="mt-1 text-2xl font-extrabold text-slate-900">{totalDatasetCreators ?? "—"}</p>
              </div>
              <div className="card-hover rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <p className="text-xs text-slate-500">Verified Videos</p>
                <p className="mt-1 text-2xl font-extrabold text-slate-900">{dash?.dataset_overview?.total_videos?.toLocaleString("en-IN") ?? "—"}</p>
              </div>
              <div className="card-hover rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <p className="text-xs text-slate-500">Your Campaigns</p>
                <p className="mt-1 text-2xl font-extrabold text-rose-600">{dash?.campaigns_count ?? campaigns.length}</p>
              </div>
              <div className="card-hover rounded-2xl border border-cyan-100 bg-cyan-50/50 p-5 shadow-sm">
                <p className="text-xs text-cyan-800">AI Usage</p>
                <p className="mt-1 text-2xl font-extrabold text-cyan-950">{dash?.subscription?.ai_ops_used ?? 0} / {dash?.subscription?.ai_ops_limit ?? 15}</p>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-bold text-slate-900">Recent Campaigns</h2>
              {campaigns.length === 0 ? (
                <p className="mt-3 text-sm text-slate-500">No campaigns yet. Click "New Campaign" to run the 3-agent Planner.</p>
              ) : (
                <div className="mt-3 space-y-2.5">
                  {campaigns.slice(0, 5).map((c) => (
                    <div key={c.id} className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50 px-4 py-3 text-sm">
                      <div>
                        <p className="font-bold text-slate-900">{c.campaign_name}</p>
                        <p className="text-xs text-slate-500">{c.domain} • ₹{c.budget_inr.toLocaleString("en-IN")} • {c.status}</p>
                      </div>
                      <button onClick={() => openCampaignPlan(c.id)} className="rounded-xl bg-white px-3.5 py-1.5 text-xs font-semibold text-rose-600 shadow-sm hover:bg-rose-50">
                        Open Plan
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {tab === "create" && (
          <CampaignWizard totalDatasetCreators={totalDatasetCreators} onPlanGenerated={(id) => openCampaignPlan(id)} />
        )}

        {tab === "edit" && activeCampaign && (
          <CampaignWizard
            editingCampaign={activeCampaign}
            totalDatasetCreators={totalDatasetCreators}
            onPlanGenerated={(id) => openCampaignPlan(id)}
            onSavedWithoutRegen={(id) => openCampaignPlan(id)}
            onCancelEdit={() => setTab("plan_detail")}
          />
        )}

        {tab === "plan_detail" && activeCampaign && activePlan && (
          <SpendingPlanDashboard
            campaign={activeCampaign}
            plan={activePlan}
            planVersions={planVersions}
            initialMessages={activeMessages}
            onRefresh={() => openCampaignPlan(activeCampaign.id)}
            onSelectVersion={handleSelectVersion}
            onEditCampaign={() => setTab("edit")}
          />
        )}

        {(tab === "campaigns" || tab === "reports") && (
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-lg font-bold text-slate-900">{tab === "reports" ? "Campaign Reports" : "My Campaigns"}</h2>
            <div className="mt-4 space-y-3">
              {campaigns.map((c) => (
                <div key={c.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-100 bg-slate-50 p-4 text-sm">
                  <div>
                    <p className="font-bold text-slate-900">{c.campaign_name}</p>
                    <p className="text-xs text-slate-500">{c.objective} • {c.domain} • ₹{c.budget_inr.toLocaleString("en-IN")} • Status: {c.status}</p>
                  </div>
                  <div className="flex gap-2">
                    <button onClick={() => { setActiveCampaign(c); setTab("edit"); }} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700">Edit</button>
                    <button onClick={() => openCampaignPlan(c.id)} className="coral-gradient rounded-xl px-4 py-2 text-xs font-semibold text-white">View Plan</button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {tab === "discovery" && <CreatorDiscoveryPanel />}

        {tab === "creators" && (
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-slate-900">Verified YouTube Creator Directory</h2>
                <p className="text-xs text-slate-500">Showing {creators.length} of {creatorTotal} eligible creators (server-side paginated, no artificial 300 cap).</p>
              </div>
              <div className="flex gap-2">
                <input value={searchQ} onChange={(e) => { setSearchQ(e.target.value); setCreatorPage(1); }} placeholder="Search creator..." className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs" />
                <select value={domainFilter} onChange={(e) => { setDomainFilter(e.target.value); setCreatorPage(1); }} className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs">
                  {["All", "Gaming", "Technology", "Finance", "Education", "Fashion", "Fitness", "Food", "Travel", "Entertainment", "Beauty", "Lifestyle", "Sports", "News"].map((d) => <option key={d}>{d}</option>)}
                </select>
              </div>
            </div>
            {domainNote && <div className="mt-3 rounded-xl bg-amber-50 p-3 text-xs text-amber-800">{domainNote}</div>}
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {creators.map((c) => (
                <div key={c.channel_id} className="card-hover rounded-xl border border-slate-100 bg-slate-50 p-4 text-xs">
                  <p className="font-bold text-slate-900">{c.creator_name}</p>
                  <p className="text-slate-500">{c.domain} • {c.subscribers.toLocaleString("en-IN")} subs • Median {Math.round(c.median_views || 0).toLocaleString("en-IN")} views</p>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <span className="rounded bg-white px-2 py-0.5 font-semibold text-rose-600">Bench ₹{c.benchmark_price_inr.toLocaleString("en-IN")}</span>
                    <span className="rounded bg-cyan-50 px-2 py-0.5 font-semibold text-cyan-800">Est. ₹{c.estimated_price_inr.toLocaleString("en-IN")}</span>
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-5 flex items-center justify-between text-xs text-slate-600">
              <span>Page {creatorPage} of {creatorTotalPages}</span>
              <div className="flex gap-2">
                <button disabled={creatorPage <= 1} onClick={() => setCreatorPage((p) => p - 1)} className="rounded-lg border border-slate-200 px-3 py-1 disabled:opacity-40">Previous</button>
                <button disabled={creatorPage >= creatorTotalPages} onClick={() => setCreatorPage((p) => p + 1)} className="rounded-lg border border-slate-200 px-3 py-1 disabled:opacity-40">Next</button>
              </div>
            </div>
          </div>
        )}

        {tab === "insights" && (
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-lg font-bold text-slate-900">AI System & LLM Usage Insights</h2>
            <p className="mt-1 text-xs text-slate-500">Default LLM: {dash?.dataset_overview?.llm_default_provider} ({dash?.dataset_overview?.gemini_model})</p>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead><tr className="border-b text-slate-500"><th className="py-2">Operation</th><th>Provider/Model</th><th>Tokens</th><th>Planner (ms)</th><th>Total (ms)</th></tr></thead>
                <tbody>
                  {(dash?.recent_usage || []).map((u: any, i: number) => (
                    <tr key={i} className="border-b border-slate-100">
                      <td className="py-2 font-semibold">{u.operation}</td><td>{u.provider}/{u.model}</td><td>{u.total_tokens ?? "—"}</td><td>{u.planner_time_ms}</td><td>{u.total_time_ms}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {tab === "subscription" && (
          <SubscriptionPage
            subInfo={subInfo}
            plansCatalog={plansCatalog}
            onStartCheckout={handleStartCheckout}
            onCancelSubscription={handleCancelSubscription}
            msg={subMsg}
          />
        )}

        {tab === "checkout" && checkoutSession && (
          <CheckoutPage
            session={checkoutSession}
            currentPlan={subInfo?.subscription?.plan || "trial"}
            onBack={() => { setTab("subscription"); loadDashboard().catch(() => {}); }}
            onCompleted={async (m) => { setSubMsg(m); await loadDashboard(); onUserUpdate(await api.me()); }}
          />
        )}

        {tab === "settings" && (
          <AccountSettings user={user} onUserUpdate={onUserUpdate} onLogout={onLogout} />
        )}
      </main>
    </div>
  );
};
