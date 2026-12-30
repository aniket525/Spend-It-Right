import React, { useEffect, useState } from "react";
import { api, setToken } from "./api";
import { AuthModal } from "./components/AuthModal";
import { DashboardShell } from "./components/DashboardShell";
import { LandingPage } from "./components/LandingPage";
import { User } from "./types";

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "register" | null>(null);
  const [booting, setBooting] = useState(true);

  useEffect(() => {
    const tok = localStorage.getItem("sir_token");
    if (!tok) {
      setBooting(false);
      return;
    }
    api.me().then((u) => setUser(u)).catch(() => setToken(null)).finally(() => setBooting(false));
  }, []);

  const handleDemoEvaluator = async () => {
    const res = await api.demoEvaluator();
    setToken(res.access_token);
    setUser(res.user);
  };

  if (booting) {
    return <div className="flex min-h-screen items-center justify-center bg-white text-sm text-slate-500">Loading Spend It Right...</div>;
  }

  if (user) {
    return (
      <DashboardShell
        user={user}
        onUserUpdate={(u) => setUser(u)}
        onLogout={() => {
          setToken(null);
          setUser(null);
        }}
      />
    );
  }

  return (
    <>
      <LandingPage onOpenAuth={(m) => setAuthMode(m)} onDemoEvaluator={handleDemoEvaluator} />
      {authMode && <AuthModal mode={authMode} onClose={() => setAuthMode(null)} onSuccess={(u) => { setUser(u); setAuthMode(null); }} />}
    </>
  );
}

export default App;
