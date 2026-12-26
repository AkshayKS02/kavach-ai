/**
 * TypeScript API contract strictly matching PRD.md Locked API Contract.
 * Do NOT add undocumented fields to API response interfaces.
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

export interface CostBreakdown {
  printed_monthly_cost: number;
  true_monthly_cost: number;
  currency: 'INR';
  add_ons: CostAddOn[];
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
  page_number: number;
  verbatim_quote: string;
  bbox: BBox | null;
  statutory_ref: string | null;
  counter_offer_en: string;
  counter_offer_kn: string;
  audio_url: string | null;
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
}

export interface ScanSummary {
  id: string;
  title: string;
  doc_type: DocType;
  created_at: string;
  walk_away_count: number;
  missing_count: number;
  true_monthly_cost: number;
  status_badge: string;
}

/* -------------------------------------------------------------------------- */
/* Local UI-only types (not part of the backend JSON wire contract)           */
/* -------------------------------------------------------------------------- */

export type ReportFilterTab = 'all' | 'walk_away_trap' | 'missing_clause';

export type HistoryDocFilter = 'all' | DocType;

export interface CapturedPage {
  id: string;
  pageNumber: number;
  uri: string | null;
  isDemoSheet: boolean;
  legibility: LegibilityResponse;
}
