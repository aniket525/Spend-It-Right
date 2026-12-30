import React, { useState } from "react";
import { AlertTriangle, ArrowLeft, CheckCircle2, Lock, XCircle } from "lucide-react";
import { api } from "../api";
import { CheckoutSession } from "../types";

interface CheckoutPageProps {
  session: CheckoutSession;
  currentPlan: string;
  onBack: () => void;
  onCompleted: (msg: string) => void;
}

export const CheckoutPage: React.FC<CheckoutPageProps> = ({ session, currentPlan, onBack, onCompleted }) => {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ status: "verified" | "failed" | "cancelled"; text: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleCompleteTest = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.testCompletePayment(session.transaction_id);
      setResult({ status: "verified", text: `${res.message} Ref: ${res.payment_reference}` });
      onCompleted(`Plan upgraded to ${res.plan} via backend verification (TEST MODE).`);
    } catch (e: any) {
      setError(e.message || "Payment verification failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleFailOrCancel = async (mode: "failed" | "cancelled") => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.failPayment(session.transaction_id, mode);
      setResult({ status: mode, text: res.message });
    } catch (e: any) {
      setError(e.message || "Unable to update transaction.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl rounded-2xl border border-slate-200 bg-white p-6 shadow-md sm:p-8">
      <button onClick={onBack} className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-800">
        <ArrowLeft className="h-4 w-4" /> Back to Subscription
      </button>

      <div className="flex items-start justify-between gap-4 border-b border-slate-100 pb-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900">Checkout — {session.plan_name} Plan</h2>
          <p className="text-xs text-slate-500">Order ID: <span className="font-mono">{session.order_id}</span> • Switching from <strong className="capitalize">{currentPlan}</strong></p>
        </div>
        <span className="rounded-full bg-amber-50 px-3 py-1 text-xs font-bold uppercase text-amber-700">
          {session.payment_mode === "razorpay_live" ? "Live Razorpay" : "Payment Test Mode"}
        </span>
      </div>

      {session.payment_mode !== "razorpay_live" && (
        <div className="mt-4 flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs text-amber-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
          <p>
            <strong>Test Payment Mode:</strong> No real money will be charged. All verification happens server-side; the frontend never activates a subscription directly or holds any payment secret.
          </p>
        </div>
      )}

      <div className="mt-5 space-y-2 rounded-xl bg-slate-50 p-4 text-sm">
        <div className="flex justify-between"><span>Selected Plan ({session.billing_cycle})</span><span className="font-semibold">₹{session.base_amount_inr.toLocaleString("en-IN")}</span></div>
        <div className="flex justify-between text-slate-600"><span>GST ({Math.round(session.gst_rate * 100)}%)</span><span>₹{session.gst_amount_inr.toLocaleString("en-IN")}</span></div>
        <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-extrabold text-slate-900"><span>Total Payable ({session.currency})</span><span>₹{session.total_payable_inr.toLocaleString("en-IN")}</span></div>
      </div>

      <ul className="mt-4 space-y-1.5 text-xs text-slate-600">
        {session.features.map((f) => (
          <li key={f} className="flex items-center gap-2"><CheckCircle2 className="h-3.5 w-3.5 text-rose-500" /> {f}</li>
        ))}
      </ul>

      {error && <div className="mt-4 rounded-xl bg-rose-50 p-3 text-xs font-medium text-rose-700">{error}</div>}

      {result ? (
        <div className={`mt-6 rounded-xl p-4 text-sm ${result.status === "verified" ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-800"}`}>
          <div className="flex items-center gap-2 font-bold">
            {result.status === "verified" ? <CheckCircle2 className="h-5 w-5" /> : <XCircle className="h-5 w-5" />}
            {result.status === "verified" ? "Payment Confirmed & Subscription Activated" : `Payment ${result.status.toUpperCase()}`}
          </div>
          <p className="mt-1 text-xs">{result.text}</p>
          <button onClick={onBack} className="mt-3 rounded-xl bg-white px-4 py-2 text-xs font-semibold text-slate-800 shadow-sm">Return to Subscription Dashboard</button>
        </div>
      ) : (
        <div className="mt-6 flex flex-wrap gap-3">
          <button disabled={busy} onClick={handleCompleteTest} className="coral-gradient inline-flex items-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-50">
            <Lock className="h-4 w-4" /> Complete Test Payment (Server Verified)
          </button>
          <button disabled={busy} onClick={() => handleFailOrCancel("failed")} className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-semibold text-rose-700 hover:bg-rose-100">
            Simulate Failure
          </button>
          <button disabled={busy} onClick={() => handleFailOrCancel("cancelled")} className="rounded-xl border border-slate-200 px-4 py-2.5 text-xs font-semibold text-slate-600 hover:bg-slate-50">
            Cancel Checkout
          </button>
        </div>
      )}
    </div>
  );
};
