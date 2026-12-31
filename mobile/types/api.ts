/**
 * TypeScript API contract matching PRD.md + Wave 1 owner audit reconciliation
 * (nullable page_number / verbatim_quote, optional metadata flags, locked StatusBadge union).
 */

export type DocType = 'shop_lease' | 'supplier_quote';

export type BusinessProfile =
  | 'udyam_micro'
  | 'udyam_small'
  | 'udyam_medium'
  | 'trader_unregistered';

export type Language = 'en' | 'kn';

export type ProblemQuadrant =
  | 'top_left'
  | 'top_right'
  | 'bottom_left'
  | 'bottom_right'
  | 'full_page';

export type FindingCategory = 'walk_away_trap' | 'missing_clause' | 'negotiate';

export type StatusBadge = 'critical' | 'warning' | 'safe';

export type ConfidenceLevel = 'high' | 'medium' | 'low' | 'missing';

export interface FieldConfidence {
  field_name: string;
  label_en: string;
  label_kn: string;
  level: ConfidenceLevel;
  source: 'printed' | 'handwritten' | 'not_found' | 'unclear';
  value_present: boolean;
  needs_review: boolean;
  reason_en: string | null;
  reason_kn: string | null;
}

export interface CostAdjustment {
  field: string;
  kind: 'override' | 'add_on' | 'gst' | 'assumed_financing' | 'principal_override';
  label_en: string;
  label_kn: string;
  printed_amount: number;
  effective_amount: number;
  delta: number;
  is_override: boolean;
  is_assumed: boolean;
  included_in_total: boolean;
  basis_en: string | null;
  basis_kn: string | null;
}

/** Normalized [y_min, x_min, y_max, x_max] coordinates in 0..1000 range. */
export type BBox = [number, number, number, number];

export interface LegibilityResponse {
  is_legible: boolean;
  blur_score: number;
  brightness_score: number;
  problem_quadrant: ProblemQuadrant | null;
  message_en: string;
  message_kn: string;
}

export interface CostAddOn {
  label: string;
  amount: number;
}

/**
 * For shop_lease, printed_monthly_cost / true_monthly_cost hold monthly figures.
 * For one-off supplier_quote, they hold total quote value (do NOT label as "/mo").
 */
export interface CostBreakdown {
  printed_monthly_cost: number;
  true_monthly_cost: number;
  currency: 'INR';
  add_ons: CostAddOn[];
  printed_base_amount?: number | null;
  effective_base_amount?: number | null;
  monthly_cash_outflow?: number | null;
  effective_deposit_amount?: number | null;
  deposit_opportunity_cost_monthly?: number | null;
  deposit_opportunity_cost_annual_rate?: number | null;
  adjustments?: CostAdjustment[];
}

export interface Finding {
  id: string;
  category: FindingCategory;
  is_omission: boolean;
  title_en: string;
  title_kn: string;
  summary_en: string;
  summary_kn: string;
  explanation_en: string;
  explanation_kn: string;
  page_number: number | null;
  verbatim_quote: string | null;
  bbox: BBox | null;
  statutory_ref: string | null;
  counter_offer_en: string;
  counter_offer_kn: string;
  audio_url: string | null;
  is_handwritten_override?: boolean;
  needs_human_review?: boolean;
  confidence_level?: ConfidenceLevel | null;
}

export interface ScanReport {
  id: string;
  device_id: string;
  title: string;
  doc_type: DocType;
  business_profile: BusinessProfile;
  created_at: string;
  image_urls: string[];
  audio_summary_url: string | null;
  audio_summary_text_en: string;
  audio_summary_text_kn: string;
  cost_breakdown: CostBreakdown;
  findings: Finding[];
  field_confidences?: FieldConfidence[];
}

export interface ScanSummary {
  id: string;
  title: string;
  doc_type: DocType;
  created_at: string;
  walk_away_count: number;
  missing_count: number;
  true_monthly_cost: number;
  status_badge: StatusBadge;
}

/* -------------------------------------------------------------------------- */
/* Local UI-only types (not part of the backend JSON wire contract)           */
/* -------------------------------------------------------------------------- */

export type ReportFilterTab = 'all' | 'walk_away_trap' | 'missing_clause';

export type HistoryDocFilter = 'all' | DocType;

export type LegibilityCheckStatus = 'idle' | 'checking' | 'done' | 'error';

export interface CapturedPage {
  id: string;
  pageNumber: number;
  uri: string | null;
  isDemoSheet: boolean;
  legibility: LegibilityResponse;
  width?: number;
  height?: number;
  mimeType?: string;
  fileName?: string;
  legibilityStatus?: LegibilityCheckStatus;
  legibilityError?: string | null;
}
