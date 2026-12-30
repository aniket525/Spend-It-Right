import React, { useEffect, useState } from "react";
import { CheckCircle2, Cpu, KeyRound, LogOut, Mail, ShieldAlert, Sliders, Trash2, User as UserIcon } from "lucide-react";
import { api } from "../api";
import { User } from "../types";

interface AccountSettingsProps {
  user: User;
  onUserUpdate: (u: User) => void;
  onLogout: () => void;
}

export const AccountSettings: React.FC<AccountSettingsProps> = ({ user, onUserUpdate, onLogout }) => {
  const [name, setName] = useState(user.name);
  const [company, setCompany] = useState(user.company || "");
  const [editingProfile, setEditingProfile] = useState(false);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [theme, setTheme] = useState<"light" | "dark">(user.preferences?.theme || "light");
  const [emailNotifs, setEmailNotifs] = useState(user.preferences?.email_notifications ?? true);
  const [defBudget, setDefBudget] = useState(user.preferences?.default_budget_inr ?? 1000000);
  const [defDuration, setDefDuration] = useState(user.preferences?.default_duration_days ?? 28);

  const [aiStatus, setAiStatus] = useState<any>(null);
  const [verifyMsg, setVerifyMsg] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePwd, setDeletePwd] = useState("");
  const [deleteText, setDeleteText] = useState("");

  useEffect(() => {
    api.aiStatus().then(setAiStatus).catch(() => {});
  }, []);

  const flash = (type: "ok" | "err", text: string) => setMsg({ type, text });

  const saveProfile = async () => {
    try {
      const u = await api.updateProfile({ name, company });
      onUserUpdate(u);
      setEditingProfile(false);
      flash("ok", "Profile updated successfully.");
    } catch (e: any) {
      flash("err", e.message);
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      flash("err", "New password and confirm password do not match.");
      return;
    }
    try {
      await api.changePassword({ current_password: currentPassword, new_password: newPassword });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      flash("ok", "Password changed securely.");
    } catch (e: any) {
      flash("err", e.message);
    }
  };

  const handleResendVerify = async () => {
    try {
      const r = await api.resendVerification();
      setVerifyMsg(r.message);
    } catch (e: any) {
      flash("err", e.message);
    }
  };

  const savePreferences = async () => {
    try {
      const u = await api.updatePreferences({
        theme,
        email_notifications: emailNotifs,
        default_budget_inr: Number(defBudget),
        default_duration_days: Number(defDuration),
      });
      onUserUpdate(u);
      flash("ok", "Preferences saved.");
    } catch (e: any) {
      flash("err", e.message);
    }
  };

  const handleDeleteAccount = async () => {
    try {
      await api.deleteAccount({ password: deletePwd, confirm_text: deleteText });
      onLogout();
    } catch (e: any) {
      flash("err", e.message);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Account Settings</h1>
        <p className="text-sm text-slate-500">Manage your profile, security, preferences, AI provider status, and account.</p>
      </div>

      {msg && (
        <div className={`rounded-xl px-4 py-3 text-xs font-semibold ${msg.type === "ok" ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"}`}>
          {msg.text}
        </div>
      )}

      {/* 1. Profile */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-base font-bold text-slate-900"><UserIcon className="h-4 w-4 text-rose-500" /> Profile</h2>
          {!editingProfile && (
            <button onClick={() => setEditingProfile(true)} className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50">
              Edit Profile
            </button>
          )}
        </div>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <label className="text-xs font-semibold text-slate-600">Full Name</label>
            <input disabled={!editingProfile} value={name} onChange={(e) => setName(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm disabled:bg-slate-50" />
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600">Email Address</label>
            <input disabled value={user.email} className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-sm text-slate-500" />
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600">Company / Brand</label>
            <input disabled={!editingProfile} value={company} onChange={(e) => setCompany(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm disabled:bg-slate-50" />
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600">Account Role</label>
            <input disabled value={user.role === "evaluator" ? "IITG Evaluator Demo" : "Standard Brand User"} className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-sm text-slate-500" />
          </div>
        </div>
        {editingProfile && (
          <div className="mt-4 flex gap-2">
            <button onClick={saveProfile} className="coral-gradient rounded-xl px-4 py-2 text-xs font-semibold text-white">Save Changes</button>
            <button onClick={() => { setEditingProfile(false); setName(user.name); setCompany(user.company || ""); }} className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600">Cancel</button>
          </div>
        )}
      </section>

      {/* 2. Security */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="flex items-center gap-2 text-base font-bold text-slate-900"><KeyRound className="h-4 w-4 text-cyan-600" /> Account Security</h2>
        <form onSubmit={handlePasswordChange} className="mt-4 grid gap-4 sm:grid-cols-3">
          <input required type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} placeholder="Current password" className="rounded-xl border border-slate-200 px-3.5 py-2 text-sm" />
          <input required type="password" minLength={6} value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="New password (6+ chars)" className="rounded-xl border border-slate-200 px-3.5 py-2 text-sm" />
          <input required type="password" minLength={6} value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Confirm new password" className="rounded-xl border border-slate-200 px-3.5 py-2 text-sm" />
          <div className="sm:col-span-3">
            <button type="submit" className="coral-gradient rounded-xl px-4 py-2 text-xs font-semibold text-white">Update Password</button>
          </div>
        </form>
      </section>

      {/* 3. Email Settings */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="flex items-center gap-2 text-base font-bold text-slate-900"><Mail className="h-4 w-4 text-rose-500" /> Email Settings</h2>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm text-slate-700">
            <CheckCircle2 className={`h-4 w-4 ${user.email_verified ? "text-emerald-600" : "text-amber-500"}`} />
            <span>{user.email} — <strong>{user.email_verified ? "Verified" : "Pending verification"}</strong></span>
          </div>
          {!user.email_verified && (
            <button onClick={handleResendVerify} className="rounded-xl border border-slate-200 px-3.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50">
              Resend Verification
            </button>
          )}
        </div>
        {verifyMsg && <p className="mt-2 text-xs text-slate-500">{verifyMsg}</p>}
      </section>

      {/* 4. Preferences */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="flex items-center gap-2 text-base font-bold text-slate-900"><Sliders className="h-4 w-4 text-cyan-600" /> Preferences</h2>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <label className="text-xs font-semibold text-slate-600">Interface Theme</label>
            <select value={theme} onChange={(e) => setTheme(e.target.value as "light" | "dark")} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm">
              <option value="light">Light (Default)</option>
              <option value="dark">Dark (Saved preference)</option>
            </select>
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600">Default Campaign Budget (INR)</label>
            <input type="number" min={50000} value={defBudget} onChange={(e) => setDefBudget(Number(e.target.value))} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm" />
          </div>
          <div>
            <label className="text-xs font-semibold text-slate-600">Default Duration (Days)</label>
            <input type="number" min={7} max={180} value={defDuration} onChange={(e) => setDefDuration(Number(e.target.value))} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm" />
          </div>
          <label className="mt-5 flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={emailNotifs} onChange={(e) => setEmailNotifs(e.target.checked)} className="rounded" />
            Receive campaign summary notifications
          </label>
        </div>
        <button onClick={savePreferences} className="mt-4 rounded-xl border border-slate-200 bg-slate-50 px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100">Save Preferences</button>
      </section>

      {/* 5. AI Configuration */}
      <section className="rounded-2xl border border-cyan-100 bg-cyan-50/40 p-6 shadow-sm">
        <h2 className="flex items-center gap-2 text-base font-bold text-slate-900"><Cpu className="h-4 w-4 text-cyan-700" /> AI Configuration (Read-Only)</h2>
        <div className="mt-3 grid gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-xl bg-white p-3"><span className="text-slate-500">Active Provider</span><p className="font-bold text-slate-900">{aiStatus?.active_provider || "—"}</p></div>
          <div className="rounded-xl bg-white p-3"><span className="text-slate-500">Configured Model</span><p className="font-bold text-slate-900">{aiStatus?.configured_gemini_model || "—"}</p></div>
          <div className="rounded-xl bg-white p-3"><span className="text-slate-500">API Status</span><p className="font-bold text-emerald-700">{aiStatus?.gemini_api_key_configured ? "Key Configured" : "Offline Mock Mode"}</p></div>
          <div className="rounded-xl bg-white p-3"><span className="text-slate-500">Last Run</span><p className="font-bold text-slate-900">{aiStatus?.last_successful_run ? new Date(aiStatus.last_successful_run).toLocaleDateString() : "None yet"}</p></div>
        </div>
        <p className="mt-2 text-[11px] text-slate-500">{aiStatus?.note || "API keys are never exposed in frontend code."}</p>
      </section>

      {/* 6. Account Management */}
      <section className="rounded-2xl border border-rose-200 bg-white p-6 shadow-sm">
        <h2 className="flex items-center gap-2 text-base font-bold text-slate-900"><ShieldAlert className="h-4 w-4 text-rose-500" /> Account Management</h2>
        <p className="mt-1 text-xs text-slate-600">Deleting your account permanently removes all stored campaigns, historical plan versions, and reports.</p>
        <div className="mt-4 flex flex-wrap gap-3">
          <button onClick={onLogout} className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
            <LogOut className="h-4 w-4" /> Sign Out
          </button>
          <button onClick={() => setDeleteOpen((o) => !o)} className="inline-flex items-center gap-1.5 rounded-xl bg-rose-50 px-4 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100">
            <Trash2 className="h-4 w-4" /> Delete Account
          </button>
        </div>
        {deleteOpen && (
          <div className="mt-4 space-y-3 rounded-xl border border-rose-200 bg-rose-50/50 p-4 text-xs">
            <p className="font-semibold text-rose-800">Enter your password and type DELETE to confirm permanent deletion:</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <input type="password" placeholder="Current password" value={deletePwd} onChange={(e) => setDeletePwd(e.target.value)} className="rounded-xl border border-rose-200 bg-white px-3 py-2" />
              <input placeholder="Type DELETE" value={deleteText} onChange={(e) => setDeleteText(e.target.value)} className="rounded-xl border border-rose-200 bg-white px-3 py-2" />
            </div>
            <button onClick={handleDeleteAccount} className="rounded-xl bg-rose-600 px-4 py-2 font-semibold text-white hover:bg-rose-700">Permanently Delete Account</button>
          </div>
        )}
      </section>
    </div>
  );
};
