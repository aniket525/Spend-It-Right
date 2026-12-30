const API_BASE = (import.meta as any).env?.VITE_API_BASE || "";

function getToken(): string | null {
  return localStorage.getItem("sir_token");
}

export function setToken(token: string | null) {
  if (token) localStorage.setItem("sir_token", token);
  else localStorage.removeItem("sir_token");
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const resp = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(err.detail || `Request failed (${resp.status})`);
  }
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("text/markdown") || ct.includes("text/plain")) {
    return (await resp.text()) as unknown as T;
  }
  return resp.json();
}

export const api = {
  register: (body: { name: string; email: string; password: string; company?: string }) =>
    apiFetch<{ access_token: string; user: any }>("/api/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string }) =>
    apiFetch<{ access_token: string; user: any }>("/api/auth/login", { method: "POST", body: JSON.stringify(body) }),
  demoEvaluator: () =>
    apiFetch<{ access_token: string; user: any }>("/api/auth/demo-evaluator", { method: "POST" }),
  resetPassword: (body: { email: string; new_password: string }) =>
    apiFetch<{ message: string }>("/api/auth/reset-password", { method: "POST", body: JSON.stringify(body) }),
  changePassword: (body: { current_password: string; new_password: string }) =>
    apiFetch<{ message: string }>("/api/auth/change-password", { method: "POST", body: JSON.stringify(body) }),
  resendVerification: () =>
    apiFetch<{ email_verified: boolean; smtp_configured?: boolean; message: string }>("/api/auth/resend-verification", { method: "POST" }),
  updatePreferences: (body: any) =>
    apiFetch<any>("/api/auth/preferences", { method: "PUT", body: JSON.stringify(body) }),
  aiStatus: () => apiFetch<any>("/api/auth/ai-status"),
  deleteAccount: (body: { password: string; confirm_text: string }) =>
    apiFetch<any>("/api/auth/account", { method: "DELETE", body: JSON.stringify(body) }),
  me: () => apiFetch<any>("/api/auth/me"),
  updateProfile: (body: { name?: string; company?: string }) =>
    apiFetch<any>("/api/auth/profile", { method: "PUT", body: JSON.stringify(body) }),
  dashboard: () => apiFetch<any>("/api/dashboard"),
  creators: (domain?: string, search?: string, page = 1, pageSize = 24) => {
    const q = new URLSearchParams();
    if (domain && domain !== "All") q.set("domain", domain);
    if (search) q.set("search", search);
    q.set("page", String(page));
    q.set("page_size", String(pageSize));
    return apiFetch<{
      count: number;
      total: number;
      page: number;
      page_size: number;
      total_pages: number;
      domain_coverage_note: string | null;
      creators: any[];
    }>(`/api/creators?${q.toString()}`);
  },
  listCampaigns: () => apiFetch<{ campaigns: any[] }>("/api/campaigns"),
  createCampaign: (body: any) => apiFetch<any>("/api/campaigns", { method: "POST", body: JSON.stringify(body) }),
  updateCampaign: (id: number, body: any) =>
    apiFetch<{ campaign: any; needs_recalculation: boolean; message: string }>(`/api/campaigns/${id}`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  getCampaign: (id: number) => apiFetch<any>(`/api/campaigns/${id}`),
  getPlanVersion: (id: number, version: number) => apiFetch<any>(`/api/campaigns/${id}/plan?version=${version}`),
  generatePlan: (id: number, provider?: string) =>
    apiFetch<any>(`/api/campaigns/${id}/generate-plan`, { method: "POST", body: JSON.stringify({ provider: provider || null }) }),
  followUp: (id: number, message: string, provider?: string) =>
    apiFetch<any>(`/api/campaigns/${id}/follow-up`, { method: "POST", body: JSON.stringify({ message, provider: provider || null }) }),
  approvePlan: (id: number) => apiFetch<any>(`/api/campaigns/${id}/approve`, { method: "POST" }),
  getReportMarkdown: (id: number) => apiFetch<string>(`/api/reports/${id}?format=markdown`),
  getSubscription: () => apiFetch<any>("/api/subscription"),
  getPlans: () => apiFetch<any>("/api/subscription/plans"),
  checkout: (plan: string) => apiFetch<any>("/api/subscription/checkout", { method: "POST", body: JSON.stringify({ plan }) }),
  testCompletePayment: (transaction_id: string) =>
    apiFetch<any>("/api/subscription/test-complete", { method: "POST", body: JSON.stringify({ transaction_id }) }),
  failPayment: (transaction_id: string, statusLabel: "failed" | "cancelled" = "failed") =>
    apiFetch<any>(`/api/subscription/fail-payment?status_label=${statusLabel}`, { method: "POST", body: JSON.stringify({ transaction_id }) }),
  verifyPayment: (body: any) => apiFetch<any>("/api/subscription/verify-payment", { method: "POST", body: JSON.stringify(body) }),
  cancelSubscription: () => apiFetch<any>("/api/subscription/cancel", { method: "POST" }),
};
