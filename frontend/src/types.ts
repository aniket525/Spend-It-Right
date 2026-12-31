export interface UserSubscription {
  plan: string;
  status: string;
  trial_start?: string | null;
  trial_end?: string | null;
  days_remaining?: number | null;
  renewal_date?: string | null;
  ai_ops_limit: number;
  ai_ops_used: number;
  ai_ops_remaining?: number;
}

export interface UserPreferences {
  theme: "light" | "dark";
  email_notifications: boolean;
  default_budget_inr: number;
  default_duration_days: number;
}

export interface User {
  id: number;
  name: string;
  email: string;
  role: string;
  company?: string;
  email_verified?: boolean;
  preferences?: UserPreferences;
  created_at?: string | null;
  subscription: UserSubscription;
}

export interface Campaign {
  id: number;
  campaign_name: string;
  brand_description: string;
  objective: string;
  domain: string;
  description: string;
  target_age_group: string;
  target_location: string;
  target_audience: string;
  topics: string[];
  avoid: string[];
  budget_inr: number;
  max_creators: number | null;
  max_posts_per_creator: number;
  duration_days: number;
  platform: string;
  status: string;
  needs_recalculation?: boolean;
  created_at: string;
}

export interface NicheEvidence {
  matched?: boolean;
  audit_status?: string;
  niche_tier?: string;
  primary_domain?: string;
  is_ev_mobility_niche?: boolean;
  videos_checked?: number;
  matching_videos?: number;
  relevant_video_count?: number;
  match_ratio?: number;
  matched_terms?: string[];
  distinct_signals?: number;
  strong_phrase_hits?: string[];
  sample_matching_titles?: string[];
  relevant_video_titles?: string[];
  score?: number;
  classification_reason?: string;
  reason?: string;
}

export interface SelectedCreator {
  channel_id: string;
  creator_name: string;
  domain: string;
  subscribers: number;
  rate_card_band: string;
  price_per_post: number;
  benchmark_price_inr?: number;
  estimated_price_inr?: number;
  price_range_low_inr?: number;
  price_range_high_inr?: number;
  pricing_confidence?: string;
  pricing_explanation?: string;
  pricing_disclaimer?: string;
  posts_bought: number;
  total_cost: number;
  usual_views: number;
  expected_views: number;
  low_80_views: number;
  high_80_views: number;
  trust_score: number;
  trust_category: string;
  anomalies: string[];
  trend_boost: number;
  trend_diagnostics?: {
    matched_topics: { topic_id: string; topic_name: string; hit_count: number; predicted_growth: number }[];
    matched_growth: number;
    trend_boost: number;
    reason: string;
  };
  utility_per_post: number;
  selection_reason: string;
  // Strict niche relevance evidence (optional for backwards compatibility)
  niche_evidence?: NicheEvidence | null;
  topic_match_types?: string[];
  topic_match_reason?: string | null;
  // Influencer Intel v1/v2 transparency & reliability fields (optional for backwards compatibility)
  predicted_relative_perf?: number | null;
  model_used?: string | null;
  eligible_previous_post_count?: number | null;
  reliability_tier?: string | null;
  history_disclosure?: string | null;
  predicted_result?: number | null;
  low_80?: number | null;
  high_80?: number | null;
  duration_source?: string | null;
}

export interface CampaignPlan {
  id: number;
  campaign_id: number;
  version: number;
  feasible: boolean;
  status_reason: string;
  prediction_date: string;
  total_budget: number;
  total_expenditure: number;
  remaining_budget: number;
  selected_creators: SelectedCreator[];
  strongest_rejected_candidates: SelectedCreator[];
  sample_rejected_reasons: {
    channel_id: string;
    creator_name: string;
    domain?: string;
    stage?: string;
    reason: string;
    niche_evidence?: NicheEvidence | null;
  }[];
  summary_metrics: {
    selected_count: number;
    total_posts: number;
    total_expected_views: number;
    total_low_80_views: number;
    total_high_80_views: number;
    total_objective_value: number;
    route_counts?: Record<string, number>;
  };
  agent_insights: {
    trend_scout?: { horizon: string; eligible_topics_count: number; top_growing_topics: any[] };
    influencer_intel?: {
      target: string;
      total_expected_views: number;
      interval_80: number[];
      v2_router_enabled?: boolean;
      route_counts?: Record<string, number>;
    };
    campaign_auditor?: {
      pre_rejected_count: number;
      recency_rejected_count?: number;
      history_rejected_count?: number;
      topic_rejected_count?: number;
      auditor_rejected_count?: number;
      final_eligible_count?: number;
      low_trust_threshold: number;
    };
    pricing_policy?: string;
    domain_coverage_note?: string | null;
    disagreements_and_resolutions?: string[];
    fallback_note?: string | null;
  };
  explanation: string;
  approval_status: string;
  approved_at: string | null;
  timings: { planner_time_ms: number; llm_time_ms?: number; total_plan_time_ms: number };
  llm_usage: { provider: string; model: string; fallback_used?: boolean; total_tokens: number | null; api_cost_usd: number | null };
  created_at: string;
}

export interface CheckoutSession {
  transaction_id: string;
  order_id: string;
  plan: string;
  plan_name: string;
  billing_cycle: string;
  features: string[];
  base_amount_inr: number;
  gst_rate: number;
  gst_amount_inr: number;
  total_payable_inr: number;
  currency: string;
  payment_mode: string;
}
