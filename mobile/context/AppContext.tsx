import React, { createContext, useCallback, useContext, useMemo, useState } from 'react';
import {
  MOCK_DEVICE_ID,
  MOCK_SCAN_REPORTS,
  deriveScanSummary,
} from '@/services/mockData';
import type {
  BusinessProfile,
  CapturedPage,
  DocType,
  Language,
  ScanReport,
  ScanSummary,
} from '@/types/api';

interface AppContextValue {
  deviceId: string;
  language: Language;
  setLanguage: (lang: Language) => void;
  businessProfile: BusinessProfile;
  setBusinessProfile: (profile: BusinessProfile) => void;
  scans: ScanReport[];
  getScanById: (id: string) => ScanReport | undefined;
  getScanSummaries: () => ScanSummary[];
  addMockScan: (docType: DocType, pages: CapturedPage[]) => ScanReport;
}

const AppContext = createContext<AppContextValue | null>(null);

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [language, setLanguage] = useState<Language>('en');
  const [businessProfile, setBusinessProfile] = useState<BusinessProfile>('udyam_micro');
  const [scans, setScans] = useState<ScanReport[]>(MOCK_SCAN_REPORTS);

  const getScanById = useCallback(
    (id: string) => scans.find((scan) => scan.id === id),
    [scans]
  );

  const getScanSummaries = useCallback(
    () => scans.map(deriveScanSummary),
    [scans]
  );

  const addMockScan = useCallback(
    (docType: DocType, pages: CapturedPage[]): ScanReport => {
      const template =
        MOCK_SCAN_REPORTS.find((item) => item.doc_type === docType) ?? MOCK_SCAN_REPORTS[0];
      const newId = `scan-${docType}-${Date.now()}`;
      const imageUrls = pages
        .map((page) => page.uri)
        .filter((uri): uri is string => typeof uri === 'string' && uri.length > 0);

      const newReport: ScanReport = {
        ...template,
        id: newId,
        device_id: MOCK_DEVICE_ID,
        business_profile: businessProfile,
        created_at: new Date().toISOString(),
        image_urls: imageUrls,
        title:
          docType === 'shop_lease'
            ? `Scanned Shop Lease (${pages.length} ${pages.length === 1 ? 'Page' : 'Pages'})`
            : `Scanned Supplier Quote (${pages.length} ${pages.length === 1 ? 'Page' : 'Pages'})`,
      };

      setScans((prev) => [newReport, ...prev]);
      return newReport;
    },
    [businessProfile]
  );

  const value = useMemo<AppContextValue>(
    () => ({
      deviceId: MOCK_DEVICE_ID,
      language,
      setLanguage,
      businessProfile,
      setBusinessProfile,
      scans,
      getScanById,
      getScanSummaries,
      addMockScan,
    }),
    [language, businessProfile, scans, getScanById, getScanSummaries, addMockScan]
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) {
    throw new Error('useApp must be used inside AppProvider');
  }
  return ctx;
}
