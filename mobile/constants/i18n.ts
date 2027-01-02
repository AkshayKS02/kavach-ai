import type { BusinessProfile, DocType, Language } from '../types/api';

export interface ProfileOption {
  value: BusinessProfile;
  labelEn: string;
  labelKn: string;
  shortEn: string;
  shortKn: string;
  helperEn: string;
  helperKn: string;
}

export const PROFILE_OPTIONS: ProfileOption[] = [
  {
    value: 'udyam_micro',
    labelEn: 'Udyam Micro Unit',
    labelKn: 'ಉದ್ಯಮ್ ಸೂಕ್ಷ್ಮ ಘಟಕ',
    shortEn: 'Udyam Micro',
    shortKn: 'ಉದ್ಯಮ್ ಸೂಕ್ಷ್ಮ',
    helperEn:
      'Used as context for screening. Statutory checks depend on supplier role & registration too.',
    helperKn:
      'ಪರಿಶೀಲನೆಗೆ ಸಂದರ್ಭವಾಗಿ ಬಳಸಲಾಗುತ್ತದೆ. ಕಾನೂನು ಅನ್ವಯವು ಪೂರೈಕೆದಾರರ ನೋಂದಣಿಯ ಮೇಲೆಯೂ ಅವಲಂಬಿತವಾಗಿದೆ.',
  },
  {
    value: 'udyam_small',
    labelEn: 'Udyam Small Enterprise',
    labelKn: 'ಉದ್ಯಮ್ ಸಣ್ಣ ಉದ್ಯಮ',
    shortEn: 'Udyam Small',
    shortKn: 'ಉದ್ಯಮ್ ಸಣ್ಣ',
    helperEn:
      'Helps frame payment-window and working-capital risk checks for your quotes and leases.',
    helperKn:
      'ನಿಮ್ಮ ಕೊಟೇಶನ್ ಮತ್ತು ಬಾಡಿಗೆ ಒಪ್ಪಂದಗಳ ಪಾವತಿ ಹಾಗೂ ಬಂಡವಾಳ ಅಪಾಯಗಳನ್ನು ಗುರುತಿಸಲು ಸಹಾಯ ಮಾಡುತ್ತದೆ.',
  },
  {
    value: 'udyam_medium',
    labelEn: 'Udyam Medium Enterprise',
    labelKn: 'ಉದ್ಯಮ್ ಮಧ್ಯಮ ಉದ್ಯಮ',
    shortEn: 'Udyam Medium',
    shortKn: 'ಉದ್ಯಮ್ ಮಧ್ಯಮ',
    helperEn:
      'Note: Medium units are not qualifying Micro/Small suppliers under MSMED Sec 15.',
    helperKn:
      'ಗಮನಿಸಿ: ಮಧ್ಯಮ ಘಟಕಗಳು MSMED ಸೆಕ್ಷನ್ 15 ರಡಿ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಪೂರೈಕೆದಾರರಾಗಿ ಅರ್ಹವಲ್ಲ.',
  },
  {
    value: 'trader_unregistered',
    labelEn: 'Unregistered Shop / Sole Trader',
    labelKn: 'ನೋಂದಣಿಯಾಗದ ಅಂಗಡಿ / ವ್ಯಾಪಾರಿ',
    shortEn: 'Unregistered Trader',
    shortKn: 'ನೋಂದಣಿಯಾಗದ ವ್ಯಾಪಾರಿ',
    helperEn:
      'Pure traders / unregistered units are not treated as qualifying Micro/Small suppliers.',
    helperKn:
      'ಕೇವಲ ವ್ಯಾಪಾರಿಗಳು / ನೋಂದಣಿಯಾಗದ ಘಟಕಗಳನ್ನು ಅರ್ಹ ಸೂಕ್ಷ್ಮ/ಸಣ್ಣ ಪೂರೈಕೆದಾರರಾಗಿ ಪರಿಗಣಿಸಲಾಗುವುದಿಲ್ಲ.',
  },
];

export const STRINGS = {
  en: {
    brandName: 'Kavach',
    languageLabel: 'Language selector',
    profilePrefix: 'Profile',
    profileSheetTitle: 'Select Business Profile',
    profileSheetSubtitle:
      'This sets context for risk flags. It is not a legal or tax determination.',
    close: 'Close',
    back: 'Back',
    checkBeforeSign: 'Check Before You Sign',
    shopLeaseTitle: 'Shop Rental Agreement',
    shopLeaseSubtitle: 'Check 11-month lease traps, hidden costs & missing clauses',
    supplierQuoteTitle: 'Supplier Quote / PO',
    supplierQuoteSubtitle: 'Check GST traps, payment timelines & unit cost',
    recentScans: 'Recent Scans',
    saved: 'Saved',
    offlineDemo: 'Offline Demo',
    loadingScans: 'Loading saved scans...',
    loadingReport: 'Loading scan report...',
    retry: 'Retry',
    apiNotConfiguredTitle: 'Backend URL not set',
    apiNotConfiguredBody:
      'Set EXPO_PUBLIC_API_URL in mobile/.env, or set EXPO_PUBLIC_USE_MOCK=true for offline demo.',
    deviceAuthErrorTitle: 'Could not connect device securely',
    deviceAuthErrorBody:
      'Please check your internet connection and tap Retry to register this device.',
    deviceAuthExpiredBody:
      'This device session is no longer valid. You can reconnect as a new anonymous device below.',
    deviceAuthReconnectAction: 'Reconnect as New Device',
    deviceAuthReconnectTitle: 'Reconnect as New Device?',
    deviceAuthReconnectConfirmBody:
      'This creates a new anonymous device identity. Previous anonymous scan history will not transfer. Existing server-side records are not deleted by this action.',
    deviceAuthReconnectConfirm: 'Reconnect',
    deviceAuthReconnecting: 'Reconnecting device...',
    deviceAuthReconnectFailed:
      'Could not reconnect as a new device. Please check your connection and try again.',
    scansLoadError: 'Could not load scans from the server.',
    reportLoadError: 'Could not load this report from the server.',
    emptyLiveScans: 'No scans yet. Tap Scan below to check your first contract.',
    checkingLegibility: 'Checking page clarity...',
    legibilityCheckFailed: 'Could not verify photo clarity. Check your connection and retry.',
    retryCheck: 'Retry Check',
    analyzingDocument: 'Analyzing contract pages...',
    scanFailedTitle: 'Analysis failed',
    scanFailedBody: 'Your photos are still saved here. Please check your connection and try again.',
    navHome: 'Home',
    navScan: 'Scan',
    navHistory: 'History',
    today: 'Today',
    yesterday: 'Yesterday',
    safeToNegotiate: 'Safe to Negotiate',
    reviewSuggested: 'Review Suggested',
    walkAwayTrapBadge: 'WALK-AWAY TRAP',
    missingClauseBadge: 'MISSING CLAUSE',
    negotiateBadge: 'NEGOTIATE',
    handwrittenOverrideBadge: 'Handwritten Override',
    caReviewBadge: 'CA Review Advised',
    ruleEngineVerified: 'Rule Engine Verified',
    commercialFlagDisclaimer:
      'Commercial pre-signing risk flags only — not legal advice or a tax assessment.',

    // Camera screen
    docShortLease: 'Shop Lease',
    docShortQuote: 'Supplier Quote',
    pageOf: (page: number, total: number) => `Page ${page} of ${total}`,
    blurryPill: 'Blurry',
    toggleFlash: 'Toggle flash',
    pageThumbA11y: (page: number, blurry: boolean) =>
      `Page ${page}${blurry ? ', blurry' : ', clear'}`,
    capturePhoto: 'Capture Page',
    retakePhoto: 'Retake Photo',
    uploadGallery: 'Upload from Gallery',
    analyzePages: 'Analyze Pages →',
    scanAnyway: 'Scan Anyway',
    addPage: 'Add page',
    previewBlurToggle: 'Preview blurry check',
    previewClearToggle: 'Preview clear check',
    cameraPermissionTitle: 'Camera permission needed',
    cameraPermissionBody:
      'Allow camera access to scan agreements, or upload a photo from your gallery.',
    cameraDeniedAlertTitle: 'Camera Access Required',
    cameraDeniedAlertBody:
      'Enable camera permission in Settings to take photos, or upload from your gallery.',
    openSettings: 'Open Settings',
    cancel: 'Cancel',
    grantPermission: 'Allow Camera Access',
    clearStatusBanner: 'Page looks sharp and readable. Ready to analyze.',
    noPagesYet: 'Take a photo or choose one from gallery to begin.',
    cameraFallbackNote:
      'Live camera is unavailable here. Use Gallery or Capture Demo Page to preview the legibility gate.',
    captureDemoPage: 'Use Sample Page',
    galleryErrorTitle: 'Could not open gallery',
    galleryErrorBody: 'Please allow photo library access in Settings and try again.',
    cameraErrorTitle: 'Could not capture photo',
    cameraErrorBody: 'Try again or upload a clear photo from your gallery.',

    // Report screen
    reportTitleLease: 'Shop Lease Report',
    reportTitleQuote: 'Supplier Quote Report',
    listenInKannada: 'Listen in Kannada (ಕನ್ನಡದಲ್ಲಿ ಕೇಳಿ)',
    listenInEnglish: 'Listen to Audio Summary',
    playAudioA11y: (label: string) => `Play ${label}`,
    pauseAudioA11y: (label: string) => `Pause ${label}`,
    audioFallbackSpeech: 'On-device voice',
    audioPreviewMode: 'Preview player',
    annotatedClauses: (page: number) => `Page ${page} · Annotated Clauses`,
    tapBoxToInspect: 'Tap a box to inspect',
    pageTab: (page: number) => `Page ${page}`,
    trueEffectiveCost: 'True Effective Monthly Cost',
    trueEffectiveQuoteCost: 'Effective Quote Total',
    printedRent: 'Printed Rent',
    printedQuote: 'Quoted Subtotal',
    trueMonthlyCost: 'True Monthly Cost',
    trueQuoteTotal: 'Effective Total',
    costBreakdownTitle: 'Cost Breakdown & Overrides',
    costOverrideLabel: 'Override',
    costAssumedLabel: 'Assumed',
    costNotInTotalNote: 'Shown for clarity — not double-counted',
    costActualCashOutflow: 'Monthly cash paid (excl. deposit est.)',
    perMonthShort: '/mo',
    costDepositAssumptionTitle: (pct: string) =>
      `Locked deposit financing estimate (${pct}%/yr assumed)`,
    costDepositAssumptionNote:
      'Assumed opportunity cost of locked capital — not a cash payment to the landlord.',
    costLoweredSummary: (amt: string) => `${amt} lower than printed document amount`,
    costIncreasedSummary: (amt: string) => `${amt} higher than printed document amount`,
    imageRefreshing: 'Refreshing document photo...',
    imageUnavailable: 'Document photo could not be loaded right now.',
    confidenceSectionTitle: 'Extraction Confidence',
    confidenceDisclaimer:
      'Shows how clearly the text was read — not verified correctness.',
    confidenceHigh: 'High',
    confidenceMedium: 'Medium',
    confidenceLow: 'Low',
    confidenceMissing: 'Not found',
    confidenceLowBadge: 'Low Confidence — Check',
    confidenceHandwrittenSource: 'Handwritten',
    confidenceUnclearSource: 'Unclear',
    confidenceReviewCount: (n: number) => `${n} need review`,
    confidenceMissingCount: (n: number) => `${n} not found`,
    confidenceShowDetails: 'Show details',
    confidenceHideDetails: 'Hide details',
    filterAll: (n: number) => `All (${n})`,
    filterTraps: (n: number) => `Walk-Away Traps (${n})`,
    filterMissing: (n: number) => `Missing Clauses (${n})`,
    noFindingsInTab: 'No clauses in this category.',
    scanNotFound: 'Scan report not found.',
    returnHome: 'Return to Home',
    trapCountSummary: (traps: number, missing: number) => {
      const parts: string[] = [];
      if (traps > 0) parts.push(`${traps} ${traps === 1 ? 'Walk-Away Trap' : 'Walk-Away Traps'}`);
      if (missing > 0) parts.push(`${missing} Missing`);
      return parts.join(' · ');
    },
    trueCostSuffix: '/mo true cost',
    quoteTotalSuffix: ' quote total',

    // Clause detail screen
    foundOnPage: (page: number) => `Found on Page ${page}`,
    relatedClauseMissing: (page: number) => `Related Clause on Page ${page} · Term Missing`,
    termMissingNoPage: 'Term Missing from Document',
    detectedFindingNoPage: 'Flagged in Document',
    noAnchorQuote: 'No matching clause was found in the scanned pages for this required term.',
    statutoryRefLabel: 'Statutory Risk Reference',
    plainExplanation: 'Plain Explanation',
    playKannadaExplanation: 'Play Kannada Explanation',
    pauseKannadaExplanation: 'Pause Kannada Explanation',
    politeCounterOffer: 'Polite Counter-Offer',
    tapToEdit: 'Tap to edit',
    resetDraft: 'Reset',
    sendWhatsApp: 'Send Polite Message on WhatsApp',
    copyMessage: 'Copy Message',
    messageCopied: 'Message Copied',
    whatsAppErrorTitle: 'Could not open WhatsApp',
    whatsAppErrorBody:
      'Copy the message instead and paste it into your chat with the other party.',
    findingNotFound: 'Finding not found.',

    // History screen
    historyTitle: 'Scan History',
    filterAllDocs: 'All',
    filterLeaseDocs: 'Shop Leases',
    filterQuoteDocs: 'Supplier Quotes',
    emptyHistory: 'No saved scans match this filter yet.',
    startFirstScan: 'Start a New Scan',
    savedCount: (n: number) => `${n} saved`,

    // Phase 1I.3 Data Deletion & Revocation
    deleteReportAction: 'Delete Report',
    deleteReportConfirmTitle: 'Delete this report?',
    deleteReportConfirmBody:
      'This permanently deletes this report, its document image and Kannada audio. This cannot be undone.',
    deleteReportConfirmAction: 'Delete Permanently',
    deletingReport: 'Deleting report...',
    deleteReportFailedTitle: 'Could not delete report',
    deleteReportFailedBody:
      'The server could not finish deleting this report. Your history was not removed — please try again.',
    deleteReportNotFoundBody: 'This report was already deleted or is no longer available.',
    dataPrivacySectionTitle: 'Data & Device Privacy',
    deleteAllDataAction: 'Delete All Data & Revoke Device',
    deleteAllStep1Title: 'Delete all data & revoke device?',
    deleteAllStep1Body:
      'All saved scans, document images, and Kannada audio on the server will be permanently deleted, and this device credential will be permanently revoked. Reconnecting later creates a new anonymous identity and cannot restore deleted history.',
    deleteAllStep1Continue: 'Continue',
    deleteAllStep2Title: 'Final Confirmation',
    deleteAllStep2Body:
      'This action is permanent and irreversible. Are you sure you want to delete all server-side data and revoke this device now?',
    deleteAllStep2Confirm: 'Yes, Delete Everything',
    deletingAllData: 'Deleting data...',
    deleteAllSuccessTitle: 'Data deleted & device revoked',
    deleteAllSuccessBody: (count: number) =>
      `Deleted ${count} scan(s) and permanently revoked this device credential. Reconnecting will create a new anonymous identity.`,
    deleteAllPartialTitle: 'Device revoked — partial cleanup',
    deleteAllPartialBody: (deleted: number, failed: number) =>
      `This device credential is revoked. Deleted ${deleted} scan(s), but ${failed} scan(s) could not be fully cleaned up right now and are flagged for operator retention cleanup.`,
    deleteAllFailedTitle: 'Could not revoke device',
    deleteAllFailedBody:
      'Your device credentials were not cleared because the server did not confirm revocation. Please check your connection and try again.',
  },
  kn: {
    brandName: 'ಕವಚ',
    languageLabel: 'ಭಾಷೆ ಆಯ್ಕೆ',
    profilePrefix: 'ಪ್ರೊಫೈಲ್',
    profileSheetTitle: 'ವ್ಯಾಪಾರ ಪ್ರೊಫೈಲ್ ಆಯ್ಕೆಮಾಡಿ',
    profileSheetSubtitle:
      'ಇದು ಅಪಾಯ ಪರಿಶೀಲನೆಯ ಸಂದರ್ಭವನ್ನು ನಿಗದಿಪಡಿಸುತ್ತದೆ. ಇದು ಕಾನೂನು ಅಥವಾ ತೆರಿಗೆ ಸಲಹೆಯಲ್ಲ.',
    close: 'ಮುಚ್ಚಿ',
    back: 'ಹಿಂದಕ್ಕೆ',
    checkBeforeSign: 'ಸಹಿ ಹಾಕುವ ಮೊದಲು ಪರಿಶೀಲಿಸಿ',
    shopLeaseTitle: 'ಅಂಗಡಿ ಬಾಡಿಗೆ ಒಪ್ಪಂದ',
    shopLeaseSubtitle: '11 ತಿಂಗಳ ಲೀಸ್ ಅಪಾಯಗಳು, ಗುಪ್ತ ವೆಚ್ಚ ಮತ್ತು ಬಿಟ್ಟುಹೋದ ಷರತ್ತುಗಳನ್ನು ನೋಡಿ',
    supplierQuoteTitle: 'ಪೂರೈಕೆದಾರರ ಕೊಟೇಶನ್ / PO',
    supplierQuoteSubtitle: 'GST ಅಪಾಯ, ಪಾವತಿ ಅವಧಿ ಮತ್ತು ಘಟಕ ವೆಚ್ಚ ಪರಿಶೀಲಿಸಿ',
    recentScans: 'ಇತ್ತೀಚಿನ ಸ್ಕ್ಯಾನ್‌ಗಳು',
    saved: 'ಉಳಿಸಲಾಗಿದೆ',
    offlineDemo: 'ಆಫ್‌ಲೈನ್ ಡೆಮೊ',
    loadingScans: 'ಉಳಿಸಿದ ಸ್ಕ್ಯಾನ್‌ಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ...',
    loadingReport: 'ಸ್ಕ್ಯಾನ್ ವರದಿಯನ್ನು ಲೋಡ್ ಮಾಡಲಾಗುತ್ತಿದೆ...',
    retry: 'ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ',
    apiNotConfiguredTitle: 'ಬ್ಯಾಕೆಂಡ್ URL ಹೊಂದಿಸಲಾಗಿಲ್ಲ',
    apiNotConfiguredBody:
      'mobile/.env ನಲ್ಲಿ EXPO_PUBLIC_API_URL ಹೊಂದಿಸಿ, ಅಥವಾ ಆಫ್‌ಲೈನ್ ಡೆಮೊಗಾಗಿ EXPO_PUBLIC_USE_MOCK=true ಬಳಸಿ.',
    deviceAuthErrorTitle: 'ಸಾಧನವನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ಸಂಪರ್ಕಿಸಲು ಆಗಲಿಲ್ಲ',
    deviceAuthErrorBody:
      'ದಯವಿಟ್ಟು ಇಂಟರ್ನೆಟ್ ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ, ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ ಒತ್ತಿರಿ.',
    deviceAuthExpiredBody:
      'ಈ ಸಾಧನದ ಸೆಷನ್ ಇನ್ನು ಮುಂದೆ ಮಾನ್ಯವಾಗಿಲ್ಲ. ಕೆಳಗೆ ಹೊಸ ಅನಾಮಧೇಯ ಸಾಧನವಾಗಿ ಮರುಸಂಪರ್ಕಿಸಬಹುದು.',
    deviceAuthReconnectAction: 'ಹೊಸ ಸಾಧನವಾಗಿ ಮರುಸಂಪರ್ಕಿಸಿ',
    deviceAuthReconnectTitle: 'ಹೊಸ ಸಾಧನವಾಗಿ ಮರುಸಂಪರ್ಕಿಸಬೇಕೇ?',
    deviceAuthReconnectConfirmBody:
      'ಇದು ಹೊಸ ಅನಾಮಧೇಯ ಸಾಧನದ ಗುರುತನ್ನು ರಚಿಸುತ್ತದೆ. ಹಿಂದಿನ ಅನಾಮಧೇಯ ಸ್ಕ್ಯಾನ್ ಇತಿಹಾಸ ಹೊಸ ಗುರುತಿಗೆ ವರ್ಗಾವಣೆಯಾಗುವುದಿಲ್ಲ. ಸರ್ವರ್‌ನಲ್ಲಿರುವ ಹಳೆಯ ದಾಖಲೆಗಳನ್ನು ಈ ಕ್ರಿಯೆ ಅಳಿಸುವುದಿಲ್ಲ.',
    deviceAuthReconnectConfirm: 'ಮರುಸಂಪರ್ಕಿಸಿ',
    deviceAuthReconnecting: 'ಸಾಧನ ಮರುಸಂಪರ್ಕಿಸಲಾಗುತ್ತಿದೆ...',
    deviceAuthReconnectFailed:
      'ಹೊಸ ಸಾಧನವಾಗಿ ಮರುಸಂಪರ್ಕಿಸಲು ಆಗಲಿಲ್ಲ. ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
    scansLoadError: 'ಸರ್ವರ್‌ನಿಂದ ಸ್ಕ್ಯಾನ್‌ಗಳನ್ನು ಲೋಡ್ ಮಾಡಲಾಗಲಿಲ್ಲ.',
    reportLoadError: 'ಸರ್ವರ್‌ನಿಂದ ಈ ವರದಿಯನ್ನು ಲೋಡ್ ಮಾಡಲಾಗಲಿಲ್ಲ.',
    emptyLiveScans: 'ಇನ್ನೂ ಯಾವುದೇ ಸ್ಕ್ಯಾನ್‌ಗಳಿಲ್ಲ. ನಿಮ್ಮ ಮೊದಲ ಒಪ್ಪಂದ ಪರಿಶೀಲಿಸಲು ಕೆಳಗಿನ ಸ್ಕ್ಯಾನ್ ಒತ್ತಿರಿ.',
    checkingLegibility: 'ಪುಟದ ಸ್ಪಷ್ಟತೆ ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ...',
    legibilityCheckFailed: 'ಫೋಟೋ ಸ್ಪಷ್ಟತೆ ಪರಿಶೀಲಿಸಲು ಆಗಲಿಲ್ಲ. ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
    retryCheck: 'ಮತ್ತೆ ಪರಿಶೀಲಿಸಿ',
    analyzingDocument: 'ಒಪ್ಪಂದದ ಪುಟಗಳನ್ನು ವಿಶ್ಲೇಷಿಸಲಾಗುತ್ತಿದೆ...',
    scanFailedTitle: 'ವಿಶ್ಲೇಷಣೆ ವಿಫಲವಾಗಿದೆ',
    scanFailedBody: 'ನಿಮ್ಮ ಫೋಟೋಗಳು ಇಲ್ಲಿಯೇ ಸುರಕ್ಷಿತವಾಗಿವೆ. ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
    navHome: 'ಹೋಮ್',
    navScan: 'ಸ್ಕ್ಯಾನ್',
    navHistory: 'ಇತಿಹಾಸ',
    today: 'ಇಂದು',
    yesterday: 'ನಿನ್ನೆ',
    safeToNegotiate: 'ಚರ್ಚಿಸಲು ಸುರಕ್ಷಿತ',
    reviewSuggested: 'ಪರಿಶೀಲನೆ ಸೂಚಿಸಲಾಗಿದೆ',
    walkAwayTrapBadge: 'ದೊಡ್ಡ ಅಪಾಯ',
    missingClauseBadge: 'ಬಿಟ್ಟುಹೋದ ಷರತ್ತು',
    negotiateBadge: 'ಮಾತುಕತೆ ಮಾಡಿ',
    handwrittenOverrideBadge: 'ಕೈಬರಹ ತಿದ್ದುಪಡಿ',
    caReviewBadge: 'CA ಪರಿಶೀಲನೆ ಅಗತ್ಯ',
    ruleEngineVerified: 'ರೂಲ್ ಎಂಜಿನ್ ಪರಿಶೀಲಿಸಿದೆ',
    commercialFlagDisclaimer:
      'ಸಹಿಗೂ ಮುನ್ನಿನ ವಾಣಿಜ್ಯ ಅಪಾಯ ಸೂಚನೆಗಳು ಮಾತ್ರ — ಕಾನೂನು ಅಥವಾ ತೆರಿಗೆ ಸಲಹೆಯಲ್ಲ.',

    // Camera screen
    docShortLease: 'ಅಂಗಡಿ ಬಾಡಿಗೆ',
    docShortQuote: 'ಪೂರೈಕೆದಾರ ಕೊಟೇಶನ್',
    pageOf: (page: number, total: number) => `ಪುಟ ${page} / ${total}`,
    blurryPill: 'ಮಸುಕಾಗಿದೆ',
    toggleFlash: 'ಫ್ಲ್ಯಾಶ್ ಬದಲಾಯಿಸಿ',
    pageThumbA11y: (page: number, blurry: boolean) =>
      `ಪುಟ ${page}${blurry ? ', ಮಸುಕಾಗಿದೆ' : ', ಸ್ಪಷ್ಟವಾಗಿದೆ'}`,
    capturePhoto: 'ಫೋಟೋ ತೆಗೆಯಿರಿ',
    retakePhoto: 'ಮತ್ತೆ ಫೋಟೋ ತೆಗೆಯಿರಿ',
    uploadGallery: 'ಗ್ಯಾಲರಿಯಿಂದ ಆಯ್ಕೆಮಾಡಿ',
    analyzePages: 'ಪುಟಗಳನ್ನು ವಿಶ್ಲೇಷಿಸಿ →',
    scanAnyway: 'ಹಾಗೆಯೇ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ',
    addPage: 'ಪುಟ ಸೇರಿಸಿ',
    previewBlurToggle: 'ಮಸುಕು ಪರಿಶೀಲನೆ ನೋಡಿ',
    previewClearToggle: 'ಸ್ಪಷ್ಟ ಪರಿಶೀಲನೆ ನೋಡಿ',
    cameraPermissionTitle: 'ಕ್ಯಾಮೆರಾ ಅನುಮತಿ ಬೇಕಾಗಿದೆ',
    cameraPermissionBody:
      'ಒಪ್ಪಂದಗಳನ್ನು ಸ್ಕ್ಯಾನ್ ಮಾಡಲು ಕ್ಯಾಮೆರಾ ಅನುಮತಿ ನೀಡಿ, ಅಥವಾ ಗ್ಯಾಲರಿಯಿಂದ ಫೋಟೋ ಆಯ್ಕೆಮಾಡಿ.',
    cameraDeniedAlertTitle: 'ಕ್ಯಾಮೆರಾ ಅನುಮತಿ ಅಗತ್ಯವಿದೆ',
    cameraDeniedAlertBody:
      'ಫೋಟೋ ತೆಗೆಯಲು ಸೆಟ್ಟಿಂಗ್‌ಗಳಲ್ಲಿ ಕ್ಯಾಮೆರಾ ಅನುಮತಿ ನೀಡಿ, ಅಥವಾ ಗ್ಯಾಲರಿಯಿಂದ ಆಯ್ಕೆಮಾಡಿ.',
    openSettings: 'ಸೆಟ್ಟಿಂಗ್‌ಗಳನ್ನು ತೆರೆಯಿರಿ',
    cancel: 'ರದ್ದುಮಾಡಿ',
    grantPermission: 'ಕ್ಯಾಮೆರಾ ಅನುಮತಿ ನೀಡಿ',
    clearStatusBanner: 'ಪುಟ ಸ್ಪಷ್ಟವಾಗಿದೆ ಮತ್ತು ಓದಲು ಸಿದ್ಧವಾಗಿದೆ.',
    noPagesYet: 'ಪ್ರಾರಂಭಿಸಲು ಫೋಟೋ ತೆಗೆಯಿರಿ ಅಥವಾ ಗ್ಯಾಲರಿಯಿಂದ ಆಯ್ಕೆಮಾಡಿ.',
    cameraFallbackNote:
      'ಈ ಸಾಧನದಲ್ಲಿ ಲೈವ್ ಕ್ಯಾಮೆರಾ ಲಭ್ಯವಿಲ್ಲ. ಗ್ಯಾಲರಿ ಅಥವಾ ಮಾದರಿ ಪುಟ ಬಳಸಿ.',
    captureDemoPage: 'ಮಾದರಿ ಪುಟ ಬಳಸಿ',
    galleryErrorTitle: 'ಗ್ಯಾಲರಿ ತೆರೆಯಲಾಗಲಿಲ್ಲ',
    galleryErrorBody: 'ದಯವಿಟ್ಟು ಸೆಟ್ಟಿಂಗ್‌ಗಳಲ್ಲಿ ಫೋಟೋ ಅನುಮತಿ ನೀಡಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
    cameraErrorTitle: 'ಫೋಟೋ ತೆಗೆಯಲಾಗಲಿಲ್ಲ',
    cameraErrorBody: 'ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ ಅಥವಾ ಗ್ಯಾಲರಿಯಿಂದ ಸ್ಪಷ್ಟ ಫೋಟೋ ಆಯ್ಕೆಮಾಡಿ.',

    // Report screen
    reportTitleLease: 'ಬಾಡಿಗೆ ಒಪ್ಪಂದದ ವರದಿ',
    reportTitleQuote: 'ಕೊಟೇಶನ್ ವರದಿ',
    listenInKannada: 'ಕನ್ನಡದಲ್ಲಿ ಕೇಳಿ (Listen in Kannada)',
    listenInEnglish: 'ಆಡಿಯೋ ಸಾರಾಂಶ ಕೇಳಿ',
    playAudioA11y: (label: string) => `${label} ಪ್ಲೇ ಮಾಡಿ`,
    pauseAudioA11y: (label: string) => `${label} ನಿಲ್ಲಿಸಿ`,
    audioFallbackSpeech: 'ಸಾಧನದ ಧ್ವನಿ',
    audioPreviewMode: 'ಪ್ರಿವ್ಯೂ ಪ್ಲೇಯರ್',
    annotatedClauses: (page: number) => `ಪುಟ ${page} · ಗುರುತಿಸಿದ ಷರತ್ತುಗಳು`,
    tapBoxToInspect: 'ನೋಡಲು ಬಾಕ್ಸ್ ಒತ್ತಿರಿ',
    pageTab: (page: number) => `ಪುಟ ${page}`,
    trueEffectiveCost: 'ನಿಜವಾದ ಮಾಸಿಕ ವೆಚ್ಚ',
    trueEffectiveQuoteCost: 'ಅಂತಿಮ ಕೊಟೇಶನ್ ಮೊತ್ತ',
    printedRent: 'ಮುದ್ರಿತ ಬಾಡಿಗೆ',
    printedQuote: 'ಮುದ್ರಿತ ಮೊತ್ತ',
    trueMonthlyCost: 'ನಿಜವಾದ ವೆಚ್ಚ',
    trueQuoteTotal: 'ಅಂತಿಮ ಮೊತ್ತ',
    costBreakdownTitle: 'ವೆಚ್ಚದ ವಿವರ ಮತ್ತು ತಿದ್ದುಪಡಿಗಳು',
    costOverrideLabel: 'ತಿದ್ದುಪಡಿ',
    costAssumedLabel: 'ಅಂದಾಜು',
    costNotInTotalNote: 'ಸ್ಪಷ್ಟತೆಗಾಗಿ ಮಾತ್ರ — ಎರಡು ಬಾರಿ ಎಣಿಸಿಲ್ಲ',
    costActualCashOutflow: 'ಮಾಸಿಕ ನಗದು ಪಾವತಿ (ಠೇವಣಿ ಅಂದಾಜು ಹೊರತುಪಡಿಸಿ)',
    perMonthShort: '/ತಿಂ',
    costDepositAssumptionTitle: (pct: string) =>
      `ಠೇವಣಿ ಬಂಡವಾಳ ಅವಕಾಶ ವೆಚ್ಚ (ವಾರ್ಷಿಕ ${pct}% ಅಂದಾಜು)`,
    costDepositAssumptionNote:
      'ಇದು ಸಿಲುಕಿಕೊಂಡ ಠೇವಣಿಯ ಅಂದಾಜು ಬಂಡವಾಳ ವೆಚ್ಚ ಮಾತ್ರ — ಮಾಲೀಕರಿಗೆ ಪಾವತಿಸುವ ನಗದು ಹಣವಲ್ಲ.',
    costLoweredSummary: (amt: string) => `ಮುದ್ರಿತ ಮೊತ್ತಕ್ಕಿಂತ ${amt} ಕಡಿಮೆ`,
    costIncreasedSummary: (amt: string) => `ಮುದ್ರಿತ ಮೊತ್ತಕ್ಕಿಂತ ${amt} ಹೆಚ್ಚು`,
    imageRefreshing: 'ದಾಖಲೆ ಫೋಟೋ ಮರುಲೋಡ್ ಆಗುತ್ತಿದೆ...',
    imageUnavailable: 'ದಾಖಲೆ ಫೋಟೋ ಈಗ ಲೋಡ್ ಆಗುತ್ತಿಲ್ಲ.',
    confidenceSectionTitle: 'ಓದುವ ವಿಶ್ವಾಸಾರ್ಹತೆ',
    confidenceDisclaimer:
      'ಪಠ್ಯ ಎಷ್ಟು ಸ್ಪಷ್ಟವಾಗಿ ಓದಲಾಗಿದೆ ಎಂಬುದನ್ನು ತೋರಿಸುತ್ತದೆ — ದೃಢೀಕರಿಸಿದ ನಿಖರತೆಯಲ್ಲ.',
    confidenceHigh: 'ಹೆಚ್ಚು',
    confidenceMedium: 'ಮಧ್ಯಮ',
    confidenceLow: 'ಕಡಿಮೆ',
    confidenceMissing: 'ಕಂಡುಬಂದಿಲ್ಲ',
    confidenceLowBadge: 'ಕಡಿಮೆ ವಿಶ್ವಾಸಾರ್ಹತೆ — ಪರಿಶೀಲಿಸಿ',
    confidenceHandwrittenSource: 'ಕೈಬರಹ',
    confidenceUnclearSource: 'ಅಸ್ಪಷ್ಟ',
    confidenceReviewCount: (n: number) => `${n} ಪರಿಶೀಲನೆ ಅಗತ್ಯ`,
    confidenceMissingCount: (n: number) => `${n} ಕಂಡುಬಂದಿಲ್ಲ`,
    confidenceShowDetails: 'ವಿವರ ನೋಡಿ',
    confidenceHideDetails: 'ವಿವರ ಮರೆಮಾಡಿ',
    filterAll: (n: number) => `ಎಲ್ಲಾ (${n})`,
    filterTraps: (n: number) => `ದೊಡ್ಡ ಅಪಾಯ (${n})`,
    filterMissing: (n: number) => `ಬಿಟ್ಟುಹೋದವು (${n})`,
    noFindingsInTab: 'ಈ ವಿಭಾಗದಲ್ಲಿ ಯಾವುದೇ ಷರತ್ತುಗಳಿಲ್ಲ.',
    scanNotFound: 'ಸ್ಕ್ಯಾನ್ ವರದಿ ಕಂಡುಬಂದಿಲ್ಲ.',
    returnHome: 'ಹೋಮ್‌ಗೆ ಹಿಂತಿರುಗಿ',
    trapCountSummary: (traps: number, missing: number) => {
      const parts: string[] = [];
      if (traps > 0) parts.push(`${traps} ದೊಡ್ಡ ಅಪಾಯ`);
      if (missing > 0) parts.push(`${missing} ಬಿಟ್ಟುಹೋದವು`);
      return parts.join(' · ');
    },
    trueCostSuffix: '/ತಿಂ ನಿಜ ವೆಚ್ಚ',
    quoteTotalSuffix: ' ಒಟ್ಟು ಕೊಟೇಶನ್',

    // Clause detail screen
    foundOnPage: (page: number) => `ಪುಟ ${page} ರಲ್ಲಿ ಕಂಡುಬಂದಿದೆ`,
    relatedClauseMissing: (page: number) => `ಪುಟ ${page} ರ ಸಂಬಂಧಿತ ಷರತ್ತು · ನಿಯಮ ಬಿಟ್ಟುಹೋಗಿದೆ`,
    termMissingNoPage: 'ದಾಖಲೆಯಲ್ಲಿ ನಿಯಮ ಬಿಟ್ಟುಹೋಗಿದೆ',
    detectedFindingNoPage: 'ದಾಖಲೆಯಲ್ಲಿ ಗುರುತಿಸಲಾಗಿದೆ',
    noAnchorQuote: 'ಈ ಅಗತ್ಯ ನಿಯಮಕ್ಕೆ ಸ್ಕ್ಯಾನ್ ಮಾಡಿದ ಪುಟಗಳಲ್ಲಿ ಹೊಂದುವ ಷರತ್ತು ಸಿಗಲಿಲ್ಲ.',
    statutoryRefLabel: 'ಕಾನೂನು ಅಪಾಯ ಉಲ್ಲೇಖ',
    plainExplanation: 'ಸರಳ ವಿವರಣೆ',
    playKannadaExplanation: 'ಕನ್ನಡ ವಿವರಣೆ ಕೇಳಿ',
    pauseKannadaExplanation: 'ಕನ್ನಡ ವಿವರಣೆ ನಿಲ್ಲಿಸಿ',
    politeCounterOffer: 'ವಿನಮ್ರ ಪ್ರಸ್ತಾವನೆ ಸಂದೇಶ',
    tapToEdit: 'ತಿದ್ದುಪಡಿ ಮಾಡಲು ಒತ್ತಿರಿ',
    resetDraft: 'ಮರುಹೊಂದಿಸಿ',
    sendWhatsApp: 'WhatsApp ನಲ್ಲಿ ವಿನಮ್ರ ಸಂದೇಶ ಕಳುಹಿಸಿ',
    copyMessage: 'ಸಂದೇಶ ನಕಲಿಸಿ',
    messageCopied: 'ಸಂದೇಶ ನಕಲಿಸಲಾಗಿದೆ',
    whatsAppErrorTitle: 'WhatsApp ತೆರೆಯಲಾಗಲಿಲ್ಲ',
    whatsAppErrorBody: 'ಸಂದೇಶವನ್ನು ನಕಲಿಸಿ ನಿಮ್ಮ ಚಾಟ್‌ನಲ್ಲಿ ಪೇಸ್ಟ್ ಮಾಡಿ.',
    findingNotFound: 'ಷರತ್ತು ಕಂಡುಬಂದಿಲ್ಲ.',

    // History screen
    historyTitle: 'ಸ್ಕ್ಯಾನ್ ಇತಿಹಾಸ',
    filterAllDocs: 'ಎಲ್ಲಾ',
    filterLeaseDocs: 'ಬಾಡಿಗೆ ಒಪ್ಪಂದ',
    filterQuoteDocs: 'ಕೊಟೇಶನ್',
    emptyHistory: 'ಈ ಫಿಲ್ಟರ್‌ಗೆ ಯಾವುದೇ ಸ್ಕ್ಯಾನ್‌ಗಳಿಲ್ಲ.',
    startFirstScan: 'ಹೊಸ ಸ್ಕ್ಯಾನ್ ಪ್ರಾರಂಭಿಸಿ',
    savedCount: (n: number) => `${n} ಉಳಿಸಲಾಗಿದೆ`,

    // Phase 1I.3 Data Deletion & Revocation
    deleteReportAction: 'ವರದಿ ಅಳಿಸಿ',
    deleteReportConfirmTitle: 'ಈ ವರದಿಯನ್ನು ಅಳಿಸಬೇಕೇ?',
    deleteReportConfirmBody:
      'ಇದು ಈ ವರದಿ, ಅದರ ದಾಖಲೆ ಫೋಟೋ ಮತ್ತು ಕನ್ನಡ ಆಡಿಯೋವನ್ನು ಶಾಶ್ವತವಾಗಿ ಅಳಿಸುತ್ತದೆ. ಇದನ್ನು ಮರಳಿ ಪಡೆಯಲು ಸಾಧ್ಯವಿಲ್ಲ.',
    deleteReportConfirmAction: 'ಶಾಶ್ವತವಾಗಿ ಅಳಿಸಿ',
    deletingReport: 'ವರದಿ ಅಳಿಸಲಾಗುತ್ತಿದೆ...',
    deleteReportFailedTitle: 'ವರದಿ ಅಳಿಸಲು ಆಗಲಿಲ್ಲ',
    deleteReportFailedBody:
      'ಸರ್ವರ್ ಈ ವರದಿಯನ್ನು ಸಂಪೂರ್ಣವಾಗಿ ಅಳಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ನಿಮ್ಮ ಇತಿಹಾಸವನ್ನು ತೆಗೆಯಲಾಗಿಲ್ಲ — ದಯವಿಟ್ಟು ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
    deleteReportNotFoundBody: 'ಈ ವರದಿಯನ್ನು ಈಗಾಗಲೇ ಅಳಿಸಲಾಗಿದೆ ಅಥವಾ ಲಭ್ಯವಿಲ್ಲ.',
    dataPrivacySectionTitle: 'ಡೇಟಾ ಮತ್ತು ಸಾಧನ ಗೌಪ್ಯತೆ',
    deleteAllDataAction: 'ಎಲ್ಲಾ ಡೇಟಾ ಅಳಿಸಿ ಮತ್ತು ಸಾಧನ ರದ್ದುಮಾಡಿ',
    deleteAllStep1Title: 'ಎಲ್ಲಾ ಡೇಟಾ ಅಳಿಸಿ ಸಾಧನ ರದ್ದುಮಾಡಬೇಕೇ?',
    deleteAllStep1Body:
      'ಸರ್ವರ್‌ನಲ್ಲಿರುವ ಎಲ್ಲಾ ಉಳಿಸಿದ ಸ್ಕ್ಯಾನ್‌ಗಳು, ದಾಖಲೆ ಫೋಟೋಗಳು ಮತ್ತು ಕನ್ನಡ ಆಡಿಯೋ ಶಾಶ್ವತವಾಗಿ ಅಳಿಸಲ್ಪಡುತ್ತವೆ ಮತ್ತು ಈ ಸಾಧನದ ರುಜುವಾತು ಶಾಶ್ವತವಾಗಿ ರದ್ದಾಗುತ್ತದೆ. ಮತ್ತೆ ಸಂಪರ್ಕಿಸಿದಾಗ ಹೊಸ ಅನಾಮಧೇಯ ಗುರುತು ರಚನೆಯಾಗುತ್ತದೆ ಮತ್ತು ಅಳಿಸಿದ ಇತಿಹಾಸ ಮರಳಿ ಬರುವುದಿಲ್ಲ.',
    deleteAllStep1Continue: 'ಮುಂದುವರಿಸಿ',
    deleteAllStep2Title: 'ಅಂತಿಮ ದೃಢೀಕರಣ',
    deleteAllStep2Body:
      'ಈ ಕ್ರಿಯೆ ಶಾಶ್ವತವಾಗಿದೆ ಮತ್ತು ಬದಲಾಯಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ. ಎಲ್ಲಾ ಸರ್ವರ್ ಡೇಟಾ ಅಳಿಸಿ ಈ ಸಾಧನವನ್ನು ಈಗ ರದ್ದುಮಾಡಲು ಖಚಿತವೇ?',
    deleteAllStep2Confirm: 'ಹೌದು, ಎಲ್ಲವನ್ನೂ ಅಳಿಸಿ',
    deletingAllData: 'ಡೇಟಾ ಅಳಿಸಲಾಗುತ್ತಿದೆ...',
    deleteAllSuccessTitle: 'ಡೇಟಾ ಅಳಿಸಲಾಗಿದೆ ಮತ್ತು ಸಾಧನ ರದ್ದಾಗಿದೆ',
    deleteAllSuccessBody: (count: number) =>
      `${count} ಸ್ಕ್ಯಾನ್‌ಗಳನ್ನು ಅಳಿಸಿ ಈ ಸಾಧನದ ರುಜುವಾತನ್ನು ಶಾಶ್ವತವಾಗಿ ರದ್ದುಮಾಡಲಾಗಿದೆ. ಮತ್ತೆ ಸಂಪರ್ಕಿಸಿದಾಗ ಹೊಸ ಅನಾಮಧೇಯ ಗುರುತು ರಚನೆಯಾಗುತ್ತದೆ.`,
    deleteAllPartialTitle: 'ಸಾಧನ ರದ್ದಾಗಿದೆ — ಭಾಗಶಃ ಸ್ವಚ್ಛತೆ',
    deleteAllPartialBody: (deleted: number, failed: number) =>
      `ಈ ಸಾಧನದ ರುಜುವಾತು ರದ್ದಾಗಿದೆ. ${deleted} ಸ್ಕ್ಯಾನ್ ಅಳಿಸಲಾಗಿದೆ, ಆದರೆ ${failed} ಸ್ಕ್ಯಾನ್ ಪೂರ್ಣವಾಗಿ ಸ್ವಚ್ಛಗೊಳಿಸಲು ಆಗಿಲ್ಲ ಮತ್ತು ಆಪರೇಟರ್ ಸ್ವಚ್ಛತೆಗೆ ಗುರುತಿಸಲಾಗಿದೆ.`,
    deleteAllFailedTitle: 'ಸಾಧನ ರದ್ದುಮಾಡಲು ಆಗಲಿಲ್ಲ',
    deleteAllFailedBody:
      'ಸರ್ವರ್ ರದ್ದತಿಯನ್ನು ದೃಢಪಡಿಸದ ಕಾರಣ ನಿಮ್ಮ ಸಾಧನದ ರುಜುವಾತು ಅಳಿಸಲಾಗಿಲ್ಲ. ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
  },
} as const;

export function getStrings(lang: Language) {
  return STRINGS[lang];
}

export function getProfileLabel(profile: BusinessProfile, lang: Language): string {
  const option = PROFILE_OPTIONS.find((item) => item.value === profile) ?? PROFILE_OPTIONS[0];
  return lang === 'kn' ? option.labelKn : option.labelEn;
}

export function getDocShortLabel(docType: DocType, lang: Language): string {
  const s = getStrings(lang);
  return docType === 'shop_lease' ? s.docShortLease : s.docShortQuote;
}
