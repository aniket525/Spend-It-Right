import React, { useState } from "react";
import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  Cpu,
  LineChart,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
} from "lucide-react";

interface LandingPageProps {
  onOpenAuth: (mode: "login" | "register") => void;
  onDemoEvaluator: () => void;
}

const FAQS = [
  {
    q: "How does Spend It Right work?",
    a: "Enter your campaign brief, target topics, and fixed INR budget. Our three specialized AI agents evaluate 300 verified YouTube creators across 12,000 videos, and the Intelligent Planner solves a constrained optimization problem to recommend which creators to back, how many posts to buy, and expected reach ranges.",
  },
  {
    q: "How do the AI agents collaborate?",
    a: "Trend Scout forecasts 4-week topic momentum, Influencer Intel predicts creator-level performance relative to usual baselines with 80% intervals, and Campaign Auditor checks engagement anomalies and brief fit. The Intelligent Planner combines all three signals and resolves disagreements transparently.",
  },
  {
    q: "How are creators evaluated?",
    a: "Each eligible creator (active in the last 28 days with sufficient history) is scored strictly on pre-campaign data using frozen topic definitions, Ridge + quantile-calibrated view models, Isolation Forest + z-score trust checks, and the 5-tier competition rate card.",
  },
  {
    q: "What is an expected performance range?",
    a: "Instead of a single fragile point estimate, Influencer Intel outputs an expected view count alongside a calibrated 80% low-to-high prediction interval so brand managers can weigh upside against downside risk.",
  },
  {
    q: "How does budget allocation work?",
    a: "Our MILP optimizer maximizes risk-adjusted, trend-weighted, trust-scaled reach while strictly enforcing all constraints: at least 4 creators, at most 2 creators with 1M+ subscribers, at most 3 posts per creator, at most 35% of total budget on one creator, and never exceeding total budget.",
  },
  {
    q: "Can I modify my campaign brief?",
    a: "Yes. Inside the results dashboard, you can edit the campaign or ask the Interactive AI Assistant to adjust budget, exclude creators, raise trust thresholds, or compare ablations—triggering a full backend recalculation.",
  },
  {
    q: "What happens when my free trial expires?",
    a: "Your existing campaigns and generated reports remain intact and downloadable, and you can still log in. New paid AI plan generations are paused until you upgrade—unless you are using the IITG Evaluator Demo mode.",
  },
  {
    q: "Is the recommendation automatically approved?",
    a: "Never. Every spending plan is a decision-support recommendation requiring explicit human review and approval before any real-world spending or creator booking.",
  },
];

export const LandingPage: React.FC<LandingPageProps> = ({ onOpenAuth, onDemoEvaluator }) => {
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  return (
    <div className="min-h-screen bg-white text-slate-800">
      {/* Navigation */}
      <header className="sticky top-0 z-40 border-b border-slate-100 bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <a href="#home" className="flex items-center gap-2.5">
            <div className="coral-gradient flex h-9 w-9 items-center justify-center rounded-xl text-white shadow-sm">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-slate-900">SPEND IT RIGHT</span>
              <span className="hidden text-xs text-slate-500 sm:block">Make Every Creator Investment Count.</span>
            </div>
          </a>

          <nav className="hidden items-center gap-7 text-sm font-medium text-slate-600 lg:flex">
            <a href="#home" className="hover:text-rose-500">Home</a>
            <a href="#how-it-works" className="hover:text-rose-500">How It Works</a>
            <a href="#agents" className="hover:text-rose-500">AI Agents</a>
            <a href="#features" className="hover:text-rose-500">Features</a>
            <a href="#pricing" className="hover:text-rose-500">Pricing</a>
            <a href="#faq" className="hover:text-rose-500">About</a>
          </nav>

          <div className="flex items-center gap-3">
            <button
              onClick={onDemoEvaluator}
              className="hidden rounded-xl border border-cyan-200 bg-cyan-50 px-3.5 py-2 text-xs font-semibold text-cyan-800 transition hover:bg-cyan-100 sm:inline-flex"
            >
              IITG Evaluator Demo
            </button>
            <button
              onClick={() => onOpenAuth("login")}
              className="rounded-xl px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100"
            >
              Login
            </button>
            <button
              onClick={() => onOpenAuth("register")}
              className="coral-gradient rounded-xl px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:opacity-95"
            >
              Start Free Trial
            </button>
          </div>
        </div>
      </header>

      {/* SECTION 1: HERO */}
      <section id="home" className="hero-soft-gradient border-b border-slate-100 py-16 lg:py-24">
        <div className="mx-auto grid max-w-7xl items-center gap-12 px-6 lg:grid-cols-2">
          <div className="animate-fade-in-up">
            <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-rose-200 bg-rose-50 px-3.5 py-1 text-xs font-semibold text-rose-600">
              <span>IITG EnCode 2027 • Evidence-Based Creator Allocation</span>
            </div>
            <h1 className="animate-fade-in-up animate-delay-100 text-4xl font-extrabold tracking-tight text-slate-900 sm:text-5xl lg:leading-tight">
              Make Smarter Influencer Investments with AI.
            </h1>
            <p className="animate-fade-in-up animate-delay-200 mt-5 text-lg leading-relaxed text-slate-600">
              Discover promising creators, predict campaign performance, identify risks and allocate your marketing budget intelligently.
            </p>
            <div className="animate-fade-in-up animate-delay-300 mt-8 flex flex-wrap items-center gap-4">
              <button
                onClick={() => onOpenAuth("register")}
                className="coral-gradient inline-flex items-center gap-2 rounded-xl px-6 py-3.5 text-sm font-semibold text-white shadow-md transition hover:opacity-95"
              >
                Start Free Trial <ArrowRight className="h-4 w-4" />
              </button>
              <a
                href="#how-it-works"
                className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-6 py-3.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50"
              >
                Explore How It Works
              </a>
            </div>
            <p className="mt-4 text-xs text-slate-500">
              7-day free trial • No credit card required • Instant IITG Judge Demo available
            </p>
          </div>

          {/* Right-side Dashboard Preview */}
          <div className="preview-card-hover animate-fade-in-up animate-delay-200 rounded-2xl border border-slate-200/80 bg-white p-6 shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-rose-500">Demo Allocation Preview</p>
                <h3 className="text-base font-bold text-slate-900">Gaming Headset Launch • ₹10,00,000</h3>
              </div>
              <span className="rounded-full bg-cyan-50 px-3 py-1 text-xs font-semibold text-cyan-700">8 Creators • 20 Posts</span>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-3">
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-xs text-slate-500">Allocated</p>
                <p className="text-lg font-bold text-slate-900">₹9,84,000</p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3">
                <p className="text-xs text-slate-500">Predicted Views</p>
                <p className="text-lg font-bold text-rose-600">26.18M</p>
              </div>
              <div className="rounded-xl bg-cyan-50/70 p-3">
                <p className="text-xs text-cyan-800">Constraints</p>
                <p className="text-lg font-bold text-cyan-900">100% Valid</p>
              </div>
            </div>

            <div className="mt-4 space-y-2.5">
              {[
                { name: "Dhruv Rathee", dom: "Education • 33.5M", posts: "1 post • ₹3.0L", views: "14.6M exp", trust: "Trust 100" },
                { name: "Techno Gamerz", dom: "Gaming • 54.4M", posts: "1 post • ₹3.0L", views: "11.2M exp", trust: "Trust 97" },
                { name: "freefincal", dom: "Finance • 179K", posts: "3 posts • ₹1.2L", views: "15.9K/post", trust: "Trust 86" },
                { name: "TGR SUVO", dom: "Gaming • 24.7K", posts: "3 posts • ₹36K", views: "98.0K/post", trust: "Trust 100" },
              ].map((c) => (
                <div key={c.name} className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50/60 px-3.5 py-2.5 text-xs">
                  <div>
                    <p className="font-semibold text-slate-900">{c.name}</p>
                    <p className="text-slate-500">{c.dom}</p>
                  </div>
                  <div className="text-right">
                    <p className="font-semibold text-slate-800">{c.posts}</p>
                    <p className="text-cyan-700">{c.views} • {c.trust}</p>
                  </div>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[11px] text-slate-400">
              * Figures shown from actual Stage 7 reference run on 2026-10-01. Predictions are not guaranteed; human approval required.
            </p>
          </div>
        </div>
      </section>

      {/* SECTION 2: PRODUCT INTRODUCTION */}
      <section className="py-16">
        <div className="mx-auto max-w-7xl px-6 text-center">
          <h2 className="text-3xl font-bold text-slate-900">Built for Evidence-Based Creator Investment</h2>
          <p className="mx-auto mt-3 max-w-2xl text-slate-600">
            Given a campaign brief and a fixed budget, Spend It Right answers the five questions every brand manager faces before committing spend:
          </p>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-5">
            {[
              ["Which Creators", "Filter 300+ verified channels by brief fit, activity, and trust."],
              ["How Much to Invest", "Exact INR allocation per creator under the 35% cap."],
              ["How Many Posts", "Optimal 1–3 post frequency per selected creator."],
              ["Expected Results", "Calibrated low, expected, and high 80% view ranges."],
              ["Risks to Consider", "Anomaly flags, trust scores, and topic momentum."],
            ].map(([title, desc]) => (
              <div key={title} className="card-hover rounded-2xl border border-slate-100 bg-slate-50 p-5 text-left shadow-sm">
                <h3 className="font-bold text-slate-900">{title}</h3>
                <p className="mt-2 text-sm text-slate-600">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* SECTION 3: MEET THE AI AGENTS */}
      <section id="agents" className="bg-cyan-50/40 py-16">
        <div className="mx-auto max-w-7xl px-6">
          <div className="text-center">
            <span className="text-xs font-bold uppercase tracking-wider text-cyan-700">Modular Intelligence</span>
            <h2 className="mt-2 text-3xl font-bold text-slate-900">Three Specialized AI Agents + One Intelligent Planner</h2>
          </div>

          <div className="mt-10 grid gap-6 md:grid-cols-3">
            <div className="card-hover rounded-2xl border border-slate-100 bg-white p-6 shadow-sm">
              <div className="mb-4 inline-flex rounded-xl bg-rose-50 p-3 text-rose-500"><TrendingUp className="h-6 w-6" /></div>
              <p className="text-xs font-bold uppercase text-rose-500">Agent 1</p>
              <h3 className="mt-1 text-xl font-bold text-slate-900">Trend Scout</h3>
              <p className="mt-2 text-sm text-slate-600">
                Identifies topics expected to grow over the next four weeks across 65 frozen topic definitions using strictly causal historical counts.
              </p>
            </div>

            <div className="card-hover rounded-2xl border border-slate-100 bg-white p-6 shadow-sm">
              <div className="mb-4 inline-flex rounded-xl bg-cyan-50 p-3 text-cyan-600"><LineChart className="h-6 w-6" /></div>
              <p className="text-xs font-bold uppercase text-cyan-700">Agent 2</p>
              <h3 className="mt-1 text-xl font-bold text-slate-900">Influencer Intel</h3>
              <p className="mt-2 text-sm text-slate-600">
                Predicts creator performance relative to their usual baseline, supports unseen creators, and outputs calibrated low-to-high 80% performance ranges.
              </p>
            </div>

            <div className="card-hover rounded-2xl border border-slate-100 bg-white p-6 shadow-sm">
              <div className="mb-4 inline-flex rounded-xl bg-rose-50 p-3 text-rose-500"><ShieldCheck className="h-6 w-6" /></div>
              <p className="text-xs font-bold uppercase text-rose-500">Agent 3</p>
              <h3 className="mt-1 text-xl font-bold text-slate-900">Campaign Auditor</h3>
              <p className="mt-2 text-sm text-slate-600">
                Detects suspicious engagement spikes, posting gaps, and topic drift while assessing content suitability against your campaign brief.
              </p>
            </div>
          </div>

          <div className="mt-8 rounded-2xl border border-rose-200/80 bg-white p-7 shadow-md">
            <div className="flex flex-col items-start justify-between gap-4 md:flex-row md:items-center">
              <div className="flex items-start gap-4">
                <div className="coral-gradient rounded-xl p-3 text-white"><Cpu className="h-6 w-6" /></div>
                <div>
                  <span className="text-xs font-bold uppercase tracking-wider text-rose-500">Central Coordination & Decision Engine</span>
                  <h3 className="text-xl font-bold text-slate-900">Intelligent Planner</h3>
                  <p className="mt-1 max-w-3xl text-sm text-slate-600">
                    Combines the outputs of all three specialized agents, resolves disagreements, accounts for downside uncertainty, enforces every rate-card and budget constraint via exact MILP optimization, and explains every selection and rejection.
                  </p>
                </div>
              </div>
              <button onClick={() => onOpenAuth("register")} className="coral-gradient shrink-0 rounded-xl px-5 py-2.5 text-sm font-semibold text-white">
                Try the Planner
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 4: HOW IT WORKS */}
      <section id="how-it-works" className="py-16">
        <div className="mx-auto max-w-7xl px-6 text-center">
          <h2 className="text-3xl font-bold text-slate-900">How It Works</h2>
          <p className="mt-2 text-slate-600">Causal, auditable pipeline from natural-language brief to human-approved spending plan.</p>
          <div className="mt-10 flex flex-wrap items-center justify-center gap-3">
            {["Campaign Brief", "Trend Scout", "Influencer Intel", "Campaign Auditor", "Intelligent Planner", "Final Spending Plan"].map((step, idx, arr) => (
              <React.Fragment key={step}>
                <div className={`rounded-xl border px-5 py-3.5 text-sm font-bold shadow-sm ${idx === arr.length - 1 ? "coral-gradient border-transparent text-white" : "border-slate-200 bg-slate-50 text-slate-800"}`}>
                  {step}
                </div>
                {idx < arr.length - 1 && <ArrowRight className="h-4 w-4 text-rose-400" />}
              </React.Fragment>
            ))}
          </div>
        </div>
      </section>

      {/* SECTION 5: PLATFORM CAPABILITIES */}
      <section id="features" className="bg-slate-50/70 py-16">
        <div className="mx-auto max-w-7xl px-6">
          <h2 className="text-center text-3xl font-bold text-slate-900">Platform Capabilities</h2>
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ["AI-Powered Creator Evaluation", "Multi-signal scoring across 300 verified Indian YouTube creators."],
              ["4-Week Topic Forecasting", "65 frozen topics tracked strictly before your campaign start date."],
              ["Performance Prediction", "Expected view counts benchmarked against each creator's usual median."],
              ["Risk & Anomaly Detection", "Flags sudden 5x spikes, posting gaps, and domain mismatches."],
              ["MILP Budget Allocation", "Exact optimization under rate-card bands and 35% concentration limits."],
              ["Uncertainty-Aware Scoring", "Penalizes wide 80% prediction intervals via downside risk weighting."],
              ["Explainable Decisions", "Every selected and rejected creator includes agent-backed evidence."],
              ["Interactive Modifications", "Chat follow-ups recalculate budgets, exclusions, and creator counts."],
            ].map(([title, desc]) => (
              <div key={title} className="card-hover rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
                <CheckCircle2 className="h-5 w-5 text-rose-500" />
                <h3 className="mt-3 font-bold text-slate-900">{title}</h3>
                <p className="mt-1.5 text-sm text-slate-600">{desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* SECTION 6: ANALYTICS PREVIEW */}
      <section className="py-16">
        <div className="mx-auto max-w-7xl px-6">
          <div className="rounded-2xl border border-cyan-100 bg-gradient-to-r from-cyan-50/70 via-white to-rose-50/60 p-8 shadow-sm">
            <div className="flex flex-col justify-between gap-6 lg:flex-row lg:items-center">
              <div>
                <span className="text-xs font-bold uppercase tracking-wider text-cyan-700">Verified Dataset Foundation</span>
                <h2 className="mt-1 text-2xl font-bold text-slate-900">Demonstration Dataset & Challenge Rate Card</h2>
                <p className="mt-2 max-w-2xl text-sm text-slate-600">
                  Built on 300 verified Indian YouTube creators and 12,000 videos across 12 content domains, evaluated across five frozen temporal split dates with 10% unseen creators held out.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                {[
                  ["300", "Verified Creators"],
                  ["12,000", "Eligible Videos"],
                  ["65", "Frozen Topics"],
                  ["5 Bands", "Challenge Rate Card"],
                ].map(([val, lbl]) => (
                  <div key={lbl} className="rounded-xl border border-white bg-white/90 px-4 py-3 text-center shadow-sm">
                    <p className="text-xl font-extrabold text-slate-900">{val}</p>
                    <p className="text-xs text-slate-500">{lbl}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* SECTION 7: PRICING */}
      <section id="pricing" className="bg-slate-50/70 py-16">
        <div className="mx-auto max-w-7xl px-6">
          <div className="text-center">
            <h2 className="text-3xl font-bold text-slate-900">Transparent Commercial Plans</h2>
            <p className="mt-2 text-sm text-slate-600">
              Proposed commercial tiers (configurable). IITG judges can use the Evaluator Demo without payment.
            </p>
          </div>
          <div className="mt-10 grid gap-6 md:grid-cols-2 lg:grid-cols-4">
            {[
              { name: "Free Trial", price: "₹0", sub: "7 days", feats: ["15 AI plan & follow-up runs", "Full 3-Agent + Planner", "Downloadable reports"], cta: "Start Free Trial" },
              { name: "Starter", price: "₹999", sub: "/month", feats: ["50 AI operations/month", "Creator evidence cards", "Campaign history & export"], cta: "Choose Starter" },
              { name: "Professional", price: "₹2,999", sub: "/month", feats: ["250 AI operations/month", "Live Gemini orchestration", "Priority recalculation"], cta: "Choose Professional", featured: true },
              { name: "Enterprise", price: "Custom", sub: "pricing", feats: ["Unlimited seats & runs", "Custom rate-card rules", "Dedicated evaluator SLA"], cta: "Contact Sales" },
            ].map((p) => (
              <div key={p.name} className={`flex flex-col justify-between rounded-2xl border bg-white p-6 shadow-sm ${p.featured ? "border-rose-300 ring-2 ring-rose-100" : "border-slate-200"}`}>
                <div>
                  <h3 className="text-lg font-bold text-slate-900">{p.name}</h3>
                  <div className="mt-3 flex items-baseline gap-1">
                    <span className="text-3xl font-extrabold text-slate-900">{p.price}</span>
                    <span className="text-sm text-slate-500">{p.sub}</span>
                  </div>
                  <ul className="mt-5 space-y-2.5 text-sm text-slate-600">
                    {p.feats.map((f) => (
                      <li key={f} className="flex items-center gap-2">
                        <CheckCircle2 className="h-4 w-4 shrink-0 text-rose-500" /> {f}
                      </li>
                    ))}
                  </ul>
                </div>
                <button
                  onClick={() => onOpenAuth("register")}
                  className={`mt-6 w-full rounded-xl py-2.5 text-sm font-semibold transition ${p.featured ? "coral-gradient text-white" : "border border-slate-200 bg-slate-50 text-slate-800 hover:bg-slate-100"}`}
                >
                  {p.cta}
                </button>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* SECTION 8: FAQ */}
      <section id="faq" className="py-16">
        <div className="mx-auto max-w-3xl px-6">
          <h2 className="text-center text-3xl font-bold text-slate-900">Frequently Asked Questions</h2>
          <div className="mt-8 space-y-3">
            {FAQS.map((item, idx) => (
              <div key={item.q} className="rounded-2xl border border-slate-200 bg-white">
                <button
                  onClick={() => setOpenFaq(openFaq === idx ? null : idx)}
                  className="flex w-full items-center justify-between px-5 py-4 text-left text-sm font-bold text-slate-900"
                >
                  {item.q}
                  <ChevronDown className={`h-4 w-4 text-slate-500 transition ${openFaq === idx ? "rotate-180" : ""}`} />
                </button>
                {openFaq === idx && <p className="px-5 pb-4 text-sm leading-relaxed text-slate-600">{item.a}</p>}
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* SECTION 9: FINAL CTA */}
      <section className="bg-cyan-50/50 py-16 text-center">
        <div className="mx-auto max-w-3xl px-6">
          <h2 className="text-3xl font-bold text-slate-900">Ready to Make Smarter Creator Investments?</h2>
          <p className="mt-3 text-slate-600">Launch your 7-day free trial or explore immediately with IITG Evaluator Demo access.</p>
          <div className="mt-7 flex flex-wrap justify-center gap-4">
            <button onClick={() => onOpenAuth("register")} className="coral-gradient rounded-xl px-7 py-3.5 text-sm font-semibold text-white shadow-md">
              Start Your Free Trial
            </button>
            <button onClick={onDemoEvaluator} className="rounded-xl border border-cyan-200 bg-white px-7 py-3.5 text-sm font-semibold text-cyan-800 shadow-sm">
              Launch Evaluator Demo
            </button>
          </div>
        </div>
      </section>

      {/* SECTION 10: FOOTER */}
      <footer className="border-t border-slate-200 bg-white py-12">
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-8 px-6 md:flex-row md:items-center">
          <div>
            <p className="text-base font-bold text-slate-900">SPEND IT RIGHT</p>
            <p className="mt-1 text-xs text-slate-500">Make Every Creator Investment Count. • IITG EnCode 2027</p>
          </div>
          <div className="flex flex-wrap gap-6 text-xs font-medium text-slate-600">
            <a href="#faq" className="hover:text-rose-500">About</a>
            <a href="#features" className="hover:text-rose-500">Features</a>
            <a href="#agents" className="hover:text-rose-500">AI Agents</a>
            <a href="#pricing" className="hover:text-rose-500">Pricing</a>
            <a href="#how-it-works" className="hover:text-rose-500">Documentation</a>
            <a href="#pricing" className="hover:text-rose-500">Contact</a>
            <a href="#faq" className="hover:text-rose-500">Privacy Policy</a>
            <a href="#faq" className="hover:text-rose-500">Terms and Conditions</a>
          </div>
        </div>
      </footer>
    </div>
  );
};
