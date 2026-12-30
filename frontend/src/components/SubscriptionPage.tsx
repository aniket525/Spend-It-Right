import React from "react";
import { CheckCircle2, CreditCard, ShieldCheck, Sparkles, XCircle } from "lucide-react";

interface SubscriptionPageProps {
  subInfo: any;
  plansCatalog: any;
  onStartCheckout: (planKey: string) => void;
  onCancelSubscription: () => void;
  msg: string | null;
}

const TRIAL_BENEFITS = [
  "Campaign creation wizard",
  "Three specialized AI agents",
  "Intelligent MILP Planner",
  "Creator recommendations & pricing",
  "80% performance prediction ranges",
  "Risk & anomaly analysis",
  "Markdown AI Assistant",
  "Exportable campaign reports",
  "Human approval workflow",
];

export const SubscriptionPage: React.FC<SubscriptionPageProps> = ({
  subInfo,
  plansCatalog,
  onStartCheckout,
  onCancelSubscription,
  msg,
}) => {
  const sub = subInfo?.subscription || {};
  const stats = subInfo?.usage_stats || {};
  const payments = subInfo?.payments || [];
  const used = sub.ai_ops_used ?? 0;
  const limit = Math.max(1, sub.ai_ops_limit ?? 15);
  const pct = Math.min(100, Math.round((used / limit) * 100));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Subscription & Billing</h1>
        <p className="text-sm text-slate-500">
          Mode: <span className="font-semibold uppercase text-cyan-700">{subInfo?.payment_mode === "razorpay_live" ? "Live Razorpay" : "Payment Test Mode"}</span> • GST rate: {Math.round((subInfo?.gst_rate ?? 0.18) * 100)}%
        </p>
      </div>

      {msg && <div className="rounded-xl bg-cyan-50 px-4 py-3 text-xs font-semibold text-cyan-800">{msg}</div>}

      {/* Section A: Current Subscription */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-xs font-bold uppercase tracking-wider text-rose-500">Current Plan</p>
            <h2 className="mt-1 text-2xl font-extrabold capitalize text-slate-900">{sub.plan || "trial"} <span className="ml-2 rounded-full bg-cyan-50 px-3 py-0.5 text-xs font-bold text-cyan-800">{sub.status || "trialing"}</span></h2>
            <p className="mt-1 text-xs text-slate-500">
              Trial Start: {sub.trial_start ? new Date(sub.trial_start).toLocaleDateString() : "—"} •
              Expiry: {sub.trial_end ? new Date(sub.trial_end).toLocaleDateString() : "—"} •
              Days Remaining: <strong>{sub.days_remaining ?? "—"}</strong>
              {sub.renewal_date ? ` • Next Renewal: ${new Date(sub.renewal_date).toLocaleDateString()}` : ""}
            </p>
          </div>
          {sub.status === "active" && (
            <button onClick={onCancelSubscription} className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100">
              <XCircle className="h-4 w-4" /> Cancel Renewal
            </button>
          )}
        </div>
        <div className="mt-5">
          <div className="flex justify-between text-xs font-semibold text-slate-700">
            <span>AI Operations Used</span>
            <span>{used} / {sub.ai_ops_limit ?? 15} ({sub.ai_ops_remaining ?? Math.max(0, limit - used)} remaining)</span>
          </div>
          <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
            <div className="coral-gradient h-full rounded-full transition-all" style={{ width: `${pct}%` }} />
          </div>
        </div>
      </section>

      {/* Section B & D: Free Trial Benefits + Usage Stats */}
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="rounded-2xl border border-cyan-100 bg-cyan-50/40 p-6 shadow-sm lg:col-span-7">
          <h3 className="flex items-center gap-2 text-base font-bold text-slate-900"><Sparkles className="h-4 w-4 text-rose-500" /> Included Platform Benefits</h3>
          <div className="mt-4 grid gap-2.5 sm:grid-cols-3">
            {TRIAL_BENEFITS.map((b) => (
              <div key={b} className="flex items-center gap-2 rounded-xl bg-white px-3 py-2 text-xs font-medium text-slate-700 shadow-sm">
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-500" /> {b}
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm lg:col-span-5">
          <h3 className="text-base font-bold text-slate-900">Usage Statistics</h3>
          <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
            <div className="rounded-xl bg-slate-50 p-3"><span className="text-slate-500">Campaigns</span><p className="text-xl font-extrabold text-slate-900">{stats.total_campaigns ?? 0}</p><span className="text-[11px] text-slate-400">Limit: {stats.campaign_limit ?? 5}</span></div>
            <div className="rounded-xl bg-slate-50 p-3"><span className="text-slate-500">Reports Generated</span><p className="text-xl font-extrabold text-slate-900">{stats.total_reports ?? 0}</p></div>
            <div className="rounded-xl bg-slate-50 p-3"><span className="text-slate-500">AI Ops Used</span><p className="text-xl font-extrabold text-rose-600">{stats.ai_ops_used ?? 0}</p></div>
            <div className="rounded-xl bg-cyan-50/70 p-3"><span className="text-cyan-800">AI Ops Remaining</span><p className="text-xl font-extrabold text-cyan-950">{stats.ai_ops_remaining ?? 0}</p></div>
          </div>
        </section>
      </div>

      {/* Section C: Pricing Plans */}
      <section>
        <h3 className="mb-3 text-lg font-bold text-slate-900">Upgrade Plans</h3>
        <div className="grid gap-5 md:grid-cols-3">
          {["starter", "professional", "enterprise"].map((pk) => {
            const p = plansCatalog?.plans?.[pk];
            if (!p) return null;
            const isCurrent = sub.plan === pk && sub.status === "active";
            return (
              <div key={pk} className={`flex flex-col justify-between rounded-2xl border bg-white p-6 shadow-sm ${pk === "professional" ? "border-rose-300 ring-2 ring-rose-100" : "border-slate-200"}`}>
                <div>
                  <h4 className="text-lg font-bold text-slate-900">{p.name}</h4>
                  <p className="mt-2 text-3xl font-extrabold text-slate-900">{p.price_inr !== null ? `₹${p.price_inr.toLocaleString("en-IN")}` : "Custom"}<span className="text-xs font-normal text-slate-500"> {p.price_inr !== null ? `/ ${p.billing} + GST` : ""}</span></p>
                  <p className="mt-1 text-xs text-slate-500">Support: {p.support}</p>
                  <ul className="mt-4 space-y-2 text-xs text-slate-600">
                    {(p.features || []).map((f: string) => (
                      <li key={f} className="flex items-center gap-2"><CheckCircle2 className="h-3.5 w-3.5 text-rose-500" /> {f}</li>
                    ))}
                  </ul>
                </div>
                <button
                  disabled={isCurrent || p.price_inr === null}
                  onClick={() => onStartCheckout(pk)}
                  className={`mt-5 w-full rounded-xl py-2.5 text-xs font-semibold ${isCurrent ? "bg-emerald-50 text-emerald-700" : p.price_inr === null ? "bg-slate-100 text-slate-500" : "coral-gradient text-white hover:opacity-95"}`}
                >
                  {isCurrent ? "Current Plan" : p.price_inr === null ? "Contact Sales" : `Proceed to Checkout`}
                </button>
              </div>
            );
          })}
        </div>
      </section>

      {/* Section E: Billing History */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h3 className="flex items-center gap-2 text-base font-bold text-slate-900"><CreditCard className="h-4 w-4 text-rose-500" /> Billing History</h3>
        {payments.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">No payment transactions recorded yet.</p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead><tr className="border-b text-slate-500"><th className="py-2">Transaction ID</th><th>Date</th><th>Plan</th><th>Base</th><th>GST</th><th>Total</th><th>Mode</th><th>Status</th><th>Reference</th></tr></thead>
              <tbody>
                {payments.map((p: any) => (
                  <tr key={p.transaction_id} className="border-b border-slate-100">
                    <td className="py-2 font-mono">{p.transaction_id}</td>
                    <td>{new Date(p.created_at).toLocaleDateString()}</td>
                    <td className="capitalize">{p.plan}</td>
                    <td>₹{Number(p.base_amount_inr).toLocaleString("en-IN")}</td>
                    <td>₹{Number(p.gst_amount_inr).toLocaleString("en-IN")}</td>
                    <td className="font-semibold">₹{Number(p.amount_inr).toLocaleString("en-IN")}</td>
                    <td><span className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${p.mode === "razorpay_live" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>{p.mode}</span></td>
                    <td className="capitalize">{p.payment_status}</td>
                    <td className="font-mono text-slate-500">{p.gateway_reference}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-400">
          <ShieldCheck className="h-3.5 w-3.5" /> Subscriptions activate only after backend payment signature verification.
        </p>
      </section>
    </div>
  );
};
