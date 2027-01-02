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
  ApiError,
  EXPO_PUBLIC_API_URL,
  EXPO_PUBLIC_USE_MOCK,
  apiClient,
} from '@/services/api';
import {
  clearRevokedDeviceSession,
  initializeDeviceSession,
  reconnectDeviceSession,
  rotateDeviceSession,
} from '@/services/deviceId';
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

export interface AuthOperationResult {
  ok: boolean;
  deviceId: string | null;
  error: string | null;
}

export interface MediaRefreshResult {
  ok: boolean;
  report: ScanReport | null;
  authExpired: boolean;
  error: string | null;
}

export interface DeleteScanResult {
  ok: boolean;
  notFound: boolean;
  authExpired: boolean;
  status?: number;
  error: string | null;
}

export interface DeleteDeviceResult {
  ok: boolean;
  status?: 'revoked' | 'revoked_partial_cleanup';
  deviceRevoked: boolean;
  deletedScans: number;
  failedScans: number;
  authExpired: boolean;
  error: string | null;
}

interface AppContextValue {
  deviceId: string | null;
  deviceReady: boolean;
  deviceAuthError: string | null;
  deviceAuthExpired: boolean;
  deviceReconnecting: boolean;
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
  retryDeviceAuth: () => Promise<AuthOperationResult>;
  reconnectAsNewDevice: () => Promise<AuthOperationResult>;
  reportAuthExpired: (message?: string) => void;
  rotateDeviceCredentials: () => Promise<boolean>;
  refreshScans: (options?: { isRefresh?: boolean }) => Promise<void>;
  fetchReportById: (id: string, options?: { force?: boolean }) => Promise<ScanReport | null>;
  refreshReportMedia: (id: string) => Promise<MediaRefreshResult>;
  deleteScan: (id: string) => Promise<DeleteScanResult>;
  deleteDeviceData: (options?: { purgeData?: boolean }) => Promise<DeleteDeviceResult>;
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
  const [deviceAuthError, setDeviceAuthError] = useState<string | null>(null);
  const [deviceAuthExpired, setDeviceAuthExpired] = useState<boolean>(false);
  const [deviceReconnecting, setDeviceReconnecting] = useState<boolean>(false);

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

  const deviceReadyRef = useRef<boolean>(deviceReady);
  useEffect(() => {
    deviceReadyRef.current = deviceReady;
  }, [deviceReady]);

  const deviceAuthExpiredRef = useRef<boolean>(deviceAuthExpired);
  useEffect(() => {
    deviceAuthExpiredRef.current = deviceAuthExpired;
  }, [deviceAuthExpired]);

  const deviceAuthErrorRef = useRef<string | null>(deviceAuthError);
  useEffect(() => {
    deviceAuthErrorRef.current = deviceAuthError;
  }, [deviceAuthError]);

  const identityEpochRef = useRef<number>(0);
  const reconnectingRef = useRef<boolean>(false);
  const deletingDeviceRef = useRef<boolean>(false);
  const skipNextAutoRefreshRef = useRef<boolean>(false);

  const inFlightReportsRef = useRef<Map<string, Promise<ScanReport | null>>>(new Map());
  const inFlightForceReportsRef = useRef<Map<string, Promise<ScanReport | null>>>(new Map());

  const reportAuthExpired = useCallback((message?: string) => {
    if (reconnectingRef.current) return;
    const resolved =
      message && message.trim()
        ? message.trim()
        : 'Device authentication failed. Please reconnect as a new device.';
    deviceAuthExpiredRef.current = true;
    deviceAuthErrorRef.current = resolved;
    setDeviceAuthExpired(true);
    setDeviceAuthError(resolved);
    setScansError(resolved);
  }, []);

  const ensureAuthenticatedSession = useCallback(async (): Promise<AuthOperationResult> => {
    if (isMockMode) {
      return { ok: true, deviceId: MOCK_DEVICE_ID, error: null };
    }
    if (!apiConfigured) {
      const msg =
        'Backend URL is not configured. Set EXPO_PUBLIC_API_URL or enable EXPO_PUBLIC_USE_MOCK=true.';
      deviceAuthErrorRef.current = msg;
      setDeviceAuthError(msg);
      setScansError(msg);
      setDeviceReady(false);
      deviceReadyRef.current = false;
      setScansLoading(false);
      setScansRefreshing(false);
      return { ok: false, deviceId: null, error: msg };
    }
    const epoch = identityEpochRef.current;
    try {
      const creds = await initializeDeviceSession(() => apiClient.registerDevice());
      if (epoch !== identityEpochRef.current || reconnectingRef.current) {
        return {
          ok: false,
          deviceId: null,
          error: 'Device session changed while initializing.',
        };
      }
      apiClient.setAuthToken(creds.deviceToken);
      setDeviceId(creds.deviceId);
      activeDeviceIdRef.current = creds.deviceId;
      deviceAuthErrorRef.current = null;
      setDeviceAuthError(null);
      setDeviceAuthExpired(false);
      deviceAuthExpiredRef.current = false;
      setDeviceReady(true);
      deviceReadyRef.current = true;
      return { ok: true, deviceId: creds.deviceId, error: null };
    } catch (err) {
      const message =
        err instanceof Error && err.message
          ? err.message
          : 'Could not register this device securely. Please retry.';
      if (epoch !== identityEpochRef.current || reconnectingRef.current) {
        return { ok: false, deviceId: null, error: message };
      }
      apiClient.setAuthToken(null);
      deviceAuthErrorRef.current = message;
      setDeviceAuthError(message);
      setScansError(message);
      setDeviceReady(false);
      deviceReadyRef.current = false;
      setScansLoading(false);
      setScansRefreshing(false);
      return { ok: false, deviceId: null, error: message };
    }
  }, [apiConfigured, isMockMode]);

  // Load persisted SecureStore credentials (or register once) before any API calls.
  useEffect(() => {
    if (isMockMode) return;
    let active = true;
    void (async () => {
      if (!active) return;
      await ensureAuthenticatedSession();
    })();
    return () => {
      active = false;
    };
  }, [ensureAuthenticatedSession, isMockMode]);

  const retryDeviceAuth = useCallback(async (): Promise<AuthOperationResult> => {
    if (isMockMode) {
      return { ok: true, deviceId: MOCK_DEVICE_ID, error: null };
    }
    if (deviceAuthExpiredRef.current) {
      return {
        ok: false,
        deviceId: null,
        error:
          deviceAuthErrorRef.current ??
          'This device session is no longer valid. Please reconnect as a new device.',
      };
    }
    if (reconnectingRef.current || deletingDeviceRef.current) {
      return {
        ok: false,
        deviceId: null,
        error: 'Device reconnect is already in progress.',
      };
    }
    if (deviceReadyRef.current && activeDeviceIdRef.current) {
      setScansLoading(false);
      return { ok: true, deviceId: activeDeviceIdRef.current, error: null };
    }
    const epoch = identityEpochRef.current;
    setScansLoading(true);
    setScansError(null);
    deviceAuthErrorRef.current = null;
    setDeviceAuthError(null);
    try {
      return await ensureAuthenticatedSession();
    } finally {
      if (epoch === identityEpochRef.current && !reconnectingRef.current) {
        setScansLoading(false);
      }
    }
  }, [ensureAuthenticatedSession, isMockMode]);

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

      if (reconnectingRef.current) {
        return;
      }

      const epoch = identityEpochRef.current;

      if (!deviceReadyRef.current || !activeDeviceIdRef.current) {
        const authResult = await ensureAuthenticatedSession();
        if (!authResult.ok || epoch !== identityEpochRef.current || reconnectingRef.current) {
          return;
        }
      }

      if (isRefresh) {
        setScansRefreshing(true);
      } else {
        setScansLoading(true);
      }
      setScansError(null);

      try {
        const list = await apiClient.listScans();
        if (epoch !== identityEpochRef.current) {
          return;
        }
        setSummaries(list);
        deviceAuthExpiredRef.current = false;
        deviceAuthErrorRef.current = null;
        setDeviceAuthExpired(false);
        setDeviceAuthError(null);
      } catch (err) {
        if (epoch !== identityEpochRef.current) {
          return;
        }
        const message =
          err instanceof Error && err.message
            ? err.message
            : 'Could not load scans from the server.';
        if (err instanceof ApiError && err.status === 401) {
          deviceAuthExpiredRef.current = true;
          deviceAuthErrorRef.current = message;
          setDeviceAuthExpired(true);
          setDeviceAuthError(message);
        }
        setScansError(message);
      } finally {
        if (epoch === identityEpochRef.current) {
          setScansLoading(false);
          setScansRefreshing(false);
        }
      }
    },
    [apiConfigured, ensureAuthenticatedSession, isMockMode]
  );

  /**
   * Explicit user-confirmed recovery flow after an unrecoverable 401/auth rejection.
   * Never invoked automatically. Prevents concurrent runs, clears old local credentials
   * strictly, clears the in-memory bearer token, registers a brand-new anonymous device,
   * and refreshes history under the new identity.
   */
  const reconnectAsNewDevice = useCallback(async (): Promise<AuthOperationResult> => {
    if (isMockMode) {
      return { ok: true, deviceId: MOCK_DEVICE_ID, error: null };
    }
    if (!apiConfigured) {
      const msg =
        'Backend URL is not configured. Set EXPO_PUBLIC_API_URL or enable EXPO_PUBLIC_USE_MOCK=true.';
      return { ok: false, deviceId: null, error: msg };
    }
    if (reconnectingRef.current || deletingDeviceRef.current) {
      return {
        ok: false,
        deviceId: null,
        error: 'Device reconnect is already in progress.',
      };
    }

    reconnectingRef.current = true;
    setDeviceReconnecting(true);
    setScansLoading(true);
    setScansRefreshing(false);
    setScansError(null);

    let clearedLocalCredentials = false;
    let reconnectEpoch = identityEpochRef.current;
    try {
      const next = await reconnectDeviceSession(() => apiClient.registerDevice(), {
        onCredentialsCleared: () => {
          clearedLocalCredentials = true;
          identityEpochRef.current += 1;
          reconnectEpoch = identityEpochRef.current;
          inFlightReportsRef.current.clear();
          inFlightForceReportsRef.current.clear();
          apiClient.setAuthToken(null);
          activeDeviceIdRef.current = null;
          deviceReadyRef.current = false;
          setDeviceId(null);
          setDeviceReady(false);
          setReportsById({});
          setSummaries([]);
          setReportLoadingById({});
          setReportErrorById({});
        },
      });

      if (reconnectEpoch !== identityEpochRef.current) {
        return {
          ok: false,
          deviceId: null,
          error: 'Device session changed during reconnect.',
        };
      }

      apiClient.setAuthToken(next.deviceToken);
      activeDeviceIdRef.current = next.deviceId;
      deviceReadyRef.current = true;
      deviceAuthExpiredRef.current = false;
      deviceAuthErrorRef.current = null;
      skipNextAutoRefreshRef.current = true;
      setDeviceId(next.deviceId);
      setDeviceReady(true);
      setDeviceAuthError(null);
      setDeviceAuthExpired(false);
      setScansError(null);

      // Release reconnect guard before refreshing history under the new identity epoch.
      reconnectingRef.current = false;
      await refreshScans({ isRefresh: false });
      return { ok: true, deviceId: next.deviceId, error: null };
    } catch (err) {
      const message =
        err instanceof Error && err.message
          ? err.message
          : 'Could not reconnect as a new device. Please check your connection and try again.';
      identityEpochRef.current += 1;
      inFlightReportsRef.current.clear();
      inFlightForceReportsRef.current.clear();
      apiClient.setAuthToken(null);
      activeDeviceIdRef.current = null;
      deviceReadyRef.current = false;
      deviceAuthErrorRef.current = message;
      setDeviceId(null);
      setDeviceReady(false);
      setDeviceAuthError(message);
      setScansError(message);
      setReportLoadingById({});
      // If old local credentials could NOT be deleted, keep expired state so user stays
      // on the recovery card; if they were cleared and registration failed transiently,
      // allow ordinary Retry to re-attempt registration once back online.
      const keepExpired = !clearedLocalCredentials;
      deviceAuthExpiredRef.current = keepExpired;
      setDeviceAuthExpired(keepExpired);
      setScansLoading(false);
      setScansRefreshing(false);
      return { ok: false, deviceId: null, error: message };
    } finally {
      reconnectingRef.current = false;
      setDeviceReconnecting(false);
    }
  }, [apiConfigured, isMockMode, refreshScans]);

  /**
   * Explicit manual bearer-token rotation (never invoked automatically on startup).
   * Cannot run during reconnect, does not retry on failure, and marks HTTP 401 as
   * expired without automatically deleting local credentials.
   */
  const rotateDeviceCredentials = useCallback(async (): Promise<boolean> => {
    if (isMockMode || !apiConfigured || reconnectingRef.current) return false;
    const epoch = identityEpochRef.current;
    try {
      const next = await rotateDeviceSession((currentToken) =>
        apiClient.rotateDeviceToken(currentToken)
      );
      if (epoch !== identityEpochRef.current || reconnectingRef.current) {
        return false;
      }
      apiClient.setAuthToken(next.deviceToken);
      setDeviceId(next.deviceId);
      activeDeviceIdRef.current = next.deviceId;
      deviceAuthExpiredRef.current = false;
      deviceAuthErrorRef.current = null;
      setDeviceAuthExpired(false);
      setDeviceAuthError(null);
      return true;
    } catch (err) {
      if (epoch !== identityEpochRef.current || reconnectingRef.current) {
        return false;
      }
      const message =
        err instanceof Error && err.message
          ? err.message
          : 'Could not rotate device credentials.';
      if (err instanceof ApiError && err.status === 401) {
        deviceAuthExpiredRef.current = true;
        deviceAuthErrorRef.current = message;
        setDeviceAuthExpired(true);
        setScansError(message);
      } else {
        deviceAuthErrorRef.current = message;
      }
      setDeviceAuthError(message);
      return false;
    }
  }, [apiConfigured, isMockMode]);

  // Initial live fetch once SecureStore session initialization succeeds.
  useEffect(() => {
    if (!deviceReady || !deviceId || isMockMode) return;
    if (skipNextAutoRefreshRef.current) {
      skipNextAutoRefreshRef.current = false;
      return;
    }
    void refreshScans({ isRefresh: false });
  }, [deviceId, deviceReady, isMockMode, refreshScans]);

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

      const existing = force
        ? inFlightForceReportsRef.current.get(id)
        : inFlightReportsRef.current.get(id) ?? inFlightForceReportsRef.current.get(id);
      if (existing) {
        return existing;
      }

      if (isMockMode) {
        const found = reportsByIdRef.current[id] ?? null;
        if (!found) {
          setReportErrorById((prev) => ({ ...prev, [id]: 'Scan report not found.' }));
        }
        return found;
      }

      if (reconnectingRef.current) {
        return null;
      }

      const epoch = identityEpochRef.current;

      let promise: Promise<ScanReport | null> | null = null;
      const runFetch = (async (): Promise<ScanReport | null> => {
        setReportLoadingById((prev) => ({ ...prev, [id]: true }));
        setReportErrorById((prev) => ({ ...prev, [id]: null }));

        try {
          if (!deviceReadyRef.current || !activeDeviceIdRef.current) {
            const authResult = await ensureAuthenticatedSession();
            if (epoch !== identityEpochRef.current || reconnectingRef.current) {
              return null;
            }
            if (!authResult.ok) {
              setReportErrorById((prev) => ({
                ...prev,
                [id]: authResult.error ?? 'Could not verify this device session. Please retry.',
              }));
              return null;
            }
          }

          const report = await apiClient.getScanReport(id);
          if (epoch !== identityEpochRef.current) {
            return null;
          }
          deviceAuthExpiredRef.current = false;
          deviceAuthErrorRef.current = null;
          setDeviceAuthExpired(false);
          setDeviceAuthError(null);
          upsertScanReport(report);
          return report;
        } catch (err) {
          if (epoch !== identityEpochRef.current) {
            return null;
          }
          const message =
            err instanceof Error && err.message
              ? err.message
              : 'Could not load this report from the server.';
          if (err instanceof ApiError && err.status === 401) {
            deviceAuthExpiredRef.current = true;
            deviceAuthErrorRef.current = message;
            setDeviceAuthExpired(true);
            setDeviceAuthError(message);
          }
          setReportErrorById((prev) => ({ ...prev, [id]: message }));
          return null;
        } finally {
          if (epoch === identityEpochRef.current) {
            setReportLoadingById((prev) => ({ ...prev, [id]: false }));
          }
          if (promise && inFlightReportsRef.current.get(id) === promise) {
            inFlightReportsRef.current.delete(id);
          }
          if (promise && inFlightForceReportsRef.current.get(id) === promise) {
            inFlightForceReportsRef.current.delete(id);
          }
        }
      })();
      promise = runFetch;

      if (force) {
        inFlightForceReportsRef.current.set(id, promise);
      } else {
        inFlightReportsRef.current.set(id, promise);
      }
      return promise;
    },
    [ensureAuthenticatedSession, isMockMode, upsertScanReport]
  );

  /**
   * Single-flight authenticated report refresh used when signed image/audio URLs expire (M-2).
   * Explicitly separates HTTP 401 device authentication failure from media URL expiry.
   */
  const refreshReportMedia = useCallback(
    async (id: string): Promise<MediaRefreshResult> => {
      if (!id || isMockMode) {
        return { ok: false, report: null, authExpired: false, error: null };
      }
      if (deviceAuthExpiredRef.current) {
        return {
          ok: false,
          report: null,
          authExpired: true,
          error: deviceAuthErrorRef.current,
        };
      }
      if (reconnectingRef.current) {
        return { ok: false, report: null, authExpired: false, error: null };
      }
      const report = await fetchReportById(id, { force: true });
      if (deviceAuthExpiredRef.current) {
        return {
          ok: false,
          report: null,
          authExpired: true,
          error: deviceAuthErrorRef.current,
        };
      }
      if (!report) {
        return {
          ok: false,
          report: null,
          authExpired: false,
          error: 'Could not refresh media URLs.',
        };
      }
      return { ok: true, report, authExpired: false, error: null };
    },
    [fetchReportById, isMockMode]
  );

  const getScanById = useCallback(
    (id: string) => reportsById[id],
    [reportsById]
  );

  /**
   * Owner-authorized single scan deletion. Never optimistically removes local
   * history before server confirmation (404 removes already-deleted stale rows).
   */
  const deleteScan = useCallback(
    async (id: string): Promise<DeleteScanResult> => {
      if (!id) {
        return { ok: false, notFound: true, authExpired: false, error: 'Scan not found.' };
      }
      const epoch = identityEpochRef.current;
      try {
        await apiClient.deleteScan(id);
        if (epoch !== identityEpochRef.current) {
          return { ok: false, notFound: false, authExpired: false, error: 'Session changed.' };
        }
        setReportsById((prev) => {
          const next = { ...prev };
          delete next[id];
          return next;
        });
        setSummaries((prev) => prev.filter((item) => item.id !== id));
        setReportErrorById((prev) => {
          const next = { ...prev };
          delete next[id];
          return next;
        });
        return { ok: true, notFound: false, authExpired: false, error: null };
      } catch (err) {
        if (epoch !== identityEpochRef.current) {
          return { ok: false, notFound: false, authExpired: false, error: 'Session changed.' };
        }
        const message =
          err instanceof Error && err.message
            ? err.message
            : 'Could not delete this report.';
        if (err instanceof ApiError && err.status === 401) {
          deviceAuthExpiredRef.current = true;
          deviceAuthErrorRef.current = message;
          setDeviceAuthExpired(true);
          setDeviceAuthError(message);
          return { ok: false, notFound: false, authExpired: true, status: 401, error: message };
        }
        if (err instanceof ApiError && err.status === 404) {
          setReportsById((prev) => {
            const next = { ...prev };
            delete next[id];
            return next;
          });
          setSummaries((prev) => prev.filter((item) => item.id !== id));
          return { ok: false, notFound: true, authExpired: false, status: 404, error: message };
        }
        const status = err instanceof ApiError ? err.status : undefined;
        return { ok: false, notFound: false, authExpired: false, status, error: message };
      }
    },
    []
  );

  /**
   * Owner-authorized device revocation + optional full scan deletion.
   * Clears SecureStore credentials ONLY after server confirms revocation.
   */
  const deleteDeviceData = useCallback(
    async (options?: { purgeData?: boolean }): Promise<DeleteDeviceResult> => {
      const purgeData = options?.purgeData ?? true;
      if (reconnectingRef.current || deletingDeviceRef.current) {
        return {
          ok: false,
          deviceRevoked: false,
          deletedScans: 0,
          failedScans: 0,
          authExpired: false,
          error: 'Device session update already in progress.',
        };
      }
      deletingDeviceRef.current = true;
      try {
        const res = await apiClient.deleteDevice({ purgeData });
        if (!res.deviceRevoked) {
          return {
            ok: false,
            deviceRevoked: false,
            deletedScans: res.deletedScans,
            failedScans: res.failedScans,
            authExpired: false,
            error: 'Server did not confirm device revocation.',
          };
        }

        // Clear local state & SecureStore strictly AFTER server confirms revocation.
        identityEpochRef.current += 1;
        inFlightReportsRef.current.clear();
        inFlightForceReportsRef.current.clear();
        apiClient.setAuthToken(null);
        await clearRevokedDeviceSession();
        activeDeviceIdRef.current = null;
        deviceReadyRef.current = false;
        deviceAuthExpiredRef.current = false;
        deviceAuthErrorRef.current = null;
        setDeviceId(null);
        setDeviceReady(false);
        setDeviceAuthExpired(false);
        setDeviceAuthError(null);
        setReportsById({});
        setSummaries([]);
        setReportLoadingById({});
        setReportErrorById({});
        setScansError(null);

        return {
          ok: res.failedScans === 0,
          status: res.status,
          deviceRevoked: true,
          deletedScans: res.deletedScans,
          failedScans: res.failedScans,
          authExpired: false,
          error: null,
        };
      } catch (err) {
        const message =
          err instanceof Error && err.message
            ? err.message
            : 'Could not revoke device.';
        if (err instanceof ApiError && err.status === 401) {
          deviceAuthExpiredRef.current = true;
          deviceAuthErrorRef.current = message;
          setDeviceAuthExpired(true);
          setDeviceAuthError(message);
          return {
            ok: false,
            deviceRevoked: false,
            deletedScans: 0,
            failedScans: 0,
            authExpired: true,
            error: message,
          };
        }
        return {
          ok: false,
          deviceRevoked: false,
          deletedScans: 0,
          failedScans: 0,
          authExpired: false,
          error: message,
        };
      } finally {
        deletingDeviceRef.current = false;
      }
    },
    []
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
      deviceAuthError,
      deviceAuthExpired,
      deviceReconnecting,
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
      retryDeviceAuth,
      reconnectAsNewDevice,
      reportAuthExpired,
      rotateDeviceCredentials,
      refreshScans,
      fetchReportById,
      refreshReportMedia,
      deleteScan,
      deleteDeviceData,
      upsertScanReport,
      getScanById,
      getScanSummaries,
      addMockScan,
    }),
    [
      addMockScan,
      apiConfigured,
      businessProfile,
      deviceAuthError,
      deviceAuthExpired,
      deviceId,
      deviceReady,
      deviceReconnecting,
      fetchReportById,
      fontsLoaded,
      getScanById,
      getScanSummaries,
      isMockMode,
      language,
      reconnectAsNewDevice,
      refreshScans,
      refreshReportMedia,
      deleteScan,
      deleteDeviceData,
      reportAuthExpired,
      reportErrorById,
      reportLoadingById,
      retryDeviceAuth,
      rotateDeviceCredentials,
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
