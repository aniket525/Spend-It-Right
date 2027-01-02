import React, { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Loader2, Sparkles } from "lucide-react";
import { api, formatApiError } from "../api";
import { Campaign } from "../types";

interface CampaignWizardProps {
  editingCampaign?: Campaign | null;
  totalDatasetCreators?: number;
  onPlanGenerated: (campaignId: number) => void;
  onSavedWithoutRegen?: (campaignId: number, msg: string) => void;
  onCancelEdit?: () => void;
}

const OBJECTIVES = ["Brand Awareness", "Reach Maximization", "Engagement", "Product Promotion", "Other"];
const DOMAINS = ["Gaming", "Technology", "Finance", "Education", "Fashion", "Fitness", "Food", "Travel", "Entertainment", "Beauty", "Lifestyle", "Sports", "News"];

export const CampaignWizard: React.FC<CampaignWizardProps> = ({
  editingCampaign,
  totalDatasetCreators,
  onPlanGenerated,
  onSavedWithoutRegen,
  onCancelEdit,
}) => {
  const isEdit = Boolean(editingCampaign);
  const [step, setStep] = useState(1);
  const [campaignName, setCampaignName] = useState("");
  const [brandDesc, setBrandDesc] = useState("");
  const [objective, setObjective] = useState("Brand Awareness");
  const [customObjective, setCustomObjective] = useState("");
  const [domain, setDomain] = useState("Technology");
  const [nicheFocus, setNicheFocus] = useState("");
  const [description, setDescription] = useState("");
  const [ageGroup, setAgeGroup] = useState("18-34");
  const [location, setLocation] = useState("India");
  const [audienceDesc, setAudienceDesc] = useState("");
  const [topicsText, setTopicsText] = useState("");
  const [avoidText, setAvoidText] = useState("");
  const [budgetInr, setBudgetInr] = useState(1000000);
  const [maxCreators, setMaxCreators] = useState<number>(8);
  const [maxPosts, setMaxPosts] = useState<number>(3);
  const [durationDays, setDurationDays] = useState<number>(28);

  const maxAllowedCreators = Math.max(4, Math.min(50, totalDatasetCreators && totalDatasetCreators >= 4 ? totalDatasetCreators : 50));

  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  // Restore ALL existing fields when editing, OR cleanly reset ALL fields for a brand-new campaign
  useEffect(() => {
    setStep(1);
    setError(null);
    if (!editingCampaign) {
      setCampaignName("");
      setBrandDesc("");
      setObjective("Brand Awareness");
      setCustomObjective("");
      setDomain("Technology");
      setNicheFocus("");
      setDescription("");
      setAgeGroup("18-34");
      setLocation("India");
      setAudienceDesc("");
      setTopicsText("");
      setAvoidText("");
      setBudgetInr(1000000);
      setMaxCreators(8);
      setMaxPosts(3);
      setDurationDays(28);
      return;
    }
    setCampaignName(editingCampaign.campaign_name);
    setBrandDesc(editingCampaign.brand_description || "");
    if (OBJECTIVES.slice(0, 4).includes(editingCampaign.objective)) {
      setObjective(editingCampaign.objective);
      setCustomObjective("");
    } else {
      setObjective("Other");
      setCustomObjective(editingCampaign.objective);
    }
    setDomain(editingCampaign.domain);
    setNicheFocus("");
    setDescription(editingCampaign.description || "");
    setAgeGroup(editingCampaign.target_age_group || "18-34");
    setLocation(editingCampaign.target_location || "India");
    setAudienceDesc(editingCampaign.target_audience || "");
    setTopicsText((editingCampaign.topics || []).join(", "));
    setAvoidText((editingCampaign.avoid || []).join(", "));
    setBudgetInr(editingCampaign.budget_inr);
    setMaxCreators(editingCampaign.max_creators ?? 8);
    setMaxPosts(editingCampaign.max_posts_per_creator ?? 3);
    setDurationDays(editingCampaign.duration_days ?? 28);
  }, [editingCampaign]);

  const handleDomainChange = (newDom: string) => {
    setDomain(newDom);
    if (!isEdit) {
      setNicheFocus("");
      setTopicsText(newDom === "Fashion" ? "fashion, style, outfit, beauty, lifestyle" : "");
    }
  };

  const resolvedObjective = objective === "Other" ? customObjective.trim() || "Custom Objective" : objective;
  const nicheTerms = nicheFocus.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
  const topics = Array.from(new Set([
    ...nicheTerms,
    ...topicsText.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean),
  ]));
  const avoid = avoidText.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);

  const buildPayload = () => ({
    campaign_name: campaignName,
    brand_description: brandDesc,
    objective: resolvedObjective,
    domain,
    description,
    target_age_group: ageGroup,
    target_location: location,
    target_audience: audienceDesc,
    topics: topics.length ? topics : [domain.toLowerCase()],
    avoid,
    budget_inr: Number(budgetInr),
    max_creators: Number(maxCreators),
    max_posts_per_creator: Number(maxPosts),
    duration_days: Number(durationDays),
    platform: "YouTube",
  });

  const handleSaveOnly = async () => {
    if (!editingCampaign) return;
    setError(null);
    setRunning(true);
    try {
      const res = await api.updateCampaign(editingCampaign.id, buildPayload());
      if (onSavedWithoutRegen) onSavedWithoutRegen(editingCampaign.id, res.message);
    } catch (err: any) {
      setError(formatApiError(err, undefined) || "Failed to save campaign changes.");
    } finally {
      setRunning(false);
    }
  };

  const handleGenerate = async () => {
    setError(null);
    setRunning(true);
    try {
      let targetId: number;
      if (editingCampaign) {
        setStatusMsg("Updating existing campaign (no duplicate created)...");
        await api.updateCampaign(editingCampaign.id, buildPayload());
        targetId = editingCampaign.id;
      } else {
        setStatusMsg("Saving validated campaign brief...");
        const created = await api.createCampaign(buildPayload());
        targetId = created.id;
      }
      setStatusMsg("Running Trend Scout, Influencer Intel, Campaign Auditor, and MILP Planner...");
      await api.generatePlan(targetId);
      setStatusMsg(null);
      onPlanGenerated(targetId);
    } catch (err: any) {
      setError(formatApiError(err, undefined) || "Failed to generate campaign plan.");
      setStatusMsg(null);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="mx-auto max-w-3xl rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
      <div className="mb-6 flex items-center justify-between border-b border-slate-100 pb-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900">
            {isEdit ? `Edit Campaign #${editingCampaign?.id}` : "Create AI Campaign Plan"}
          </h2>
          <p className="text-xs text-slate-500">
            Step {step} of 5 • {isEdit ? "Updates existing campaign & preserves prior plan versions" : "Configure your campaign brief, target audience, budget, and creator count"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isEdit && onCancelEdit && (
            <button onClick={onCancelEdit} className="rounded-lg border border-slate-200 px-3 py-1 text-xs font-semibold text-slate-600 hover:bg-slate-50">
              Cancel
            </button>
          )}
          <div className="flex gap-1.5">
            {[1, 2, 3, 4, 5].map((s) => (
              <span key={s} className={`h-2 w-6 rounded-full ${s <= step ? "coral-gradient" : "bg-slate-200"}`} />
            ))}
          </div>
        </div>
      </div>

      {error && <div className="mb-5 rounded-xl bg-rose-50 p-3.5 text-sm font-medium text-rose-700">{error}</div>}

      {step === 1 && (
        <div className="space-y-4">
          <h3 className="font-bold text-slate-900">Step 1: Campaign Details</h3>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Campaign Name</label>
            <input value={campaignName} onChange={(e) => setCampaignName(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Brand / Product Description</label>
            <textarea rows={2} value={brandDesc} onChange={(e) => setBrandDesc(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Campaign Objective</label>
              <select value={objective} onChange={(e) => setObjective(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm">
                {OBJECTIVES.map((o) => <option key={o}>{o}</option>)}
              </select>
              {objective === "Other" && (
                <input value={customObjective} onChange={(e) => setCustomObjective(e.target.value)} placeholder="Specify objective" className="mt-2 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm" />
              )}
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Primary Domain / Niche</label>
              <select value={domain} onChange={(e) => handleDomainChange(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm">
                {DOMAINS.map((d) => <option key={d}>{d}</option>)}
              </select>
              {domain === "Fashion" && (
                <p className="mt-1 text-[11px] text-amber-700">
                  No primary-label Fashion creator exists in the dataset; matched via historical Fashion/style/outfit posts & adjacent Beauty/Lifestyle creators.
                </p>
              )}
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Specific Niche / Industry Focus (Optional)</label>
            <input
              value={nicheFocus}
              onChange={(e) => setNicheFocus(e.target.value)}
              placeholder={domain === "Technology" ? "e.g., Electric mobility, AI automation, Smartphones, Robotics, Gaming hardware" : "e.g., specific product, industry, or sub-niche"}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm"
            />
            <p className="mt-1 text-[11px] text-slate-500">Niche focus is preserved independently so the broad primary domain does not override your actual product category.</p>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Campaign Description</label>
            <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="space-y-4">
          <h3 className="font-bold text-slate-900">Step 2: Target Audience & Topics</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Target Age Group (Brief Context)</label>
              <input value={ageGroup} onChange={(e) => setAgeGroup(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Target Location</label>
              <input value={location} onChange={(e) => setLocation(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
            </div>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Target Audience Description</label>
            <input value={audienceDesc} onChange={(e) => setAudienceDesc(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Relevant Topics (comma-separated)</label>
            <input value={topicsText} onChange={(e) => setTopicsText(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Topics / Content to Avoid (comma-separated)</label>
            <input value={avoidText} onChange={(e) => setAvoidText(e.target.value)} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="space-y-4">
          <h3 className="font-bold text-slate-900">Step 3: Budget & Constraints</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Total Campaign Budget (INR)</label>
              <input type="number" min={50000} step={10000} value={budgetInr} onChange={(e) => setBudgetInr(Number(e.target.value))} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
              <p className="mt-1 text-[11px] text-slate-500">Reference IITG evaluation budget: ₹10,00,000</p>
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Platform</label>
              <input disabled value="YouTube" className="mt-1 w-full rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-sm text-slate-600" />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-slate-700">Max Posts per Creator (1–3)</label>
              <input type="number" min={1} max={3} value={maxPosts} onChange={(e) => setMaxPosts(Number(e.target.value))} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700">Campaign Duration (Days)</label>
              <input type="number" min={7} max={90} value={durationDays} onChange={(e) => setDurationDays(Number(e.target.value))} className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm" />
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
            <label htmlFor="num-creators-input" className="block text-sm font-semibold text-slate-800">
              Number of Creators (Required)
            </label>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Specify the exact number of creators to include (minimum 4, maximum {maxAllowedCreators} eligible creators available). Enforced by MILP optimiser.
            </p>
            <input
              id="num-creators-input"
              type="number"
              required
              min={4}
              max={maxAllowedCreators}
              value={Number.isFinite(maxCreators) ? maxCreators : ""}
              onChange={(e) => setMaxCreators(Number(e.target.value))}
              className="mt-2 w-40 rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm"
            />
            {(!Number.isInteger(maxCreators) || maxCreators < 4 || maxCreators > maxAllowedCreators) && (
              <p className="mt-1.5 text-xs font-medium text-rose-600">
                Please enter a whole number between 4 and {maxAllowedCreators}.
              </p>
            )}
          </div>
        </div>
      )}

      {step === 4 && (
        <div className="space-y-3 text-sm">
          <h3 className="font-bold text-slate-900">Step 4: Review Campaign Brief</h3>
          <div className="grid gap-3 rounded-xl border border-slate-200 bg-slate-50 p-4 sm:grid-cols-2">
            <div><span className="text-xs text-slate-500">Campaign</span><p className="font-semibold">{campaignName}</p></div>
            <div><span className="text-xs text-slate-500">Objective</span><p className="font-semibold">{resolvedObjective}</p></div>
            <div><span className="text-xs text-slate-500">Domain & Topics</span><p className="font-semibold">{domain} ({topics.join(", ")})</p></div>
            <div><span className="text-xs text-slate-500">Budget</span><p className="font-semibold">₹{Number(budgetInr).toLocaleString("en-IN")}</p></div>
            <div><span className="text-xs text-slate-500">Avoid Terms</span><p className="font-semibold">{avoid.join(", ") || "None"}</p></div>
            <div><span className="text-xs text-slate-500">Platform & Duration</span><p className="font-semibold">YouTube • {maxCreators} creators • {durationDays} days • ≤{maxPosts} posts/creator</p></div>
          </div>
        </div>
      )}

      {step === 5 && (
        <div className="py-6 text-center">
          <div className="coral-gradient mx-auto flex h-14 w-14 items-center justify-center rounded-2xl text-white shadow-md">
            {running ? <Loader2 className="h-7 w-7 animate-spin" /> : <Sparkles className="h-7 w-7" />}
          </div>
          <h3 className="mt-4 text-lg font-bold text-slate-900">
            {isEdit ? "Save Changes & Optionally Regenerate New Plan Version" : "Ready to Run Specialized AI Agents & MILP Planner"}
          </h3>
          <p className="mx-auto mt-2 max-w-md text-sm text-slate-600">
            {statusMsg || (isEdit ? "Previous plans are preserved as historical versions. Choose Save Only or Save & Regenerate." : "Evaluate all eligible creators with Trend Scout, Influencer Intel, and Campaign Auditor.")}
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            {isEdit && (
              <button disabled={running} onClick={handleSaveOnly} className="rounded-xl border border-slate-200 bg-white px-5 py-3 text-sm font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-60">
                Save Changes Only
              </button>
            )}
            <button
              disabled={running}
              onClick={handleGenerate}
              className="coral-gradient inline-flex items-center gap-2 rounded-xl px-7 py-3 text-sm font-semibold text-white shadow-md transition hover:opacity-95 disabled:opacity-60"
            >
              {running ? "Executing AI Pipeline..." : isEdit ? "Save & Regenerate New Plan Version" : "Generate AI Spending Plan"}
            </button>
          </div>
        </div>
      )}

      <div className="mt-8 flex items-center justify-between border-t border-slate-100 pt-4">
        <button
          disabled={step === 1 || running}
          onClick={() => setStep((s) => Math.max(1, s - 1))}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 disabled:opacity-40"
        >
          <ArrowLeft className="h-4 w-4" /> Back
        </button>
        {step < 5 && (
          <button
            onClick={() => {
              if (step === 1 && !campaignName.trim()) {
                setError("Campaign Name is required.");
                return;
              }
              if (step === 2 && topics.length === 0) {
                setError("Please enter at least one relevant topic or specific niche focus.");
                return;
              }
              if (step === 3 && (!Number.isInteger(maxCreators) || maxCreators < 4 || maxCreators > maxAllowedCreators)) {
                setError(`Number of Creators is required and must be a whole number between 4 and ${maxAllowedCreators}.`);
                return;
              }
              setError(null);
              setStep((s) => Math.min(5, s + 1));
            }}
            className="coral-gradient inline-flex items-center gap-1.5 rounded-xl px-5 py-2 text-sm font-semibold text-white"
          >
            Next <ArrowRight className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );
};
