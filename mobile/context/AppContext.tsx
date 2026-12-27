import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import {
  EXPO_PUBLIC_API_URL,
  EXPO_PUBLIC_USE_MOCK,
  apiClient,
} from '@/services/api';
import { getOrCreateDeviceId } from '@/services/deviceId';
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
  deviceId: string | null;
  deviceReady: boolean;
  isMockMode: boolean;
  apiBaseUrl: string;
  apiConfigured: boolean;
  fontsLoaded: boolean;
  language: Language;
  setLanguage: (lang: Language) => void;
  businessProfile: BusinessProfile;
  setBusinessProfile: (profile: BusinessProfile) => void;
  scans: ScanReport[];
  summaries: ScanSummary[];
  scansLoading: boolean;
  scansRefreshing: boolean;
  scansError: string | null;
  reportLoadingById: Record<string, boolean>;
  reportErrorById: Record<string, string | null>;
  refreshScans: (options?: { isRefresh?: boolean }) => Promise<void>;
  fetchReportById: (id: string, options?: { force?: boolean }) => Promise<ScanReport | null>;
  upsertScanReport: (report: ScanReport) => void;
  getScanById: (id: string) => ScanReport | undefined;
  getScanSummaries: () => ScanSummary[];
  addMockScan: (docType: DocType, pages: CapturedPage[]) => ScanReport;
}

const AppContext = createContext<AppContextValue | null>(null);

function buildInitialReportsMap(): Record<string, ScanReport> {
  if (!EXPO_PUBLIC_USE_MOCK) return {};
  const map: Record<string, ScanReport> = {};
  for (const report of MOCK_SCAN_REPORTS) {
    map[report.id] = report;
  }
  return map;
}

export function AppProvider({
  children,
  fontsLoaded = false,
}: {
  children: React.ReactNode;
  fontsLoaded?: boolean;
}) {
  const isMockMode = EXPO_PUBLIC_USE_MOCK;
  const apiConfigured = apiClient.isConfigured;

  const [language, setLanguage] = useState<Language>('en');
  const [businessProfile, setBusinessProfile] = useState<BusinessProfile>('udyam_micro');
  const [deviceId, setDeviceId] = useState<string | null>(
    isMockMode ? MOCK_DEVICE_ID : null
  );
  const [deviceReady, setDeviceReady] = useState<boolean>(isMockMode);

  const [reportsById, setReportsById] = useState<Record<string, ScanReport>>(
    buildInitialReportsMap
  );
  const [summaries, setSummaries] = useState<ScanSummary[]>(() =>
    isMockMode ? MOCK_SCAN_REPORTS.map(deriveScanSummary) : []
  );

  const [scansLoading, setScansLoading] = useState<boolean>(!isMockMode);
  const [scansRefreshing, setScansRefreshing] = useState<boolean>(false);
  const [scansError, setScansError] = useState<string | null>(null);
  const [reportLoadingById, setReportLoadingById] = useState<Record<string, boolean>>({});
  const [reportErrorById, setReportErrorById] = useState<Record<string, string | null>>({});

  const reportsByIdRef = useRef(reportsById);
  useEffect(() => {
    reportsByIdRef.current = reportsById;
  }, [reportsById]);

  const activeDeviceIdRef = useRef<string | null>(deviceId);
  useEffect(() => {
    activeDeviceIdRef.current = deviceId;
  }, [deviceId]);

  const inFlightReportsRef = useRef<Map<string, Promise<ScanReport | null>>>(new Map());

  // Load persisted anonymous device UUID once on startup.
  useEffect(() => {
    let active = true;
    void getOrCreateDeviceId()
      .then((id) => {
        if (!active) return;
        setDeviceId(id);
        setDeviceReady(true);
      })
      .catch(() => {
        if (!active) return;
        setDeviceReady(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const refreshScans = useCallback(
    async (options?: { isRefresh?: boolean }) => {
      const isRefresh = Boolean(options?.isRefresh);

      if (isMockMode) {
        setScansError(null);
        setScansLoading(false);
        setScansRefreshing(false);
        return;
      }

      if (!apiConfigured) {
        setScansError(
          'Backend URL is not configured. Set EXPO_PUBLIC_API_URL or enable EXPO_PUBLIC_USE_MOCK=true.'
        );
        setScansLoading(false);
        setScansRefreshing(false);
        return;
      }

      let activeDevice = activeDeviceIdRef.current;
      if (!activeDevice) {
        activeDevice = await getOrCreateDeviceId();
        setDeviceId(activeDevice);
        setDeviceReady(true);
      }

      if (isRefresh) {
        setScansRefreshing(true);
      } else {
        setScansLoading(true);
      }
      setScansError(null);

      try {
        const list = await apiClient.listScans(activeDevice);
        setSummaries(list);
      } catch (err) {
        const message =
          err instanceof Error && err.message
            ? err.message
            : 'Could not load scans from the server.';
        setScansError(message);
      } finally {
        setScansLoading(false);
        setScansRefreshing(false);
      }
    },
    [apiConfigured, isMockMode]
  );

  // Initial live fetch once persisted device_id is ready.
  useEffect(() => {
    if (!deviceReady || isMockMode) return;
    void refreshScans({ isRefresh: false });
  }, [deviceReady, isMockMode, refreshScans]);

  const upsertScanReport = useCallback((report: ScanReport) => {
    setReportsById((prev) => ({
      ...prev,
      [report.id]: report,
    }));
    setReportErrorById((prev) => ({
      ...prev,
      [report.id]: null,
    }));
    const summary = deriveScanSummary(report);
    setSummaries((prev) => {
      const without = prev.filter((item) => item.id !== report.id);
      return [summary, ...without];
    });
  }, []);

  const fetchReportById = useCallback(
    async (id: string, options?: { force?: boolean }): Promise<ScanReport | null> => {
      if (!id) return null;
      const force = Boolean(options?.force);

      if (!force && reportsByIdRef.current[id]) {
        return reportsByIdRef.current[id];
      }

      const existing = inFlightReportsRef.current.get(id);
      if (existing && !force) {
        return existing;
      }

      if (isMockMode) {
        const found = reportsByIdRef.current[id] ?? null;
        if (!found) {
          setReportErrorById((prev) => ({ ...prev, [id]: 'Scan report not found.' }));
        }
        return found;
      }

      const promise = (async (): Promise<ScanReport | null> => {
        setReportLoadingById((prev) => ({ ...prev, [id]: true }));
        setReportErrorById((prev) => ({ ...prev, [id]: null }));

        try {
          let activeDevice = activeDeviceIdRef.current;
          if (!activeDevice) {
            activeDevice = await getOrCreateDeviceId();
            setDeviceId(activeDevice);
            setDeviceReady(true);
          }

          const report = await apiClient.getScanReport(id, activeDevice);
          upsertScanReport(report);
          return report;
        } catch (err) {
          const message =
            err instanceof Error && err.message
              ? err.message
              : 'Could not load this report from the server.';
          setReportErrorById((prev) => ({ ...prev, [id]: message }));
          return null;
        } finally {
          setReportLoadingById((prev) => ({ ...prev, [id]: false }));
          inFlightReportsRef.current.delete(id);
        }
      })();

      inFlightReportsRef.current.set(id, promise);
      return promise;
    },
    [isMockMode, upsertScanReport]
  );

  const getScanById = useCallback(
    (id: string) => reportsById[id],
    [reportsById]
  );

  const getScanSummaries = useCallback(() => summaries, [summaries]);

  const scans = useMemo(
    () =>
      summaries
        .map((s) => reportsById[s.id])
        .filter((r): r is ScanReport => Boolean(r)),
    [reportsById, summaries]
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
        device_id: deviceId ?? MOCK_DEVICE_ID,
        business_profile: businessProfile,
        created_at: new Date().toISOString(),
        image_urls: imageUrls,
        title:
          docType === 'shop_lease'
            ? `Scanned Shop Lease (${pages.length} ${pages.length === 1 ? 'Page' : 'Pages'})`
            : `Scanned Supplier Quote (${pages.length} ${pages.length === 1 ? 'Page' : 'Pages'})`,
      };

      upsertScanReport(newReport);
      return newReport;
    },
    [businessProfile, deviceId, upsertScanReport]
  );

  const value = useMemo<AppContextValue>(
    () => ({
      deviceId,
      deviceReady,
      isMockMode,
      apiBaseUrl: EXPO_PUBLIC_API_URL,
      apiConfigured,
      fontsLoaded,
      language,
      setLanguage,
      businessProfile,
      setBusinessProfile,
      scans,
      summaries,
      scansLoading,
      scansRefreshing,
      scansError,
      reportLoadingById,
      reportErrorById,
      refreshScans,
      fetchReportById,
      upsertScanReport,
      getScanById,
      getScanSummaries,
      addMockScan,
    }),
    [
      addMockScan,
      apiConfigured,
      businessProfile,
      deviceId,
      deviceReady,
      fetchReportById,
      fontsLoaded,
      getScanById,
      getScanSummaries,
      isMockMode,
      language,
      refreshScans,
      reportErrorById,
      reportLoadingById,
      scans,
      scansError,
      scansLoading,
      scansRefreshing,
      summaries,
      upsertScanReport,
    ]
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
