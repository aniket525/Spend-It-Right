import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  History,
  Info,
  Loader2,
  RefreshCw,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { Bar, BarChart, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { Campaign, CampaignPlan, NicheEvidence } from "../types";
import { MarkdownMessage } from "./MarkdownMessage";

interface SpendingPlanDashboardProps {
  campaign: Campaign;
  plan: CampaignPlan;
  planVersions?: { version: number; total_budget: number; total_expenditure: number; approval_status: string; created_at: string }[];
  initialMessages?: { id: number; role: string; content: string; created_at?: string }[];
  onRefresh: () => void;
  onSelectVersion?: (version: number) => void;
  onEditCampaign: () => void;
}

const CHART_COLORS = ["#FF6B6B", "#06B6D4", "#FB7185", "#0EA5E9", "#F59E0B", "#10B981", "#8B5CF6", "#EC4899"];

const RELIABILITY_META: Record<string, { label: string; className: string; hint: string }> = {
  full_history: {
    label: "Full History",
    className: "bg-cyan-50 text-cyan-800 border border-cyan-200",
    hint: "At least 10 eligible historical videos (>=7 days prior). Uses the full-history prediction model. Still an estimate, not a guarantee.",
  },
  moderate_cold_start: {
    label: "Moderate History",
    className: "bg-amber-50 text-amber-800 border border-amber-200",
    hint: "6–9 eligible historical videos. Uses a conservative shrunk fallback with wider uncertainty intervals.",
  },
  high_uncertainty_cold_start: {
    label: "Limited History",
    className: "bg-rose-50 text-rose-700 border border-rose-200",
    hint: "1–5 eligible historical videos. High uncertainty — uses a compact fallback model with conservative intervals.",
  },
  no_history_baseline: {
    label: "No History (Baseline)",
    className: "bg-slate-100 text-slate-700 border border-slate-200",
    hint: "No eligible historical videos available. Falls back to the neutral zero-history baseline.",
  },
  legacy_v1: {
    label: "Legacy v1",
    className: "bg-slate-100 text-slate-600 border border-slate-200",
    hint: "Produced by the legacy Influencer Intel v1 model.",
  },
  baseline: {
    label: "Baseline",
    className: "bg-slate-100 text-slate-600 border border-slate-200",
    hint: "Influencer Intel was disabled; uses usual median views baseline.",
  },
};

const MODEL_LABELS: Record<string, string> = {
  frozen_v2_full_history: "Influencer Intel v2 (Full History)",
  F2_v2_shrunk_0p5_EB_PI: "Cold-Start Fallback F2 (Shrunk v2)",
  F3_compact_ridge_EB_PI: "Cold-Start Fallback F3 (Compact Ridge)",
  baseline_zero_history: "Zero-History Baseline",
  influencer_intel_v1: "Influencer Intel v1 (Legacy)",
  disabled_usual_baseline: "Usual Median Views Baseline",
};

const DURATION_SOURCE_LABELS: Record<string, { label: string; hint: string }> = {
  campaign_requested: {
    label: "Campaign requested",
    hint: "Video duration was explicitly specified by the campaign brief.",
  },
  creator_historical_median: {
    label: "Creator historical median",
    hint: "No campaign duration provided; used the median duration of the creator's eligible past videos.",
  },
  unavailable: {
    label: "Unavailable",
    hint: "Neither campaign nor historical video duration was available; handled safely without assuming 300s.",
  },
};

const isFiniteNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

type RelevanceBadgeKey = "strict" | "broad" | "secondary" | "rejected";

const RELEVANCE_BADGE_META: Record<RelevanceBadgeKey, { label: string; className: string }> = {
  strict: {
    label: "Strict Niche Match",
    className: "bg-emerald-50 text-emerald-700 border border-emerald-200",
  },
  broad: {
    label: "Broad Domain Match",
    className: "bg-amber-50 text-amber-800 border border-amber-200",
  },
  secondary: {
    label: "Secondary Match",
    className: "bg-sky-50 text-sky-800 border border-sky-200",
  },
  rejected: {
    label: "Rejected",
    className: "bg-rose-50 text-rose-700 border border-rose-200",
  },
};

const NICHE_TIER_LABELS: Record<string, string> = {
  dedicated_ev: "Dedicated EV",
  automotive_reviewer: "Automotive Reviewer",
  ev_battery_specialist: "EV Battery Specialist",
  tech_with_ev_coverage: "Tech with EV Coverage",
  validated_niche_match: "Validated Niche Match",
  weak_niche_match: "Weak Niche Match",
  secondary_finance_news_policy: "Secondary (Finance / News / Policy)",
  excluded_non_ev: "Excluded (Non-EV)",
  excluded_unrelated: "Excluded (Unrelated)",
};

function classifyRelevanceBadge(
  isSelectedOrEligible: boolean,
  evidence?: NicheEvidence | null,
  reasonText?: string | null,
  matchTypes?: string[]
): RelevanceBadgeKey {
  const tier = evidence?.niche_tier?.toLowerCase() || "";
  const reason = (evidence?.classification_reason || evidence?.reason || reasonText || "").toLowerCase();

  if (tier === "secondary_finance_news_policy" || reason.includes("secondary pr/policy") || reason.includes("finance-news-policy")) {
    return "secondary";
  }
  if (
    tier === "dedicated_ev" ||
    tier === "automotive_reviewer" ||
    tier === "ev_battery_specialist" ||
    tier === "validated_niche_match"
  ) {
    return evidence?.matched === false ? "rejected" : "strict";
  }
  if (tier === "tech_with_ev_coverage" || tier === "weak_niche_match") {
    return "broad";
  }
  if (!isSelectedOrEligible || tier === "excluded_non_ev" || tier === "excluded_unrelated" || evidence?.matched === false) {
    return "rejected";
  }
  if (matchTypes && matchTypes.some((t) => t.toLowerCase().includes("strict") || t.toLowerCase().includes("niche"))) {
    return "strict";
  }
  return "broad";
}

interface RelevanceEvidenceItem {
  key: string;
  creator_name: string;
  primary_domain: string;
  is_eligible: boolean;
  badge: RelevanceBadgeKey;
  niche_tier_label: string;
  relevance_score: number | null;
  relevant_video_count: number | null;
  videos_checked: number | null;
  relevant_video_titles: string[];
  classification_reason: string;
}

export const SpendingPlanDashboard: React.FC<SpendingPlanDashboardProps> = ({
  campaign,
  plan,
  planVersions = [],
  initialMessages = [],
  onRefresh,
  onSelectVersion,
  onEditCampaign,
}) => {
  const [messages, setMessages] = useState<{ role: string; content: string; created_at?: string }[]>(
    initialMessages.length ? initialMessages : [{ role: "assistant", content: plan.explanation, created_at: plan.created_at }]
  );
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const chatEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setMessages(initialMessages.length ? initialMessages : [{ role: "assistant", content: plan.explanation, created_at: plan.created_at }]);
  }, [plan.id]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, chatLoading]);

  const chartData = plan.selected_creators.map((c) => ({
    name: c.creator_name.length > 16 ? c.creator_name.slice(0, 15) + "…" : c.creator_name,
    allocation: c.total_cost,
    share: Math.round((c.total_cost / plan.total_budget) * 1000) / 10,
  }));

  const handleFollowUp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatInput.trim() || chatLoading) return;
    const msg = chatInput.trim();
    setChatInput("");
    setMessages((prev) => [...prev, { role: "user", content: msg, created_at: new Date().toISOString() }]);
    setChatLoading(true);
    setError(null);
    try {
      const res = await api.followUp(campaign.id, msg);
      setMessages((prev) => [...prev, { role: "assistant", content: res.response, created_at: new Date().toISOString() }]);
      if (res.plan) onRefresh();
    } catch (err: any) {
      setError(err.message || "Follow-up request failed.");
    } finally {
      setChatLoading(false);
    }
  };

  const handleApprove = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.approvePlan(campaign.id);
      setActionMsg(res.note);
      onRefresh();
    } catch (err: any) {
      setError(err.message || "Approval failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleRegenerate = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.generatePlan(campaign.id);
      setActionMsg("Plan regenerated as a new version; prior versions remain preserved.");
      onRefresh();
    } catch (err: any) {
      setError(err.message || "Regeneration failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleDownload = async () => {
    try {
      const md = await api.getReportMarkdown(campaign.id);
      const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `spend-it-right-campaign-${campaign.id}-v${plan.version}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setError(err.message || "Download failed.");
    }
  };

  return (
    <div className="space-y-6">
      {error && <div className="rounded-xl bg-rose-50 p-3.5 text-sm font-medium text-rose-700">{error}</div>}
      {actionMsg && <div className="rounded-xl bg-cyan-50 p-3.5 text-sm font-medium text-cyan-800">{actionMsg}</div>}
      {campaign.needs_recalculation && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
          <span><strong>Campaign updated:</strong> Key allocation inputs changed. Regenerate the plan to create a new version without overwriting approved history.</span>
          <button disabled={busy} onClick={handleRegenerate} className="coral-gradient rounded-lg px-3.5 py-1.5 font-semibold text-white">Regenerate Now</button>
        </div>
      )}
      {plan.agent_insights?.domain_coverage_note && (
        <div className="rounded-xl border border-cyan-200 bg-cyan-50/70 p-3.5 text-xs text-cyan-900">{plan.agent_insights.domain_coverage_note}</div>
      )}
      {(() => {
        const avail = (plan.summary_metrics as any)?.creator_availability_recommendation;
        if (!avail || avail.status === "sufficient") return null;
        return (
          <div className={`rounded-2xl border p-5 text-sm shadow-sm ${avail.status === "none_available" ? "border-rose-200 bg-rose-50/70 text-rose-900" : "border-amber-200 bg-amber-50/70 text-amber-950"}`}>
            <h3 className="font-bold">Creator Availability Recommendation</h3>
            <div className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
              <div className="rounded-lg bg-white/80 px-3 py-2"><span className="text-slate-500">Requested</span><p className="text-base font-bold">{avail.requested_creators}</p></div>
              <div className="rounded-lg bg-white/80 px-3 py-2"><span className="text-slate-500">Verified Eligible</span><p className="text-base font-bold">{avail.eligible_count}</p></div>
              <div className="rounded-lg bg-white/80 px-3 py-2"><span className="text-slate-500">Recommended</span><p className="text-base font-bold">{avail.recommended_creators}</p></div>
              <div className="rounded-lg bg-white/80 px-3 py-2"><span className="text-slate-500">Shortage</span><p className="text-base font-bold">{avail.shortage}</p></div>
            </div>
            <p className="mt-3 text-xs leading-relaxed">{avail.explanation}</p>
            <div className="mt-3 flex flex-wrap gap-2">
              {avail.status === "insufficient" && avail.recommended_creators >= 4 && (
                <button
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    setError(null);
                    try {
                      await api.acceptRecommendedCreators(campaign.id);
                      setActionMsg(`Accepted recommended target (${avail.recommended_creators} creators). Original requested target (${avail.requested_creators}) preserved in history.`);
                      onRefresh();
                    } catch (err: any) {
                      setError(err.message || "Failed to accept recommendation.");
                    } finally {
                      setBusy(false);
                    }
                  }}
                  className="coral-gradient rounded-lg px-4 py-1.5 text-xs font-semibold text-white disabled:opacity-60"
                >
                  Accept Recommendation ({avail.recommended_creators} Creators)
                </button>
              )}
              <button
                onClick={onEditCampaign}
                className="rounded-lg border border-slate-300 bg-white px-4 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Revise Target
              </button>
            </div>
          </div>
        );
      })()}

      {/* Top Header & Approval Bar */}
      <div className="flex flex-col justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:flex-row lg:items-center">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-2xl font-bold text-slate-900">{campaign.campaign_name}</h2>
            <span className={`rounded-full px-3 py-1 text-xs font-bold ${plan.approval_status === "approved" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
              {plan.approval_status === "approved" ? "Human Approved" : "Pending Human Approval"}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Plan v{plan.version} • Objective: {campaign.objective} • Domain: {campaign.domain} • LLM: {plan.llm_usage.provider}/{plan.llm_usage.model}
            {plan.llm_usage.fallback_used ? " (fallback)" : ""} • Planner time: {plan.timings.planner_time_ms} ms
          </p>
          {planVersions.length > 1 && onSelectVersion && (
            <div className="mt-2 flex items-center gap-2 text-xs text-slate-500">
              <History className="h-3.5 w-3.5" /> Versions:
              {planVersions.map((pv) => (
                <button
                  key={pv.version}
                  onClick={() => onSelectVersion(pv.version)}
                  className={`rounded-md px-2 py-0.5 font-semibold ${pv.version === plan.version ? "bg-rose-100 text-rose-700" : "bg-slate-100 text-slate-600 hover:bg-slate-200"}`}
                >
                  v{pv.version}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            disabled={busy || plan.approval_status === "approved" || !plan.feasible}
            onClick={handleApprove}
            className="coral-gradient inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold text-white disabled:opacity-50"
          >
            <CheckCircle2 className="h-4 w-4" /> {plan.approval_status === "approved" ? "Approved" : "Approve Plan"}
          </button>
          <button onClick={onEditCampaign} className="rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
            Edit Campaign
          </button>
          <button disabled={busy} onClick={handleRegenerate} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
            <RefreshCw className="h-3.5 w-3.5" /> Regenerate
          </button>
          <button onClick={handleDownload} className="inline-flex items-center gap-1.5 rounded-xl border border-cyan-200 bg-cyan-50 px-4 py-2 text-xs font-semibold text-cyan-800 hover:bg-cyan-100">
            <Download className="h-3.5 w-3.5" /> Download Report
          </button>
        </div>
      </div>

      {/* Top KPI Summary */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <p className="text-xs font-medium text-slate-500">Allocated / Total Budget</p>
          <p className="mt-1 text-2xl font-extrabold text-slate-900">₹{plan.total_expenditure.toLocaleString("en-IN")}</p>
          <p className="mt-1 text-xs text-slate-500">of ₹{plan.total_budget.toLocaleString("en-IN")} (Remaining: ₹{plan.remaining_budget.toLocaleString("en-IN")})</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <p className="text-xs font-medium text-slate-500">Creators & Planned Posts</p>
          <p className="mt-1 text-2xl font-extrabold text-slate-900">{plan.summary_metrics.selected_count} Creators</p>
          <p className="mt-1 text-xs text-slate-500">{plan.summary_metrics.total_posts} total YouTube posts</p>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <p className="text-xs font-medium text-slate-500">Expected Performance (Not Guaranteed)</p>
          <p className="mt-1 text-2xl font-extrabold text-rose-600">{Math.round(plan.summary_metrics.total_expected_views).toLocaleString("en-IN")}</p>
          <p className="mt-1 text-xs text-slate-500">Predicted total views</p>
        </div>
        <div className="rounded-2xl border border-cyan-100 bg-cyan-50/50 p-5 shadow-sm">
          <p className="text-xs font-medium text-cyan-800">80% Prediction Range (Low–High)</p>
          <p className="mt-1 text-lg font-extrabold text-cyan-950">
            {Math.round(plan.summary_metrics.total_low_80_views).toLocaleString("en-IN")} – {Math.round(plan.summary_metrics.total_high_80_views).toLocaleString("en-IN")}
          </p>
          <p className="mt-1 text-xs text-cyan-800">Uncertainty-calibrated interval</p>
        </div>
      </div>

      {/* Budget Allocation Chart + Interactive AI Assistant */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-6">
          <h3 className="text-base font-bold text-slate-900">Creator-Wise Budget Allocation (INR)</h3>
          <p className="text-xs text-slate-500">Strictly enforces ≤35% single-creator concentration and challenge rate card.</p>
          <div className="mt-4 h-72 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 10, right: 16, left: 10, bottom: 25 }}>
                <XAxis dataKey="name" tick={{ fontSize: 11 }} angle={-15} textAnchor="end" height={55} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(val: any, _n: any, props: any) => [`₹${Number(val).toLocaleString("en-IN")} (${props.payload.share}%)`, "Allocation"]} />
                <Bar dataKey="allocation" radius={[8, 8, 0, 0]}>
                  {chartData.map((_entry, i) => <Cell key={i} fill={CHART_COLORS[i % CHART_COLORS.length]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Interactive AI Assistant with Sanitized Markdown Rendering */}
        <div className="flex flex-col rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-6">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-3">
            <Sparkles className="h-4 w-4 text-rose-500" />
            <h3 className="text-base font-bold text-slate-900">Interactive AI Assistant</h3>
          </div>
          <div className="mt-3 flex-1 space-y-2.5 overflow-y-auto pr-1" style={{ maxHeight: "300px" }}>
            {messages.map((m, idx) => (
              <div key={idx} className={`rounded-xl p-3 ${m.role === "user" ? "ml-10 bg-rose-50 text-slate-900" : "mr-2 border border-slate-100 bg-slate-50"}`}>
                <div className="mb-1 flex items-center justify-between text-[10px] font-bold uppercase text-slate-400">
                  <span>{m.role === "user" ? "You" : "Spend It Right AI"}</span>
                  {m.created_at && <span className="font-normal">{new Date(m.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>}
                </div>
                {m.role === "user" ? (
                  <p className="text-xs text-slate-800">{m.content}</p>
                ) : (
                  <MarkdownMessage content={m.content} />
                )}
              </div>
            ))}
            {chatLoading && (
              <div className="mr-8 flex items-center gap-2 rounded-xl bg-slate-50 p-3 text-xs text-slate-500">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-rose-500" /> Recalculating with agents & Planner...
              </div>
            )}
            <div ref={chatEndRef} />
          </div>
          <form onSubmit={handleFollowUp} className="mt-3 flex gap-2 border-t border-slate-100 pt-3">
            <input
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              placeholder='Try: "Increase budget to ₹12 lakh" or "Remove low trust"'
              className="flex-1 rounded-xl border border-slate-200 px-3 py-2 text-xs outline-none focus:border-rose-400"
            />
            <button disabled={chatLoading} type="submit" className="coral-gradient rounded-xl px-3.5 py-2 text-white disabled:opacity-50">
              <Send className="h-4 w-4" />
            </button>
          </form>
        </div>
      </div>

      {/* Creator Recommendation Cards with Individual Estimated vs Benchmark Pricing */}
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-lg font-bold text-slate-900">Selected Creator Recommendations ({plan.selected_creators.length})</h3>
          <span className="text-[11px] text-slate-500">Official IITG challenge benchmark used in MILP; individual commercial estimates shown separately.</span>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          {plan.selected_creators.map((c) => (
            <div key={c.channel_id} className="card-hover rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <a
                    href={`https://www.youtube.com/channel/${c.channel_id}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 text-base font-bold text-slate-900 hover:text-rose-500"
                  >
                    {c.creator_name} <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                  </a>
                  <p className="text-xs text-slate-500">{c.domain} • {c.subscribers.toLocaleString("en-IN")} subscribers • {c.rate_card_band}</p>
                </div>
                <span className={`shrink-0 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-bold ${c.trust_score >= 70 ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
                  Trust {c.trust_score.toFixed(0)}/100
                </span>
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2.5 rounded-xl bg-slate-50 p-3 text-xs xl:grid-cols-4">
                <div><span className="text-slate-500">Total Alloc</span><p className="font-bold text-slate-900">₹{c.total_cost.toLocaleString("en-IN")}</p></div>
                <div><span className="text-slate-500">Posts × Bench</span><p className="font-bold text-slate-900">{c.posts_bought} × ₹{c.price_per_post.toLocaleString("en-IN")}</p></div>
                <div>
                  <span className="text-cyan-700">Est. Commercial</span>
                  <p className="font-bold text-cyan-900">₹{(c.estimated_price_inr ?? c.price_per_post).toLocaleString("en-IN")}</p>
                </div>
                <div><span className="text-slate-500">Trend Boost</span><p className="font-bold text-rose-600">{c.trend_boost}x</p></div>
              </div>

              <div className="mt-3 space-y-1 text-xs text-slate-600">
                <p>
                  <strong className="text-slate-800">Expected Views/Post:</strong>{" "}
                  {isFiniteNumber(c.expected_views) ? Math.round(c.expected_views).toLocaleString("en-IN") : "Unavailable"}{" "}
                  {isFiniteNumber(c.low_80_views) && isFiniteNumber(c.high_80_views) && (
                    <>(80% range: {Math.round(c.low_80_views).toLocaleString("en-IN")} – {Math.round(c.high_80_views).toLocaleString("en-IN")})</>
                  )}
                </p>
                {c.pricing_explanation && (
                  <p className="text-[11px] text-slate-500">
                    <strong>Pricing ({c.pricing_confidence || "medium"} conf.):</strong> {c.pricing_explanation}
                  </p>
                )}
              </div>

              {(c.model_used || c.reliability_tier || isFiniteNumber(c.eligible_previous_post_count) || c.duration_source || isFiniteNumber(c.predicted_result)) && (() => {
                const tierMeta = c.reliability_tier ? RELIABILITY_META[c.reliability_tier] : undefined;
                const durMeta = c.duration_source ? DURATION_SOURCE_LABELS[c.duration_source] : undefined;
                const modelLabel = c.model_used ? (MODEL_LABELS[c.model_used] || c.model_used) : "Not provided";
                const lowHistory = isFiniteNumber(c.eligible_previous_post_count) && c.eligible_previous_post_count < 10;
                return (
                  <div className="mt-3 rounded-xl border border-slate-100 bg-slate-50/80 p-3 text-[11px] text-slate-600">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1 font-semibold text-slate-800">
                        <Info className="h-3.5 w-3.5 text-cyan-600" />
                        Prediction Details
                      </span>
                      {c.reliability_tier && (
                        <span
                          title={tierMeta?.hint || "Reliability tier reported by the backend."}
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${tierMeta?.className || "bg-slate-100 text-slate-700 border border-slate-200"}`}
                        >
                          {tierMeta?.label || c.reliability_tier}
                        </span>
                      )}
                    </div>
                    <div className="mt-2 grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                      {c.model_used && (
                        <p title={`Backend model ID: ${c.model_used}`}>
                          <span className="text-slate-500">Model:</span>{" "}
                          <span className="font-medium text-slate-800">{modelLabel}</span>
                        </p>
                      )}
                      {isFiniteNumber(c.eligible_previous_post_count) && (
                        <p title="Historical videos published at least 7 days before the prediction date.">
                          <span className="text-slate-500">Eligible history:</span>{" "}
                          <span className={`font-medium ${lowHistory ? "text-amber-700" : "text-slate-800"}`}>
                            {c.eligible_previous_post_count} videos
                          </span>
                        </p>
                      )}
                      {c.duration_source && (
                        <p title={durMeta?.hint || "Source of video duration used for the prediction."}>
                          <span className="text-slate-500">Duration source:</span>{" "}
                          <span className="font-medium text-slate-800">{durMeta?.label || c.duration_source}</span>
                        </p>
                      )}
                      {isFiniteNumber(c.predicted_result) && (
                        <p title="Relative log-ratio forecast ln((views + 1) / (usual views + 1)). 0 means typical performance.">
                          <span className="text-slate-500">Rel. score (log):</span>{" "}
                          <span className="font-medium text-slate-800">
                            {c.predicted_result >= 0 ? "+" : ""}{c.predicted_result.toFixed(3)}
                            {isFiniteNumber(c.low_80) && isFiniteNumber(c.high_80) && (
                              <span className="text-slate-500"> [{c.low_80.toFixed(2)}, {c.high_80.toFixed(2)}]</span>
                            )}
                          </span>
                        </p>
                      )}
                    </div>
                    {c.history_disclosure && (
                      <p className={`mt-2 rounded-lg px-2 py-1 text-[10px] ${lowHistory ? "bg-amber-50 text-amber-800" : "bg-white text-slate-500"}`}>
                        {c.history_disclosure}
                      </p>
                    )}
                    <p className="mt-1.5 text-[10px] text-slate-400">
                      Estimate only — actual views may differ and are not guaranteed.
                    </p>
                  </div>
                );
              })()}
            </div>
          ))}
        </div>
      </div>

      {/* Agent Insights, Disagreements & Rejected Candidates */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <AlertTriangle className="h-4 w-4 text-amber-500" /> Agent Contributions & Disagreements
          </h3>
          <div className="mt-3 space-y-2.5 text-xs text-slate-600">
            <p><strong className="text-slate-800">Trend Scout:</strong> {plan.agent_insights.trend_scout?.eligible_topics_count || 0} eligible topics over a 4-week horizon.</p>
            <p>
              <strong className="text-slate-800">Influencer Intel:</strong> {plan.agent_insights.influencer_intel?.target}
              {typeof plan.agent_insights.influencer_intel?.v2_router_enabled === "boolean" && (
                <span className={`ml-2 inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold ${plan.agent_insights.influencer_intel.v2_router_enabled ? "bg-cyan-50 text-cyan-800" : "bg-slate-100 text-slate-600"}`}>
                  {plan.agent_insights.influencer_intel.v2_router_enabled ? "v2 Router Active" : "v1 Legacy Active"}
                </span>
              )}
            </p>
            {(plan.agent_insights.influencer_intel?.route_counts || plan.summary_metrics.route_counts) && (() => {
              const rc = plan.agent_insights.influencer_intel?.route_counts || plan.summary_metrics.route_counts || {};
              const entries = Object.entries(rc);
              if (!entries.length) return null;
              return (
                <div className="flex flex-wrap gap-1.5 pl-1">
                  {entries.map(([modelId, count]) => (
                    <span
                      key={modelId}
                      title={`Backend model ID: ${modelId}`}
                      className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10px] font-medium text-slate-700"
                    >
                      {MODEL_LABELS[modelId] || modelId}: {count}
                    </span>
                  ))}
                </div>
              );
            })()}
            {(() => {
              const ca = plan.agent_insights.campaign_auditor;
              if (ca && typeof ca.recency_rejected_count === "number") {
                return (
                  <p>
                    <strong className="text-slate-800">Eligibility &amp; Audit Funnel:</strong>{" "}
                    Recency (&lt;3 in 28d): {ca.recency_rejected_count} • History (&lt;10 posts): {ca.history_rejected_count ?? 0} • Topic mismatch: {ca.topic_rejected_count ?? 0} • Campaign Auditor (trust/avoid): {ca.auditor_rejected_count ?? 0} • Final eligible: {ca.final_eligible_count ?? plan.selected_creators.length}.
                  </p>
                );
              }
              return (
                <p>
                  <strong className="text-slate-800">Pre-Filter &amp; Audit:</strong> Excluded {ca?.pre_rejected_count || 0} ineligible or low-trust candidates across eligibility and audit checks.
                </p>
              );
            })()}
            {plan.agent_insights.disagreements_and_resolutions?.map((d, i) => (
              <div key={i} className="rounded-lg bg-amber-50/70 p-2.5 text-amber-900">{d}</div>
            ))}

            {/* Strict Creator Relevance Evidence (current plan version only) */}
            {(() => {
              const seen = new Set<string>();
              const items: RelevanceEvidenceItem[] = [];

              for (const c of plan.selected_creators) {
                const key = c.channel_id || c.creator_name;
                if (seen.has(key)) continue;
                seen.add(key);
                const ev = c.niche_evidence;
                const badge = classifyRelevanceBadge(true, ev, c.topic_match_reason || c.selection_reason, c.topic_match_types);
                const titles = ev?.relevant_video_titles || ev?.sample_matching_titles || [];
                const relCount = isFiniteNumber(ev?.relevant_video_count)
                  ? ev.relevant_video_count
                  : isFiniteNumber(ev?.matching_videos)
                    ? ev.matching_videos
                    : null;
                items.push({
                  key,
                  creator_name: c.creator_name,
                  primary_domain: ev?.primary_domain || c.domain || "Not provided",
                  is_eligible: true,
                  badge,
                  niche_tier_label: ev?.niche_tier
                    ? NICHE_TIER_LABELS[ev.niche_tier] || ev.niche_tier
                    : badge === "broad"
                      ? "Broad Domain (No strict tier metadata)"
                      : "Not provided",
                  relevance_score: isFiniteNumber(ev?.score) ? ev.score : null,
                  relevant_video_count: relCount,
                  videos_checked: isFiniteNumber(ev?.videos_checked) ? ev.videos_checked : null,
                  relevant_video_titles: titles.slice(0, 3),
                  classification_reason:
                    ev?.classification_reason ||
                    ev?.reason ||
                    c.topic_match_reason ||
                    c.selection_reason ||
                    "No detailed classification reason provided for this plan version.",
                });
              }

              for (const r of plan.strongest_rejected_candidates) {
                const key = r.channel_id || r.creator_name;
                if (seen.has(key)) continue;
                seen.add(key);
                const ev = r.niche_evidence;
                const badge = classifyRelevanceBadge(false, ev, r.topic_match_reason || r.selection_reason, r.topic_match_types);
                const titles = ev?.relevant_video_titles || ev?.sample_matching_titles || [];
                const relCount = isFiniteNumber(ev?.relevant_video_count)
                  ? ev.relevant_video_count
                  : isFiniteNumber(ev?.matching_videos)
                    ? ev.matching_videos
                    : null;
                items.push({
                  key,
                  creator_name: r.creator_name,
                  primary_domain: ev?.primary_domain || r.domain || "Not provided",
                  is_eligible: false,
                  badge,
                  niche_tier_label: ev?.niche_tier ? NICHE_TIER_LABELS[ev.niche_tier] || ev.niche_tier : "Not provided",
                  relevance_score: isFiniteNumber(ev?.score) ? ev.score : null,
                  relevant_video_count: relCount,
                  videos_checked: isFiniteNumber(ev?.videos_checked) ? ev.videos_checked : null,
                  relevant_video_titles: titles.slice(0, 3),
                  classification_reason:
                    ev?.classification_reason ||
                    ev?.reason ||
                    r.topic_match_reason ||
                    "Eligible pool candidate not selected in final allocation.",
                });
              }

              for (const r of plan.sample_rejected_reasons) {
                const key = r.channel_id || r.creator_name;
                if (seen.has(key)) continue;
                seen.add(key);
                const ev = r.niche_evidence;
                const badge = classifyRelevanceBadge(false, ev, r.reason);
                const titles = ev?.relevant_video_titles || ev?.sample_matching_titles || [];
                const relCount = isFiniteNumber(ev?.relevant_video_count)
                  ? ev.relevant_video_count
                  : isFiniteNumber(ev?.matching_videos)
                    ? ev.matching_videos
                    : null;
                items.push({
                  key,
                  creator_name: r.creator_name,
                  primary_domain: ev?.primary_domain || r.domain || "Not provided",
                  is_eligible: false,
                  badge,
                  niche_tier_label: ev?.niche_tier ? NICHE_TIER_LABELS[ev.niche_tier] || ev.niche_tier : "Not provided",
                  relevance_score: isFiniteNumber(ev?.score) ? ev.score : null,
                  relevant_video_count: relCount,
                  videos_checked: isFiniteNumber(ev?.videos_checked) ? ev.videos_checked : null,
                  relevant_video_titles: titles.slice(0, 3),
                  classification_reason: ev?.classification_reason || ev?.reason || r.reason || "Rejected during eligibility checks.",
                });
              }

              if (items.length === 0) return null;

              const authoritativeEligibleCount =
                plan.agent_insights.campaign_auditor?.final_eligible_count ?? plan.selected_creators.length;

              return (
                <div className="mt-3 border-t border-slate-100 pt-3">
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-bold text-slate-800">
                      Strict Creator Relevance Evidence (Plan v{plan.version})
                    </p>
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                      Verified eligible in v{plan.version}: {authoritativeEligibleCount}
                    </span>
                  </div>
                  <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                    {items.map((item) => {
                      const badgeMeta = RELEVANCE_BADGE_META[item.badge];
                      return (
                        <div
                          key={item.key}
                          className={`rounded-xl border p-2.5 text-[11px] ${
                            item.is_eligible
                              ? "border-emerald-200/80 bg-emerald-50/40"
                              : item.badge === "secondary"
                                ? "border-sky-200/80 bg-sky-50/40"
                                : "border-rose-200/70 bg-rose-50/35"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1.5">
                            <span className="font-bold text-slate-900">{item.creator_name}</span>
                            <div className="flex flex-wrap items-center gap-1">
                              <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${badgeMeta.className}`}>
                                {badgeMeta.label}
                              </span>
                              <span
                                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                                  item.is_eligible
                                    ? "bg-white text-emerald-700 border border-emerald-200"
                                    : "bg-white text-rose-700 border border-rose-200"
                                }`}
                              >
                                {item.is_eligible ? "Eligible" : "Excluded"}
                              </span>
                            </div>
                          </div>
                          <div className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 text-slate-600">
                            <p>
                              <span className="text-slate-500">Domain:</span>{" "}
                              <span className="font-medium text-slate-800">{item.primary_domain}</span>
                            </p>
                            <p>
                              <span className="text-slate-500">Niche tier:</span>{" "}
                              <span className="font-medium text-slate-800">{item.niche_tier_label}</span>
                            </p>
                            <p>
                              <span className="text-slate-500">Relevance score:</span>{" "}
                              <span className="font-medium text-slate-800">
                                {item.relevance_score !== null ? item.relevance_score.toFixed(3) : "Not provided"}
                              </span>
                            </p>
                            <p>
                              <span className="text-slate-500">Relevant videos:</span>{" "}
                              <span className="font-medium text-slate-800">
                                {item.relevant_video_count !== null
                                  ? item.videos_checked !== null
                                    ? `${item.relevant_video_count}/${item.videos_checked}`
                                    : `${item.relevant_video_count}`
                                  : "Not provided"}
                              </span>
                            </p>
                          </div>
                          <p className="mt-1.5 text-slate-700">
                            <span className="font-semibold text-slate-800">Reason:</span> {item.classification_reason}
                          </p>
                          {item.relevant_video_titles.length > 0 && (
                            <div className="mt-1.5 rounded-lg bg-white/80 px-2 py-1.5 text-[10px] text-slate-600">
                              <p className="font-semibold text-slate-700">Supporting video titles:</p>
                              <ul className="mt-0.5 list-disc space-y-0.5 pl-4">
                                {item.relevant_video_titles.map((title, idx) => (
                                  <li key={idx} className="break-words">{title}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })()}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h3 className="flex items-center gap-2 text-base font-bold text-slate-900">
            <ShieldAlert className="h-4 w-4 text-rose-500" /> Strongest Rejected / Unselected Candidates
          </h3>
          <div className="mt-3 space-y-2 text-xs">
            {plan.strongest_rejected_candidates.slice(0, 4).map((r) => (
              <div key={r.channel_id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                <span className="font-semibold text-slate-800">{r.creator_name} ({r.domain})</span>
                <span className="text-slate-500">Bench ₹{r.price_per_post.toLocaleString("en-IN")} • Est ₹{(r.estimated_price_inr ?? r.price_per_post).toLocaleString("en-IN")}</span>
              </div>
            ))}
            {plan.sample_rejected_reasons.slice(0, 3).map((r, i) => (
              <div key={i} className="rounded-lg bg-rose-50/60 px-3 py-2 text-rose-800">
                <strong>{r.creator_name}:</strong> {r.reason}
              </div>
            ))}
          </div>
        </div>
      </div>

      <p className="text-center text-xs text-slate-500">
        Human Review Notice: Spending plans are decision-support recommendations, not guaranteed outcomes. Estimated prices are heuristic values, not creator quotations.
      </p>
    </div>
  );
};
