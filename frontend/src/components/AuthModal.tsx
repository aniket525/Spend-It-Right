import React, { useState } from "react";
import { X } from "lucide-react";
import { api, setToken } from "../api";
import { User } from "../types";

interface AuthModalProps {
  mode: "login" | "register";
  onClose: () => void;
  onSuccess: (user: User) => void;
}

export const AuthModal: React.FC<AuthModalProps> = ({ mode: initialMode, onClose, onSuccess }) => {
  const [mode, setMode] = useState<"login" | "register" | "reset">(initialMode);
  const [name, setName] = useState("");
  const [company, setCompany] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      if (mode === "register") {
        const res = await api.register({ name, email, password, company });
        setToken(res.access_token);
        onSuccess(res.user);
      } else if (mode === "login") {
        const res = await api.login({ email, password });
        setToken(res.access_token);
        onSuccess(res.user);
      } else {
        await api.resetPassword({ email, new_password: password });
        setInfo("Password updated. You can now log in.");
        setMode("login");
      }
    } catch (err: any) {
      setError(err.message || "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const handleEvaluator = async () => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.demoEvaluator();
      setToken(res.access_token);
      onSuccess(res.user);
    } catch (err: any) {
      setError(err.message || "Evaluator login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-sm">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-bold text-slate-900">
            {mode === "register" ? "Start 7-Day Free Trial" : mode === "login" ? "Welcome Back" : "Reset Password"}
          </h2>
          <button onClick={onClose} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700">
            <X className="h-5 w-5" />
          </button>
        </div>

        {error && <div className="mt-4 rounded-xl bg-rose-50 p-3 text-xs font-medium text-rose-700">{error}</div>}
        {info && <div className="mt-4 rounded-xl bg-cyan-50 p-3 text-xs font-medium text-cyan-800">{info}</div>}

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {mode === "register" && (
            <>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Full Name</label>
                <input
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Priya Sharma"
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Brand / Company (Optional)</label>
                <input
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                  placeholder="VoltTech India"
                  className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400"
                />
              </div>
            </>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700">Work Email</label>
            <input
              required
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@brand.com"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              {mode === "reset" ? "New Password" : "Password"}
            </label>
            <input
              required
              type="password"
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-rose-400"
            />
          </div>

          <button
            disabled={loading}
            type="submit"
            className="coral-gradient w-full rounded-xl py-2.5 text-sm font-semibold text-white shadow-sm transition hover:opacity-95 disabled:opacity-60"
          >
            {loading ? "Please wait..." : mode === "register" ? "Create Account & Start Trial" : mode === "login" ? "Sign In" : "Update Password"}
          </button>
        </form>

        <div className="mt-4 border-t border-slate-100 pt-4">
          <button
            type="button"
            onClick={handleEvaluator}
            disabled={loading}
            className="w-full rounded-xl border border-cyan-200 bg-cyan-50 py-2.5 text-xs font-bold text-cyan-800 hover:bg-cyan-100"
          >
            IITG Judge / Evaluator Demo Access (No Payment Required)
          </button>
        </div>

        <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
          {mode === "login" ? (
            <>
              <button onClick={() => setMode("register")} className="hover:text-rose-500">Need an account? Sign up</button>
              <button onClick={() => setMode("reset")} className="hover:text-rose-500">Forgot password?</button>
            </>
          ) : (
            <button onClick={() => setMode("login")} className="hover:text-rose-500">Already have an account? Login</button>
          )}
        </div>
      </div>
    </div>
  );
};
