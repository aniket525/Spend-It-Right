import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Compass, Database, ExternalLink, Loader2, RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { api, formatApiError } from "../api";

const PHOENIX_DOMAINS = [
  "Technology & Gadgets",
  "Finance & Investment",
  "Fitness & Nutrition",
  "Beauty & Skincare",
  "Travel & Tourism",
  "Food & Lifestyle",
  "Education & Learning",
  "Gaming & Entertainment",
  "Business & Entrepreneurship",
  "Photography & Creativity",
];

const LIVE_DOMAINS = [
  ...PHOENIX_DOMAINS,
  "Technology",
  "Gaming",
  "Education",
  "Finance",
  "Fitness",
  "Food",
  "Travel",
  "Beauty",
  "Fashion",
  "Lifestyle",
  "Sports",
  "News",
  "Entertainment",
];

const SIZES = ["All", "Under 50K", "50K–250K", "250K–1M", "1M+"];

const CreatorAvatar: React.FC<{ name: string; imageUrl?: string }> = ({ name, imageUrl }) => {
  const [failed, setFailed] = useState(false);
  const initials = String(name || "?").trim().slice(0, 2).toUpperCase();
  if (!imageUrl || failed) {
    return (
      <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-600">
        {initials}
      </div>
    );
  }
  return (
    <img
      src={imageUrl}
      alt={name}
      onError={() => setFailed(true)}
      className="h-10 w-10 shrink-0 rounded-full object-cover"
    />
  );
};

function matchesSize(subs: number | null | undefined, size: string): boolean {
  if (size === "All") return true;
  if (subs == null) return false;
  if (size === "Under 50K") return subs < 50_000;
  if (size === "50K–250K") return subs >= 50_000 && subs < 250_000;
  if (size === "250K–1M") return subs >= 250_000 && subs < 1_000_000;
  return subs >= 1_000_000;
}

const CreatorCard: React.FC<{ c: any }> = ({ c }) => {
  const flags: string[] = Array.isArray(c.flags) ? c.flags : [];
  const isBelow4k = Boolean(c.below_minimum_audience_threshold) || flags.includes("below_minimum_audience_threshold") || (c.subscribers != null && c.subscribers < 4000);
  const isSuspicious = c.validation_status === "suspicious" || flags.some((f) => f.startsWith("suspicious_"));

  return (
    <div key={c.identity_key} className="flex flex-col rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <CreatorAvatar name={c.creator_name} imageUrl={c.profile_image_url} />
          <div>
            <p className="text-sm font-bold text-slate-900">{c.creator_name}</p>
            <p className="text-[11px] text-slate-500">{c.platform} • {c.domain || "Unknown"}</p>
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${c.classification === "unseen" ? "bg-cyan-50 text-cyan-800" : "bg-slate-100 text-slate-700"}`}>
            {c.classification}
          </span>
          {isSuspicious && (
            <span className="rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-bold text-rose-700">Suspicious</span>
          )}
          {isBelow4k && (
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-bold text-amber-800">Below 4K</span>
          )}
        </div>
      </div>

      <div className="mt-3 grid grid-cols-3 gap-2 rounded-xl bg-slate-50 p-2.5 text-center text-[11px]">
        <div>
          <p className="text-slate-500">Subscribers</p>
          <p className="font-bold text-slate-800">{c.subscribers != null ? c.subscribers.toLocaleString("en-IN") : "N/A"}</p>
        </div>
        <div>
          <p className="text-slate-500">Avg Views</p>
          <p className="font-bold text-slate-800">{c.avg_views != null ? Math.round(c.avg_views).toLocaleString("en-IN") : "N/A"}</p>
        </div>
        <div>
          <p className="text-slate-500">Eng. Rate</p>
          <p className="font-bold text-slate-800">{c.engagement_rate_pct != null ? `${Number(c.engagement_rate_pct).toFixed(1)}%` : "N/A"}</p>
          {c.smoothed_engagement_rate_pct != null && (
            <p className="text-[9px] text-slate-500">smooth {Number(c.smoothed_engagement_rate_pct).toFixed(1)}%</p>
          )}
        </div>
      </div>

      <div className="mt-3 space-y-1 text-[11px] text-slate-600">
        <p><strong className="text-slate-800">Rank:</strong> {c.unified_rank_score}/100 • <strong className="text-slate-800">Relevance:</strong> {Math.round(Math.max(c.domain_relevance_score || 0, c.topic_relevance_score || 0) * 100)}%</p>
        <p><strong className="text-slate-800">Trust:</strong> {c.trust_status}{c.trust_score != null ? ` (${c.trust_score})` : ""} • <strong className="text-slate-800">Confidence:</strong> {c.prediction_confidence}</p>
        <p><strong className="text-slate-800">Est. Cost:</strong> {c.estimated_cost_inr != null ? `₹${Number(c.estimated_cost_inr).toLocaleString("en-IN")}/post (benchmark)` : "N/A"}</p>
        {c.prediction_note && <p className="text-[11px] leading-snug text-slate-500">{c.prediction_note}</p>}
        {flags.length > 0 && (
          <p className={`rounded-lg px-2 py-1 text-[10px] font-medium ${isSuspicious ? "bg-rose-50 text-rose-800" : "bg-amber-50 text-amber-800"}`}>
            Flags: {flags.join(", ")}
          </p>
        )}
      </div>

      {c.profile_url && (
        <a href={c.profile_url} target="_blank" rel="noreferrer" className="mt-auto pt-3 inline-flex items-center gap-1 text-xs font-semibold text-rose-600 hover:underline">
          View Channel <ExternalLink className="h-3 w-3" />
        </a>
      )}
    </div>
  );
};

export const CreatorDiscoveryPanel: React.FC = () => {
  const [mode, setMode] = useState<"browse" | "live">("browse");

  // --- Mode 1: Browse Persisted Registry (GET /api/discovery/creators — ZERO YouTube API calls) ---
  const [regDomain, setRegDomain] = useState("All");
  const [regClass, setRegClass] = useState("All");
  const [regEligibility, setRegEligibility] = useState("All");
  const [regPage, setRegPage] = useState(1);
  const [regLoading, setRegLoading] = useState(false);
  const [regError, setRegError] = useState<string | null>(null);
  const [regData, setRegData] = useState<{
    total: number;
    page: number;
    page_size: number;
    total_pages: number;
    domain_counts: Record<string, number>;
    creators: any[];
  } | null>(null);

  const loadRegistry = useCallback(async (pageToLoad: number, d: string, cls: string, elig: string) => {
    setRegError(null);
    setRegLoading(true);
    try {
      const params: Record<string, string | number> = {
        page: pageToLoad,
        page_size: 24,
      };
      if (d !== "All") params.domain = d;
      if (cls !== "All") params.classification = cls;
      if (elig !== "All") params.eligibility = elig;
      const res = await api.listDiscoveredCreators(params);
      setRegData(res);
    } catch (err: any) {
      setRegData(null);
      setRegError(formatApiError(err));
    } finally {
      setRegLoading(false);
    }
  }, []);

  useEffect(() => {
    if (mode === "browse") {
      loadRegistry(regPage, regDomain, regClass, regEligibility);
    }
  }, [mode, regPage, regDomain, regClass, regEligibility, loadRegistry]);

  // --- Mode 2: Live Discovery (POST /api/discovery/search — explicitly triggered only) ---
  const [domain, setDomain] = useState("Technology & Gadgets");
  const [subdomain, setSubdomain] = useState("");
  const [topicsText, setTopicsText] = useState("ai, smartphone, gadgets, reviews");
  const [location, setLocation] = useState("India");
  const [includeExternal, setIncludeExternal] = useState(true);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<any | null>(null);

  const [showExisting, setShowExisting] = useState(true);
  const [showUnseen, setShowUnseen] = useState(true);
  const [platformFilter, setPlatformFilter] = useState("All");
  const [sizeFilter, setSizeFilter] = useState("All");
  const [trustFilter, setTrustFilter] = useState("All");
  const [minRel, setMinRel] = useState(0);

  const runDiscovery = async (refresh = false) => {
    setError(null);
    setLoading(true);
    try {
      const topics = topicsText.split(",").map((t) => t.trim()).filter(Boolean);
      const res = await api.discoverCreators({
        campaign_name: `${domain} Discovery`,
        domain,
        subdomain,
        topics,
        target_location: location,
        include_external: includeExternal,
        refresh,
        persist: true,
        min_relevance: 0.25,
      });
      setResult(res);
    } catch (err: any) {
      setError(formatApiError(err));
    } finally {
      setLoading(false);
    }
  };

  const filteredCreators = useMemo(() => {
    const list: any[] = result?.creators || [];
    return list.filter((c) => {
      if (c.classification === "existing" && !showExisting) return false;
      if (c.classification === "unseen" && !showUnseen) return false;
      if (platformFilter !== "All" && c.platform !== platformFilter) return false;
      if (!matchesSize(c.subscribers, sizeFilter)) return false;
      if (trustFilter !== "All" && c.trust_status !== trustFilter) return false;
      const bestRel = Math.max(c.domain_relevance_score || 0, c.topic_relevance_score || 0);
      if (bestRel < minRel) return false;
      return true;
    });
  }, [result, showExisting, showUnseen, platformFilter, sizeFilter, trustFilter, minRel]);

  const s = result?.summary;
  const hasRegistryLoaded = regData !== null && !regError;
  const domainCounts = regData?.domain_counts || {};
  const allDomainTotal = Object.values(domainCounts).reduce((a, b) => a + b, 0);
  const phoenixTotal = PHOENIX_DOMAINS.reduce((acc, d) => acc + (domainCounts[d] || 0), 0);
  const formatCount = (n: number) => (hasRegistryLoaded ? String(n) : "—");

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-xl font-bold text-slate-900">
              <Compass className="h-5 w-5 text-rose-500" /> Creator Registry & Discovery
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Browse saved creators with zero YouTube API calls, or explicitly run live YouTube Data API v3 discovery.
            </p>
          </div>
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-50 p-1 text-xs font-semibold">
            <button
              onClick={() => setMode("browse")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 transition ${mode === "browse" ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
            >
              <Database className="h-3.5 w-3.5" /> Browse Creators
            </button>
            <button
              onClick={() => setMode("live")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 transition ${mode === "live" ? "bg-white text-rose-600 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
            >
              <Sparkles className="h-3.5 w-3.5" /> Live Discovery
            </button>
          </div>
        </div>

        {mode === "browse" ? (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-emerald-50/60 px-3.5 py-2 text-[11px] font-medium text-emerald-800">
              <span>Reading local persisted SQLite registry (`GET /api/discovery/creators`) — zero YouTube API quota used.</span>
              <span>Project Phoenix 10-domain total: <strong>{formatCount(phoenixTotal)}</strong></span>
            </div>

            {/* 10 Project Phoenix Domain Chips with Counts */}
            <div className="flex flex-wrap gap-1.5">
              <button
                onClick={() => { setRegDomain("All"); setRegPage(1); }}
                className={`rounded-full border px-3 py-1 text-[11px] font-semibold transition ${regDomain === "All" ? "border-rose-500 bg-rose-50 text-rose-700" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}
              >
                All Domains ({formatCount(allDomainTotal)})
              </button>
              {PHOENIX_DOMAINS.map((d) => (
                <button
                  key={d}
                  onClick={() => { setRegDomain(d); setRegPage(1); }}
                  className={`rounded-full border px-3 py-1 text-[11px] font-semibold transition ${regDomain === d ? "border-rose-500 bg-rose-50 text-rose-700" : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"}`}
                >
                  {d} ({formatCount(domainCounts[d] ?? 0)})
                </button>
              ))}
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Domain</label>
                <select value={regDomain} onChange={(e) => { setRegDomain(e.target.value); setRegPage(1); }} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm">
                  <option value="All">All Domains</option>
                  {PHOENIX_DOMAINS.map((d) => <option key={d} value={d}>{d} ({formatCount(domainCounts[d] ?? 0)})</option>)}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Classification</label>
                <select value={regClass} onChange={(e) => { setRegClass(e.target.value); setRegPage(1); }} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm">
                  <option value="All">All (Existing + Unseen)</option>
                  <option value="unseen">Unseen Only</option>
                  <option value="existing">Existing Only</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Campaign Eligibility</label>
                <select value={regEligibility} onChange={(e) => { setRegEligibility(e.target.value); setRegPage(1); }} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm">
                  <option value="All">All Creators</option>
                  <option value="eligible">Eligible (≥4K, validated)</option>
                  <option value="below_4k">Below 4K Subscribers</option>
                  <option value="suspicious">Suspicious Flagged</option>
                </select>
              </div>
            </div>

            {regError && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700">
                <div className="flex items-center gap-2">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
                  <span>Failed to load Creator Registry from backend: <strong>{regError}</strong>. Counts are hidden until the API responds.</span>
                </div>
                <button
                  onClick={() => loadRegistry(regPage, regDomain, regClass, regEligibility)}
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-50"
                >
                  <RefreshCw className="h-3 w-3" /> Retry
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-4">
            <div className="flex flex-wrap justify-end gap-2">
              <button
                disabled={loading}
                onClick={() => runDiscovery(false)}
                className="coral-gradient inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold text-white shadow-sm disabled:opacity-60"
              >
                {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                Discover More Creators
              </button>
              <button
                disabled={loading}
                onClick={() => runDiscovery(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
              >
                <RefreshCw className="h-3.5 w-3.5" /> Refresh Discovery
              </button>
            </div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Domain</label>
                <select value={domain} onChange={(e) => setDomain(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm">
                  {LIVE_DOMAINS.map((d) => <option key={d}>{d}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Subdomain / Niche</label>
                <input value={subdomain} onChange={(e) => setSubdomain(e.target.value)} placeholder="e.g., smartphones" className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Topics (comma-separated)</label>
                <input value={topicsText} onChange={(e) => setTopicsText(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm" />
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-slate-600">Target Location</label>
                <input value={location} onChange={(e) => setLocation(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm" />
              </div>
            </div>
            <label className="mt-3 inline-flex items-center gap-2 text-xs font-medium text-slate-600">
              <input type="checkbox" checked={includeExternal} onChange={(e) => setIncludeExternal(e.target.checked)} className="rounded" />
              Include external YouTube Data API v3 discovery (uses authorized API quota)
            </label>
            {error && <div className="mt-3 rounded-xl bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700">{error}</div>}
            {result?.provider_status === "degraded" && (
              <div className="mt-3 flex items-start gap-2 rounded-xl bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{result.message || result.provider_error}</span>
              </div>
            )}
          </div>
        )}
      </div>

      {/* --- Browse Mode Results --- */}
      {mode === "browse" && (
        <>
          {regLoading ? (
            <div className="flex items-center justify-center rounded-2xl border border-slate-200 bg-white p-12 text-sm text-slate-500">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading persisted creator registry...
            </div>
          ) : regError ? (
            <div className="rounded-2xl border border-rose-200 bg-white p-8 text-center text-sm text-rose-700">
              Unable to display creators because the backend registry request failed ({regError}). Ensure the updated backend server with <code>/api/discovery/creators</code> is running.
            </div>
          ) : regData && regData.creators.length === 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
              No saved creators match the selected domain, classification, and eligibility filters.
            </div>
          ) : regData && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
                <span>Showing <strong>{regData.creators.length}</strong> of <strong>{regData.total}</strong> matching persisted creators (Page {regData.page} of {regData.total_pages}).</span>
                <div className="inline-flex items-center gap-2">
                  <button
                    disabled={regData.page <= 1}
                    onClick={() => setRegPage((p) => Math.max(1, p - 1))}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" /> Prev
                  </button>
                  <button
                    disabled={regData.page >= regData.total_pages}
                    onClick={() => setRegPage((p) => Math.min(regData.total_pages, p + 1))}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 disabled:opacity-40"
                  >
                    Next <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {regData.creators.map((c: any) => <CreatorCard key={c.identity_key} c={c} />)}
              </div>
            </>
          )}
        </>
      )}

      {/* --- Live Discovery Results --- */}
      {mode === "live" && (
        <>
          {s && (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-xl border border-slate-200 bg-white p-4"><p className="text-[11px] text-slate-500">Existing Discovered</p><p className="mt-1 text-2xl font-extrabold text-slate-900">{s.existing_discovered}</p></div>
              <div className="rounded-xl border border-cyan-200 bg-cyan-50/40 p-4"><p className="text-[11px] text-cyan-800">Unseen Discovered</p><p className="mt-1 text-2xl font-extrabold text-cyan-900">{s.unseen_discovered}</p></div>
              <div className="rounded-xl border border-slate-200 bg-white p-4"><p className="text-[11px] text-slate-500">Total Relevant</p><p className="mt-1 text-2xl font-extrabold text-slate-900">{s.total_relevant}</p></div>
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4"><p className="text-[11px] text-emerald-800">Validated Profiles</p><p className="mt-1 text-2xl font-extrabold text-emerald-900">{s.validated_count}</p></div>
              <div className="rounded-xl border border-rose-200 bg-rose-50/40 p-4"><p className="text-[11px] text-rose-800">Rejected / Incomplete</p><p className="mt-1 text-2xl font-extrabold text-rose-900">{s.rejected_count + s.incomplete_count + s.suspicious_count}</p></div>
            </div>
          )}
          {result && (
            <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200 bg-white p-4 text-xs shadow-sm">
              <label className="inline-flex items-center gap-1.5 font-semibold"><input type="checkbox" checked={showExisting} onChange={(e) => setShowExisting(e.target.checked)} /> Show Existing</label>
              <label className="inline-flex items-center gap-1.5 font-semibold"><input type="checkbox" checked={showUnseen} onChange={(e) => setShowUnseen(e.target.checked)} /> Show Unseen</label>
              <select value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value)} className="rounded-lg border border-slate-200 px-2.5 py-1">
                <option value="All">All Platforms</option>
                <option value="YouTube">YouTube</option>
              </select>
              <select value={sizeFilter} onChange={(e) => setSizeFilter(e.target.value)} className="rounded-lg border border-slate-200 px-2.5 py-1">
                {SIZES.map((sz) => <option key={sz}>{sz}</option>)}
              </select>
              <select value={trustFilter} onChange={(e) => setTrustFilter(e.target.value)} className="rounded-lg border border-slate-200 px-2.5 py-1">
                <option value="All">All Trust Statuses</option>
                <option value="verified_internal">Verified Internal</option>
                <option value="unverified_external">Unverified External</option>
                <option value="flagged_for_review">Flagged for Review</option>
              </select>
              <label className="inline-flex items-center gap-1.5">
                Min Relevance:
                <input type="range" min={0} max={1} step={0.1} value={minRel} onChange={(e) => setMinRel(Number(e.target.value))} />
                <span className="font-semibold">{Math.round(minRel * 100)}%</span>
              </label>
            </div>
          )}
          {result && filteredCreators.length === 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600">
              {result.message || "No suitable creators match the current filters."}
            </div>
          )}
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {filteredCreators.map((c: any) => <CreatorCard key={c.identity_key} c={c} />)}
          </div>
        </>
      )}
    </div>
  );
};
