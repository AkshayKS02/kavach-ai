import type { LegibilityResponse, ScanReport, ScanSummary } from '../types/api';
import { computeStatusBadge } from '../utils/status';

/**
 * Placeholder anonymous device identifier used in mock mode (Task 2).
 * Task 5 (`mobile-backend-wire`) replaces this with persisted expo-crypto + AsyncStorage ID.
 */
export const MOCK_DEVICE_ID = 'device-demo-local';

export const MOCK_LEGIBILITY_BLURRY: LegibilityResponse = {
  is_legible: false,
  blur_score: 42.5,
  brightness_score: 118.0,
  problem_quadrant: 'bottom_right',
  message_en: 'Bottom-right region is blurry — retake clearly before scanning.',
  message_kn: 'ಕೆಳ-ಬಲ ಭಾಗ ಮಸುಕಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ.',
};

export const MOCK_LEGIBILITY_CLEAR: LegibilityResponse = {
  is_legible: true,
  blur_score: 196.4,
  brightness_score: 142.0,
  problem_quadrant: null,
  message_en: 'Page is sharp and readable.',
  message_kn: 'ಪುಟ ಸ್ಪಷ್ಟವಾಗಿದೆ ಮತ್ತು ಓದಲು ಸಿದ್ಧವಾಗಿದೆ.',
};

const now = Date.now();
const HOUR = 60 * 60 * 1000;
const DAY = 24 * HOUR;

/**
 * Realistic offline ScanReport fixtures matching PRD.md Locked API Contract exactly.
 * Handwritten override notes and omission anchor quotes are preserved inside standard fields
 * so wire compatibility with the backend Pydantic schemas remains intact.
 */
export const MOCK_SCAN_REPORTS: ScanReport[] = [
  {
    id: 'scan-jayanagar-bakery',
    device_id: MOCK_DEVICE_ID,
    title: 'Jayanagar Bakery Shop Lease',
    doc_type: 'shop_lease',
    business_profile: 'udyam_micro',
    created_at: new Date(now - 2 * HOUR).toISOString(),
    image_urls: [],
    audio_summary_url: null,
    audio_summary_text_en:
      'Warning: This shop lease shows ₹25,000 rent (handwritten override from ₹22,000), but your true monthly cost is ₹31,000 after ₹3,500 maintenance and ₹2,500 locked deposit cost (12%/yr on ₹2,50,000). We found 2 walk-away traps and 3 missing clauses. Ask for a 15-day deposit refund deadline before signing.',
    audio_summary_text_kn:
      'ಎಚ್ಚರಿಕೆ: ಈ ಅಂಗಡಿ ಬಾಡಿಗೆ ಒಪ್ಪಂದದಲ್ಲಿ ₹25,000 ಬಾಡಿಗೆ (ಕೈಬರಹದಲ್ಲಿ ₹22,000 ರಿಂದ ತಿದ್ದುಪಡಿ) ತೋರಿಸಲಾಗಿದೆ, ಆದರೆ ₹3,500 ನಿರ್ವಹಣಾ ಶುಲ್ಕ ಮತ್ತು ₹2,500 ಠೇವಣಿ ಬಡ್ಡಿ ವೆಚ್ಚ (₹2,50,000 ಮೇಲೆ ವಾರ್ಷಿಕ 12%) ಸೇರಿದರೆ ನಿಜವಾದ ಮಾಸಿಕ ವೆಚ್ಚ ₹31,000 ಆಗುತ್ತದೆ. 2 ದೊಡ್ಡ ಅಪಾಯಗಳು ಮತ್ತು 3 ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳು ಕಂಡುಬಂದಿವೆ. ಸಹಿ ಹಾಕುವ ಮೊದಲು 15 ದಿನಗಳ ಠೇವಣಿ ಮರುಪಾವತಿ ನಿಯಮ ಸೇರಿಸಲು ಕೇಳಿ.',
    cost_breakdown: {
      printed_monthly_cost: 25000,
      true_monthly_cost: 31000,
      currency: 'INR',
      add_ons: [
        { label: '+₹3,500 CAM', amount: 3500 },
        { label: '+₹2,500 locked deposit cost', amount: 2500 },
      ],
    },
    findings: [
      {
        id: 'finding-lease-1',
        category: 'walk_away_trap',
        is_omission: false,
        title_en: 'Unilateral Deposit Forfeiture',
        title_kn: 'ಏಕಪಕ್ಷೀಯ ಠೇವಣಿ ಕಡಿತ',
        summary_en: 'Landlord can deduct arbitrary painting & repair charges.',
        summary_kn: 'ಮಾಲೀಕರು ಮನಬಂದಂತೆ ಬಣ್ಣ ಮತ್ತು ದುರಸ್ತಿ ವೆಚ್ಚ ಕಡಿತಗೊಳಿಸಬಹುದು.',
        explanation_en:
          'Clause 6 gives the landlord sole discretion to deduct damages from your ₹2,50,000 security deposit. Without itemized bills or normal wear-and-tear protection, you could lose a large portion of your deposit when moving out.',
        explanation_kn:
          'ಷರತ್ತು 6 ರ ಪ್ರಕಾರ ಮಾಲೀಕರು ತಮ್ಮ ಇಚ್ಛೆಯಂತೆ ನಿಮ್ಮ ₹2,50,000 ಠೇವಣಿಯಿಂದ ದುರಸ್ತಿ ವೆಚ್ಚ ಕಡಿತಗೊಳಿಸಬಹುದು. ಲಿಖಿತ ಬಿಲ್ ಅಥವಾ ಸಾಮಾನ್ಯ ಸವೆತದ ರಕ್ಷಣೆ ಇಲ್ಲದಿದ್ದರೆ ಅಂಗಡಿ ಖಾಲಿ ಮಾಡುವಾಗ ದೊಡ್ಡ ಮೊತ್ತ ಕಳೆದುಕೊಳ್ಳುವ ಅಪಾಯವಿದೆ.',
        page_number: 1,
        verbatim_quote:
          '6. Security Deposit: The Lessee shall pay Rs. 2,50,000/- as interest-free deposit, to be adjusted against damages at Lessor’s sole discretion upon vacating.',
        bbox: [290, 62, 470, 938],
        statutory_ref: null,
        counter_offer_en:
          'Sir, I am ready to sign the lease. Could we clarify in Clause 6 that deductions from the ₹2,50,000 deposit will only cover actual repair bills beyond normal wear and tear?',
        counter_offer_kn:
          'ಸರ್, ನಾನು ಒಪ್ಪಂದಕ್ಕೆ ಸಹಿ ಹಾಕಲು ಸಿದ್ಧನಿದ್ದೇನೆ. ಷರತ್ತು 6 ರಲ್ಲಿ ₹2,50,000 ಠೇವಣಿಯಿಂದ ಸಾಮಾನ್ಯ ಸವೆತವನ್ನು ಹೊರತುಪಡಿಸಿ, ನಿಜವಾದ ಬಿಲ್ ಇರುವ ದುರಸ್ತಿಗೆ ಮಾತ್ರ ಕಡಿತ ಮಾಡಲಾಗುವುದು ಎಂದು ಸೇರಿಸಬಹುದೇ?',
        audio_url: null,
      },
      {
        id: 'finding-lease-2',
        category: 'missing_clause',
        is_omission: true,
        title_en: 'No Deposit Refund Timeline',
        title_kn: 'ಠೇವಣಿ ಮರುಪಾವತಿ ಅವಧಿ ಇಲ್ಲ',
        summary_en: 'Agreement does not state when ₹2,50,000 returns after vacating.',
        summary_kn: 'ಅಂಗಡಿ ಖಾಲಿ ಮಾಡಿದ ನಂತರ ₹2,50,000 ಯಾವಾಗ ಹಿಂತಿರುಗುತ್ತದೆ ಎಂದು ಬರೆದಿಲ್ಲ.',
        explanation_en:
          'Related Clause 6 mentions the ₹2,50,000 deposit (note: Clause 3 also shows a handwritten rent override from ₹22,000 to ₹25,000), but sets no deadline for returning your money after key handover. Without a clear 15-day refund limit, your cash can stay locked indefinitely.',
        explanation_kn:
          'ಸಂಬಂಧಿತ ಷರತ್ತು 6 ₹2,50,000 ಠೇವಣಿಯ ಬಗ್ಗೆ ಹೇಳುತ್ತದೆ (ಗಮನಿಸಿ: ಷರತ್ತು 3 ರಲ್ಲಿ ಬಾಡಿಗೆ ₹22,000 ರಿಂದ ₹25,000 ಕ್ಕೆ ಕೈಬರಹದಲ್ಲಿ ಬದಲಾಯಿಸಲಾಗಿದೆ), ಆದರೆ ಕೀ ಹಿಂದಿರುಗಿಸಿದ ನಂತರ ಹಣ ಮರಳಿಸುವ ದಿನಾಂಕವಿಲ್ಲ. 15 ದಿನಗಳ ಸ್ಪಷ್ಟ ಮಿತಿ ಇಲ್ಲದಿದ್ದರೆ ನಿಮ್ಮ ಹಣ ಸಿಕ್ಕಿಹಾಕಿಕೊಳ್ಳಬಹುದು.',
        page_number: 1,
        verbatim_quote:
          '6. Security Deposit: The Lessee shall pay Rs. 2,50,000/- as interest-free deposit, to be adjusted against damages at Lessor’s sole discretion upon vacating.',
        bbox: [560, 62, 745, 938],
        statutory_ref: null,
        counter_offer_en:
          'Sir, I am ready to sign the agreement. Just so there is clarity for both of us, can we add one line stating the ₹2.5L deposit will be returned within 15 days of key handover?',
        counter_offer_kn:
          'ಸರ್, ನಾನು ಒಪ್ಪಂದಕ್ಕೆ ಸಹಿ ಹಾಕಲು ಸಿದ್ಧನಿದ್ದೇನೆ. ಇಬ್ಬರಿಗೂ ಸ್ಪಷ್ಟತೆ ಇರಲು, ಕೀ ಹಸ್ತಾಂತರಿಸಿದ 15 ದಿನಗಳೊಳಗೆ ₹2.5 ಲಕ್ಷ ಠೇವಣಿ ಹಿಂತಿರುಗಿಸಲಾಗುವುದು ಎಂದು ಒಂದು ಸಾಲು ಸೇರಿಸಬಹುದೇ?',
        audio_url: null,
      },
      {
        id: 'finding-lease-3',
        category: 'walk_away_trap',
        is_omission: false,
        title_en: '15% Annual Rent Escalation',
        title_kn: 'ವಾರ್ಷಿಕ 15% ಬಾಡಿಗೆ ಹೆಚ್ಚಳ',
        summary_en: 'Rent jumps 15% on renewal, above the typical 5–10% range.',
        summary_kn: 'ನವೀಕರಣದ ವೇಳೆ ಬಾಡಿಗೆ 15% ಹೆಚ್ಚಾಗುತ್ತದೆ (ಸಾಮಾನ್ಯವಾಗಿ 5–10%).',
        explanation_en:
          'Clause 3 sets ₹25,000 monthly rent (handwritten override over printed ₹22,000) with a 15% yearly increase at renewal. At 15% per year, monthly rent rises to ₹28,750 in year 2 and ₹33,063 in year 3 before CAM.',
        explanation_kn:
          'ಷರತ್ತು 3 ರಲ್ಲಿ ಮಾಸಿಕ ಬಾಡಿಗೆ ₹25,000 (ಮುದ್ರಿತ ₹22,000 ಮೇಲೆ ಕೈಬರಹ ತಿದ್ದುಪಡಿ) ಮತ್ತು ಪ್ರತಿ ವರ್ಷ 15% ಹೆಚ್ಚಳ ಎಂದು ಬರೆದಿದೆ. ಹೀಗಾದರೆ 2ನೇ ವರ್ಷಕ್ಕೆ ₹28,750 ಹಾಗೂ 3ನೇ ವರ್ಷಕ್ಕೆ ₹33,063 ಆಗುತ್ತದೆ.',
        page_number: 2,
        verbatim_quote:
          '3. Monthly Rent: Rs. 25,000/- [handwritten over printed Rs. 22,000/-] with 15% escalation upon renewal every 11 months.',
        bbox: [220, 62, 390, 938],
        statutory_ref: null,
        is_handwritten_override: true,
        counter_offer_en:
          'Sir, since we are taking a long-term view for the bakery, could we cap the renewal escalation at 7% instead of 15% and initial both sides next to the updated ₹25,000 figure?',
        counter_offer_kn:
          'ಸರ್, ನಾವು ದೀರ್ಘಕಾಲ ಅಂಗಡಿ ನಡೆಸಲು ಬಯಸುತ್ತೇವೆ. ವಾರ್ಷಿಕ ಬಾಡಿಗೆ ಹೆಚ್ಚಳವನ್ನು 15% ಬದಲಿಗೆ 7% ಕ್ಕೆ ಮಿತಿಗೊಳಿಸಿ, ತಿದ್ದುಪಡಿ ಮಾಡಿದ ₹25,000 ಪಕ್ಕ ಇಬ್ಬರೂ ಸಹಿ ಹಾಕಬಹುದೇ?',
        audio_url: null,
      },
      {
        id: 'finding-lease-4',
        category: 'missing_clause',
        is_omission: true,
        title_en: 'Missing BESCOM Sub-Meter Terms',
        title_kn: 'BESCOM ಸಬ್-ಮೀಟರ್ ನಿಯಮ ಇಲ್ಲ',
        summary_en: 'No unit rate, billing proof, or reading handover rule stated.',
        summary_kn: 'ವಿದ್ಯುತ್ ದರ, ಬಿಲ್ ಪುರಾವೆ ಅಥವಾ ಮೀಟರ್ ರೀಡಿಂಗ್ ನಿಯಮ ಉಲ್ಲೇಖಿಸಿಲ್ಲ.',
        explanation_en:
          'Commercial bakeries use heavy ovens and refrigeration. Without stating actual BESCOM tariff billing and opening meter reading, disputes over inflated electricity charges are common.',
        explanation_kn:
          'ಬೇಕರಿಗೆ ಹೆಚ್ಚಿನ ವಿದ್ಯುತ್ ಬಳಕೆ ಇರುತ್ತದೆ. ನೈಜ BESCOM ಬಿಲ್ ದರ ಮತ್ತು ಆರಂಭಿಕ ಮೀಟರ್ ರೀಡಿಂಗ್ ಬರೆಯದಿದ್ದರೆ ಹೆಚ್ಚುವರಿ ವಿದ್ಯುತ್ ಶುಲ್ಕದ ವಿವಾದ ಬರಬಹುದು.',
        page_number: 2,
        verbatim_quote: null,
        bbox: null,
        statutory_ref: null,
        counter_offer_en:
          'Sir, can we record the opening BESCOM meter reading on handover day and mention that electricity is payable at actual BESCOM bill rates?',
        counter_offer_kn:
          'ಸರ್, ಅಂಗಡಿ ಪಡೆಯುವ ದಿನದ BESCOM ಮೀಟರ್ ರೀಡಿಂಗ್ ಬರೆದು, ನೈಜ ಬಿಲ್ ದರದಂತೆ ವಿದ್ಯುತ್ ಶುಲ್ಕ ಪಾವತಿಸುವುದಾಗಿ ಸೇರಿಸಬಹುದೇ?',
        audio_url: null,
      },
      {
        id: 'finding-lease-5',
        category: 'missing_clause',
        is_omission: true,
        title_en: 'Silent on GST Inclusivity',
        title_kn: 'GST ಒಳಗೊಂಡಿದೆಯೇ ಎಂದು ಸ್ಪಷ್ಟವಿಲ್ಲ',
        summary_en: 'Does not specify whether ₹25,000 rent includes or excludes GST.',
        summary_kn: '₹25,000 ಬಾಡಿಗೆಯಲ್ಲಿ GST ಸೇರಿದೆಯೇ ಅಥವಾ ಪ್ರತ್ಯೇಕವೇ ಎಂದು ಬರೆದಿಲ್ಲ.',
        explanation_en:
          'The agreement does not say whether commercial GST applies or is already included in the stated rent. Clarifying this now prevents an unexpected GST invoice later (confirm GST status with your CA).',
        explanation_kn:
          'ಬಾಡಿಗೆಗೆ GST ಅನ್ವಯಿಸುತ್ತದೆಯೇ ಅಥವಾ ಸೇರಿದೆಯೇ ಎಂದು ಒಪ್ಪಂದದಲ್ಲಿ ಬರೆದಿಲ್ಲ. ಈಗಲೇ ಸ್ಪಷ್ಟಪಡಿಸಿಕೊಂಡರೆ ಮುಂದೆ ಅನಿರೀಕ್ಷಿತ GST ಬಿಲ್ ತಪ್ಪಿಸಬಹುದು (ನಿಮ್ಮ CA ಜೊತೆ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ).',
        page_number: 2,
        verbatim_quote: null,
        bbox: null,
        statutory_ref: null,
        needs_human_review: true,
        counter_offer_en:
          'Sir, just to avoid confusion on monthly bills, could we confirm in writing whether GST is applicable and if the ₹25,000 rent is inclusive or exclusive of GST?',
        counter_offer_kn:
          'ಸರ್, ಮಾಸಿಕ ಬಿಲ್‌ನಲ್ಲಿ ಗೊಂದಲ ತಪ್ಪಿಸಲು ₹25,000 ಬಾಡಿಗೆಗೆ GST ಸೇರಿದೆಯೇ ಅಥವಾ ಪ್ರತ್ಯೇಕವೇ ಎಂದು ಲಿಖಿತವಾಗಿ ಸ್ಪಷ್ಟಪಡಿಸಬಹುದೇ?',
        audio_url: null,
      },
    ],
  },
  {
    id: 'scan-sri-lakshmi',
    device_id: MOCK_DEVICE_ID,
    title: 'Sri Lakshmi Packaging Quote',
    doc_type: 'supplier_quote',
    business_profile: 'udyam_micro',
    created_at: new Date(now - 5 * HOUR).toISOString(),
    image_urls: [],
    audio_summary_url: null,
    audio_summary_text_en:
      'Commercial risk flag: Sri Lakshmi Packaging Quote specifies Net 90 payment terms and does not state GST inclusivity or a damaged-lot return window. Under MSMED Act Section 15, written payment terms with qualifying Micro or Small enterprise suppliers are capped at 45 days (15 days default if no written agreement exists). Confirm counterparty Udyam eligibility with your CA.',
    audio_summary_text_kn:
      'ವಾಣಿಜ್ಯ ಅಪಾಯ ಸೂಚನೆ: ಶ್ರೀ ಲಕ್ಷ್ಮಿ ಪ್ಯಾಕೇಜಿಂಗ್ ಕೊಟೇಶನ್‌ನಲ್ಲಿ Net 90 ಪಾವತಿ ಅವಧಿ ಇದೆ ಮತ್ತು GST ಅಥವಾ ಹಾನಿಯಾದ ಸರಕು ವಾಪಸ್ ನಿಯಮ ಇಲ್ಲ. MSMED ಸೆಕ್ಷನ್ 15 ರಡಿ ಅರ್ಹ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಪೂರೈಕೆದಾರರಿಗೆ ಲಿಖಿತ ಒಪ್ಪಂದದಲ್ಲೂ 45 ದಿನಗಳ ಮಿತಿ ಇದೆ (ಲಿಖಿತ ಒಪ್ಪಂದ ಇಲ್ಲದಿದ್ದರೆ 15 ದಿನ). ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ಅರ್ಹತೆಯನ್ನು ನಿಮ್ಮ CA ಜೊತೆ ಪರಿಶೀಲಿಸಿ.',
    cost_breakdown: {
      printed_monthly_cost: 42000,
      true_monthly_cost: 42000,
      currency: 'INR',
      add_ons: [],
    },
    findings: [
      {
        id: 'finding-quote-1',
        category: 'walk_away_trap',
        is_omission: false,
        title_en: 'Net 90 Payment Term Risk',
        title_kn: 'Net 90 ಪಾವತಿ ಅವಧಿಯ ಅಪಾಯ',
        summary_en: 'Exceeds the 45-day MSMED written cap if supplier qualifies — CA review advised.',
        summary_kn: 'ಪೂರೈಕೆದಾರರು ಅರ್ಹರಾಗಿದ್ದರೆ 45 ದಿನಗಳ MSMED ಮಿತಿಯನ್ನು ಮೀರುತ್ತದೆ — CA ಪರಿಶೀಲನೆ ಅಗತ್ಯ.',
        explanation_en:
          'Commercial risk flag (not legal or tax advice): Under MSMED Act, 2006 Sec 15, payment is due within 15 days from acceptance/deemed acceptance if no written agreement exists, or up to a strict 45-day cap with a written agreement. Under Income-tax Act, 2025 Sec 37(2)(g), buyer deduction deferral can apply when payable to qualifying registered Micro/Small manufacturers or service providers beyond Sec 15 timelines (Sec 16/23 compound-interest exposure may also arise). This quote does NOT clearly show supplier Udyam registration or manufacturer vs. trader status — flag for human/CA review before signing.',
        explanation_kn:
          'ವಾಣಿಜ್ಯ ಅಪಾಯ ಸೂಚನೆ (ಕಾನೂನು/ತೆರಿಗೆ ಸಲಹೆಯಲ್ಲ): MSMED ಕಾಯ್ದೆ 2006 ಸೆಕ್ಷನ್ 15 ರಡಿ ಲಿಖಿತ ಒಪ್ಪಂದ ಇಲ್ಲದಿದ್ದರೆ ಸರಕು ಸ್ವೀಕರಿಸಿದ 15 ದಿನಗಳೊಳಗೆ, ಲಿಖಿತ ಒಪ್ಪಂದವಿದ್ದರೆ ಗರಿಷ್ಠ 45 ದಿನಗಳೊಳಗೆ ಪಾವತಿ ಮಾಡಬೇಕು. ಆದಾಯ ತೆರಿಗೆ ಕಾಯ್ದೆ 2025 ಸೆಕ್ಷನ್ 37(2)(g) ಅಡಿ ಅರ್ಹ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ತಯಾರಕರು ಅಥವಾ ಸೇವಾದಾತರಿಗೆ ತಡವಾದ ಪಾವತಿಗೆ ತೆರಿಗೆ ಕಡಿತ ಮುಂದೂಡಿಕೆ ಅನ್ವಯಿಸಬಹುದು. ಈ ಕೊಟೇಶನ್‌ನಲ್ಲಿ ಪೂರೈಕೆದಾರರ ಉದ್ಯಮ್ ನೋಂದಣಿ ಅಥವಾ ವ್ಯಾಪಾರಿ/ತಯಾರಕ ವಿವರ ಸ್ಪಷ್ಟವಾಗಿಲ್ಲ — ಸಹಿಗೂ ಮುನ್ನ CA ಪರಿಶೀಲಿಸಿ.',
        page_number: 1,
        verbatim_quote: 'Payment Terms: Net 90 days from invoice date. Late balance interest at 24% p.a.',
        bbox: [440, 62, 600, 938],
        statutory_ref: 'MSMED Act, 2006 Sec 15 · Income-tax Act, 2025 Sec 37(2)(g) — CA review advised',
        needs_human_review: true,
        counter_offer_en:
          'Sir, thank you for the quote. Could you confirm your Udyam registration status and update the payment term to Net 30 or Net 45 days from delivery acceptance so we stay compliant and aligned?',
        counter_offer_kn:
          'ಸರ್, ಕೊಟೇಶನ್‌ಗೆ ಧನ್ಯವಾದಗಳು. ದಯವಿಟ್ಟು ನಿಮ್ಮ ಉದ್ಯಮ್ ನೋಂದಣಿ ವಿವರ ಖಚಿತಪಡಿಸಿ, ಪಾವತಿ ಅವಧಿಯನ್ನು ಸರಕು ಸ್ವೀಕರಿಸಿದ 30 ಅಥವಾ 45 ದಿನಗಳಿಗೆ ಬದಲಾಯಿಸಬಹುದೇ?',
        audio_url: null,
      },
      {
        id: 'finding-quote-2',
        category: 'missing_clause',
        is_omission: true,
        title_en: 'GST Exclusivity Unspecified',
        title_kn: 'GST ಪ್ರತ್ಯೇಕವೇ ಎಂದು ಸ್ಪಷ್ಟವಿಲ್ಲ',
        summary_en: 'Quote shows ₹42,000 subtotal without stating if GST is extra or which rate applies.',
        summary_kn: '₹42,000 ಮೊತ್ತದಲ್ಲಿ GST ಸೇರಿದೆಯೇ ಅಥವಾ ಯಾವ ದರ ಅನ್ವಯಿಸುತ್ತದೆ ಎಂದು ಬರೆದಿಲ್ಲ.',
        explanation_en:
          'The quote lists a base amount of ₹42,000 without specifying whether GST is included or extra, or which HSN/GST rate applies. No GST has been added to the total above yet — confirm the final landed quote before placing your PO.',
        explanation_kn:
          'ಕೊಟೇಶನ್‌ನಲ್ಲಿ ₹42,000 ಮೂಲ ಮೊತ್ತ ಮಾತ್ರ ತೋರಿಸಲಾಗಿದೆ; GST ಸೇರಿದೆಯೇ ಅಥವಾ ಪ್ರತ್ಯೇಕವೇ ಹಾಗೂ ಯಾವ ದರ ಅನ್ವಯಿಸುತ್ತದೆ ಎಂದು ಸ್ಪಷ್ಟಪಡಿಸಿಲ್ಲ. ಮೇಲಿನ ಮೊತ್ತಕ್ಕೆ GST ಸೇರಿಸಲಾಗಿಲ್ಲ — PO ನೀಡುವ ಮೊದಲು ಅಂತಿಮ ಬೆಲೆ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ.',
        page_number: 1,
        verbatim_quote: 'Total Estimated Value: Rs. 42,000/- (Taxes as applicable at dispatch).',
        bbox: [650, 62, 780, 938],
        statutory_ref: null,
        counter_offer_en:
          'Sir, could you send the revised total including exact GST percentage and freight so we can confirm the final landed unit cost before placing the PO?',
        counter_offer_kn:
          'ಸರ್, PO ನೀಡುವ ಮೊದಲು GST ಶೇಕಡಾವಾರು ಮತ್ತು ಸಾಗಾಣಿಕೆ ವೆಚ್ಚ ಸೇರಿದ ಅಂತಿಮ ಒಟ್ಟು ಮೊತ್ತವನ್ನು ಕಳುಹಿಸಬಹುದೇ?',
        audio_url: null,
      },
      {
        id: 'finding-quote-3',
        category: 'missing_clause',
        is_omission: true,
        title_en: 'No Damaged-Lot Return Window',
        title_kn: 'ಹಾನಿಯಾದ ಸರಕು ವಾಪಸ್ ನಿಯಮ ಇಲ್ಲ',
        summary_en: 'No timeframe to report crushed boxes or printing defects.',
        summary_kn: 'ಹಾನಿಯಾದ ಬಾಕ್ಸ್ ಅಥವಾ ಮುದ್ರಣ ದೋಷ ತಿಳಿಸಲು ಯಾವುದೇ ಕಾಲಾವಕಾಶ ಬರೆದಿಲ್ಲ.',
        explanation_en:
          'Without a 5–7 day inspection and replacement clause after delivery, you may have to absorb losses for defective packaging lots.',
        explanation_kn:
          'ಸರಕು ತಲುಪಿದ 5–7 ದಿನಗಳೊಳಗೆ ದೋಷಪೂರಿತ ಸರಕು ಬದಲಾಯಿಸುವ ಷರತ್ತು ಇಲ್ಲದಿದ್ದರೆ ನಷ್ಟವನ್ನು ನೀವೇ ಭರಿಸಬೇಕಾಗಬಹುದು.',
        page_number: null,
        verbatim_quote: null,
        bbox: null,
        statutory_ref: null,
        counter_offer_en:
          'Sir, can we add a note allowing 5 business days after delivery to report any damaged or misprinted boxes for replacement?',
        counter_offer_kn:
          'ಸರ್, ಸರಕು ತಲುಪಿದ 5 ಕೆಲಸದ ದಿನಗಳೊಳಗೆ ಹಾನಿಯಾದ ಅಥವಾ ದೋಷಪೂರಿತ ಬಾಕ್ಸ್‌ಗಳನ್ನು ಬದಲಾಯಿಸಲು ತಿಳಿಸುವ ನಿಯಮ ಸೇರಿಸಬಹುದೇ?',
        audio_url: null,
      },
    ],
  },
  {
    id: 'scan-indiranagar-tailoring',
    device_id: MOCK_DEVICE_ID,
    title: 'Indiranagar Tailoring Unit',
    doc_type: 'shop_lease',
    business_profile: 'trader_unregistered',
    created_at: new Date(now - 1 * DAY - 3 * HOUR).toISOString(),
    image_urls: [],
    audio_summary_url: null,
    audio_summary_text_en:
      'Good news: No walk-away traps or missing required clauses were found in the Indiranagar Tailoring Unit lease. True monthly cost is ₹19,800 against ₹18,000 printed rent. One minor negotiation point is available on the mutual termination notice period.',
    audio_summary_text_kn:
      'ಒಳ್ಳೆಯ ಸುದ್ದಿ: ಇಂದಿರಾನಗರ ಟೈಲರಿಂಗ್ ಘಟಕದ ಒಪ್ಪಂದದಲ್ಲಿ ಯಾವುದೇ ದೊಡ್ಡ ಅಪಾಯ ಅಥವಾ ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳಿಲ್ಲ. ₹18,000 ಮುದ್ರಿತ ಬಾಡಿಗೆಗೆ ನಿಜವಾದ ವೆಚ್ಚ ₹19,800 ಆಗಿದೆ. ನೋಟಿಸ್ ಅವಧಿಯ ಬಗ್ಗೆ ಒಂದು ಸಣ್ಣ ಚರ್ಚಾ ಅಂಶವಿದೆ.',
    cost_breakdown: {
      printed_monthly_cost: 18000,
      true_monthly_cost: 19800,
      currency: 'INR',
      add_ons: [{ label: '+₹1,800 locked deposit cost', amount: 1800 }],
    },
    findings: [
      {
        id: 'finding-safe-1',
        category: 'negotiate',
        is_omission: false,
        title_en: 'Reduce Mutual Notice to 30 Days',
        title_kn: 'ನೋಟಿಸ್ ಅವಧಿಯನ್ನು 30 ದಿನಗಳಿಗೆ ಇಳಿಸಿ',
        summary_en: 'Mutual 60-day notice is fair, though 30 days adds flexibility.',
        summary_kn: 'ಇಬ್ಬರಿಗೂ 60 ದಿನಗಳ ನೋಟಿಸ್ ನ್ಯಾಯವಾಗಿದೆ; 30 ದಿನ ಇನ್ನಷ್ಟು ಸುಲಭವಾಗುತ್ತದೆ.',
        explanation_en:
          'This lease already includes a 15-day deposit refund deadline, BESCOM actuals, and 5% annual escalation. You can optionally ask to lower the mutual exit notice from 60 days to 30 days.',
        explanation_kn:
          'ಈ ಒಪ್ಪಂದದಲ್ಲಿ 15 ದಿನಗಳ ಠೇವಣಿ ಮರುಪಾವತಿ, ನೈಜ BESCOM ಬಿಲ್ ಮತ್ತು 5% ವಾರ್ಷಿಕ ಹೆಚ್ಚಳ ಈಗಾಗಲೇ ಇದೆ. ಬೇಕಿದ್ದರೆ ಇಬ್ಬರ ನೋಟಿಸ್ ಅವಧಿಯನ್ನು 60 ರಿಂದ 30 ದಿನಕ್ಕೆ ಇಳಿಸಲು ಕೇಳಬಹುದು.',
        page_number: 1,
        verbatim_quote: '9. Termination: Either party may terminate by giving 60 days prior written notice.',
        bbox: [490, 62, 645, 938],
        statutory_ref: null,
        counter_offer_en:
          'Sir, the agreement looks very fair overall. If convenient, could we keep the mutual notice period at 30 days instead of 60 days?',
        counter_offer_kn:
          'ಸರ್, ಒಪ್ಪಂದ ತುಂಬಾ ನ್ಯಾಯಸಮ್ಮತವಾಗಿದೆ. ಅನುಕೂಲವಿದ್ದರೆ ಇಬ್ಬರ ನೋಟಿಸ್ ಅವಧಿಯನ್ನು 60 ದಿನಗಳ ಬದಲಿಗೆ 30 ದಿನಗಳಿಗೆ ಇಡಬಹುದೇ?',
        audio_url: null,
      },
    ],
  },
];

export function deriveScanSummary(report: ScanReport): ScanSummary {
  const walkAwayCount = report.findings.filter((f) => f.category === 'walk_away_trap').length;
  const missingCount = report.findings.filter((f) => f.category === 'missing_clause').length;

  return {
    id: report.id,
    title: report.title,
    doc_type: report.doc_type,
    created_at: report.created_at,
    walk_away_count: walkAwayCount,
    missing_count: missingCount,
    true_monthly_cost: report.cost_breakdown.true_monthly_cost,
    status_badge: computeStatusBadge(report.findings),
  };
}

export const MOCK_SCAN_SUMMARIES: ScanSummary[] = MOCK_SCAN_REPORTS.map(deriveScanSummary);
