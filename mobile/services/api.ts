import type {
  BusinessProfile,
  DocType,
  Language,
  LegibilityResponse,
  ScanReport,
  ScanSummary,
} from '../types/api';
import {
  MOCK_LEGIBILITY_CLEAR,
  MOCK_SCAN_REPORTS,
  deriveScanSummary,
} from './mockData';

export const DEFAULT_LEGIBILITY_TIMEOUT_MS = 20_000;
export const DEFAULT_SCAN_TIMEOUT_MS = 90_000;
export const DEFAULT_LIST_TIMEOUT_MS = 15_000;
export const DEFAULT_REPORT_TIMEOUT_MS = 15_000;

export type ApiErrorCode =
  | 'CONFIG_ERROR'
  | 'TIMEOUT'
  | 'NETWORK_ERROR'
  | 'HTTP_ERROR'
  | 'PARSE_ERROR';

export class ApiError extends Error {
  readonly code: ApiErrorCode;
  readonly status?: number;
  readonly retryable: boolean;

  constructor(
    code: ApiErrorCode,
    message: string,
    options?: { status?: number; retryable?: boolean }
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = options?.status;
    this.retryable = options?.retryable ?? code !== 'CONFIG_ERROR';
  }
}

export interface UploadImageFile {
  uri: string;
  name: string;
  type: string;
}

export interface SubmitScanParams {
  files: UploadImageFile[];
  deviceId: string;
  docType: DocType;
  businessProfile: BusinessProfile;
  language: Language;
}

export interface ApiClientConfig {
  baseUrl?: string;
  useMock?: boolean;
  fetchImpl?: typeof fetch;
  platformOS?: string;
  legibilityTimeoutMs?: number;
  scanTimeoutMs?: number;
  listTimeoutMs?: number;
  reportTimeoutMs?: number;
}

export function parseUseMockEnv(raw?: string | null): boolean {
  if (!raw) return false;
  const normalized = raw.trim().toLowerCase();
  return (
    normalized === 'true' ||
    normalized === '1' ||
    normalized === 'yes' ||
    normalized === 'on'
  );
}

export function normalizeBaseUrl(raw?: string | null): string {
  if (!raw) return '';
  return raw.trim().replace(/\/+$/, '');
}

export function buildApiUrl(
  baseUrl: string,
  path: string,
  query?: Record<string, string | number | undefined>
): string {
  const cleanBase = normalizeBaseUrl(baseUrl);
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  let url = `${cleanBase}${cleanPath}`;

  if (query) {
    const parts: string[] = [];
    for (const [key, value] of Object.entries(query)) {
      if (value === undefined) continue;
      parts.push(`${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`);
    }
    if (parts.length > 0) {
      url += `?${parts.join('&')}`;
    }
  }

  return url;
}

/**
 * Resolves relative backend media paths (e.g. `/api/media/...?device_id=...`)
 * against the configured API base URL without duplicating existing query params.
 * Absolute `http://`, `https://`, and `file://` URLs are returned unchanged.
 */
export function resolveMediaUrl(
  url: string | null | undefined,
  baseUrl: string
): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  if (!trimmed) return null;
  if (/^(https?:\/\/|file:\/\/)/i.test(trimmed)) {
    return trimmed;
  }
  const cleanBase = normalizeBaseUrl(baseUrl);
  if (!cleanBase) return trimmed;
  if (trimmed.startsWith('/')) {
    return `${cleanBase}${trimmed}`;
  }
  return `${cleanBase}/${trimmed}`;
}

export function normalizeReportMediaUrls(report: ScanReport, baseUrl: string): ScanReport {
  return {
    ...report,
    image_urls: report.image_urls
      .map((uri) => resolveMediaUrl(uri, baseUrl))
      .filter((uri): uri is string => uri !== null),
    audio_summary_url: resolveMediaUrl(report.audio_summary_url, baseUrl),
    findings: report.findings.map((finding) => ({
      ...finding,
      audio_url: resolveMediaUrl(finding.audio_url, baseUrl),
    })),
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function validateLegibilityPayload(data: unknown): LegibilityResponse {
  if (
    !isRecord(data) ||
    typeof data.is_legible !== 'boolean' ||
    typeof data.blur_score !== 'number' ||
    typeof data.brightness_score !== 'number' ||
    typeof data.message_en !== 'string' ||
    typeof data.message_kn !== 'string'
  ) {
    throw new ApiError('PARSE_ERROR', 'Unexpected legibility response from server.', {
      retryable: true,
    });
  }
  return data as unknown as LegibilityResponse;
}

function validateScanReportPayload(data: unknown): ScanReport {
  if (
    !isRecord(data) ||
    typeof data.id !== 'string' ||
    typeof data.device_id !== 'string' ||
    typeof data.title !== 'string' ||
    (data.doc_type !== 'shop_lease' && data.doc_type !== 'supplier_quote') ||
    !Array.isArray(data.image_urls) ||
    !isRecord(data.cost_breakdown) ||
    !Array.isArray(data.findings)
  ) {
    throw new ApiError('PARSE_ERROR', 'Unexpected scan report response from server.', {
      retryable: true,
    });
  }
  return data as unknown as ScanReport;
}

function validateScanSummariesPayload(data: unknown): ScanSummary[] {
  if (!Array.isArray(data)) {
    throw new ApiError('PARSE_ERROR', 'Unexpected scans list response from server.', {
      retryable: true,
    });
  }
  for (const item of data) {
    if (
      !isRecord(item) ||
      typeof item.id !== 'string' ||
      typeof item.title !== 'string' ||
      (item.doc_type !== 'shop_lease' && item.doc_type !== 'supplier_quote') ||
      typeof item.status_badge !== 'string'
    ) {
      throw new ApiError('PARSE_ERROR', 'Invalid scan summary entry from server.', {
        retryable: true,
      });
    }
  }
  return data as unknown as ScanSummary[];
}

function parseErrorDetail(bodyText: string, status: number): string {
  try {
    const parsed = JSON.parse(bodyText) as unknown;
    if (isRecord(parsed)) {
      if (typeof parsed.detail === 'string' && parsed.detail.trim()) {
        return parsed.detail.trim();
      }
      if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
        const messages = parsed.detail
          .map((item) => {
            if (typeof item === 'string') return item.trim();
            if (isRecord(item) && typeof item.msg === 'string') {
              const loc = Array.isArray(item.loc)
                ? item.loc
                    .filter((part) => typeof part === 'string' || typeof part === 'number')
                    .join('.')
                : '';
              return loc ? `${loc}: ${item.msg.trim()}` : item.msg.trim();
            }
            return '';
          })
          .filter(Boolean);
        if (messages.length > 0) {
          return messages.join('; ');
        }
      }
    }
  } catch {
    // Fall through to status-specific copy.
  }

  switch (status) {
    case 400:
      return 'Invalid request or unreadable image.';
    case 404:
      return 'Scan report not found for this device.';
    case 413:
      return 'Uploaded image is too large. Please retake or pick a smaller photo.';
    case 502:
      return 'Document analysis service is temporarily unavailable.';
    default:
      return `Server returned error (${status}).`;
  }
}

function detectPlatformOS(): string {
  try {
    // Avoid static react-native import so pure Node verification scripts can import api.ts directly.
    const nav = globalThis as { document?: unknown };
    return nav.document ? 'web' : 'native';
  } catch {
    return 'native';
  }
}

async function appendUploadFile(
  formData: FormData,
  fieldName: string,
  file: UploadImageFile,
  fetchImpl: typeof fetch,
  platformOS: string
): Promise<void> {
  if (platformOS === 'web') {
    const fileRes = await fetchImpl(file.uri);
    const blob = await fileRes.blob();
    formData.append(fieldName, blob, file.name);
    return;
  }

  // React Native multipart FormData file descriptor.
  formData.append(fieldName, {
    uri: file.uri,
    name: file.name,
    type: file.type,
  } as unknown as Blob);
}

export function createApiClient(config: ApiClientConfig = {}) {
  const baseUrl = normalizeBaseUrl(config.baseUrl);
  const useMock = Boolean(config.useMock);
  const fetchImpl = config.fetchImpl ?? globalThis.fetch;
  const platformOS = config.platformOS ?? detectPlatformOS();
  const legibilityTimeoutMs = config.legibilityTimeoutMs ?? DEFAULT_LEGIBILITY_TIMEOUT_MS;
  const scanTimeoutMs = config.scanTimeoutMs ?? DEFAULT_SCAN_TIMEOUT_MS;
  const listTimeoutMs = config.listTimeoutMs ?? DEFAULT_LIST_TIMEOUT_MS;
  const reportTimeoutMs = config.reportTimeoutMs ?? DEFAULT_REPORT_TIMEOUT_MS;

  // In-memory store for offline mock submissions.
  let mockReports: ScanReport[] = [...MOCK_SCAN_REPORTS];

  const ensureConfigured = () => {
    if (!baseUrl) {
      throw new ApiError(
        'CONFIG_ERROR',
        'Backend URL is not configured. Set EXPO_PUBLIC_API_URL or enable EXPO_PUBLIC_USE_MOCK=true.',
        { retryable: false }
      );
    }
    if (typeof fetchImpl !== 'function') {
      throw new ApiError('CONFIG_ERROR', 'Fetch API is not available in this environment.', {
        retryable: false,
      });
    }
  };

  const requestJson = async (
    url: string,
    init: RequestInit,
    timeoutMs: number
  ): Promise<unknown> => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort();
    }, timeoutMs);

    try {
      const response = await fetchImpl(url, {
        ...init,
        signal: controller.signal,
      });

      const bodyText = await response.text();
      if (!response.ok) {
        throw new ApiError('HTTP_ERROR', parseErrorDetail(bodyText, response.status), {
          status: response.status,
          retryable: response.status >= 500 || response.status === 408 || response.status === 429,
        });
      }

      if (!bodyText) {
        throw new ApiError('PARSE_ERROR', 'Server returned an empty response.', {
          status: response.status,
          retryable: true,
        });
      }

      try {
        return JSON.parse(bodyText) as unknown;
      } catch {
        throw new ApiError('PARSE_ERROR', 'Could not parse server JSON response.', {
          status: response.status,
          retryable: true,
        });
      }
    } catch (error) {
      if (error instanceof ApiError) {
        throw error;
      }
      const errName = error instanceof Error ? error.name : '';
      if (errName === 'AbortError') {
        throw new ApiError(
          'TIMEOUT',
          'Request timed out. Check your connection and try again.',
          { retryable: true }
        );
      }
      throw new ApiError(
        'NETWORK_ERROR',
        'Could not reach the Kavach server. Check your internet connection and API URL.',
        { retryable: true }
      );
    } finally {
      clearTimeout(timer);
    }
  };

  return {
    baseUrl,
    isMockMode: useMock,
    isConfigured: useMock || baseUrl.length > 0,

    async checkLegibility(
      file: UploadImageFile,
      pageNumber: number
    ): Promise<LegibilityResponse> {
      if (useMock) {
        return MOCK_LEGIBILITY_CLEAR;
      }
      ensureConfigured();

      const formData = new FormData();
      await appendUploadFile(formData, 'file', file, fetchImpl, platformOS);
      formData.append('page_number', String(Math.max(1, Math.floor(pageNumber))));

      const url = buildApiUrl(baseUrl, '/api/legibility');
      // Do NOT manually set Content-Type; fetch sets the multipart boundary.
      const data = await requestJson(
        url,
        { method: 'POST', body: formData },
        legibilityTimeoutMs
      );
      return validateLegibilityPayload(data);
    },

    async submitScan(params: SubmitScanParams): Promise<ScanReport> {
      if (useMock) {
        const template =
          mockReports.find((item) => item.doc_type === params.docType) ?? MOCK_SCAN_REPORTS[0];
        const report: ScanReport = {
          ...template,
          id: `scan-${params.docType}-${Date.now()}`,
          device_id: params.deviceId,
          business_profile: params.businessProfile,
          created_at: new Date().toISOString(),
          image_urls: params.files.map((f) => f.uri),
          title:
            params.docType === 'shop_lease'
              ? `Scanned Shop Lease (${params.files.length} ${params.files.length === 1 ? 'Page' : 'Pages'})`
              : `Scanned Supplier Quote (${params.files.length} ${params.files.length === 1 ? 'Page' : 'Pages'})`,
        };
        mockReports = [report, ...mockReports];
        return report;
      }

      ensureConfigured();

      const formData = new FormData();
      formData.append('device_id', params.deviceId);
      formData.append('doc_type', params.docType);
      formData.append('business_profile', params.businessProfile);
      formData.append('language', params.language);

      for (const file of params.files) {
        await appendUploadFile(formData, 'files[]', file, fetchImpl, platformOS);
      }

      const url = buildApiUrl(baseUrl, '/api/scan');
      // Do NOT manually set Content-Type; fetch sets the multipart boundary.
      const data = await requestJson(
        url,
        { method: 'POST', body: formData },
        scanTimeoutMs
      );
      const report = validateScanReportPayload(data);
      return normalizeReportMediaUrls(report, baseUrl);
    },

    async listScans(deviceId: string): Promise<ScanSummary[]> {
      if (useMock) {
        return mockReports.map(deriveScanSummary);
      }
      ensureConfigured();

      const url = buildApiUrl(baseUrl, '/api/scans', { device_id: deviceId });
      const data = await requestJson(url, { method: 'GET' }, listTimeoutMs);
      return validateScanSummariesPayload(data);
    },

    async getScanReport(scanId: string, deviceId: string): Promise<ScanReport> {
      if (useMock) {
        const found = mockReports.find((item) => item.id === scanId);
        if (!found) {
          throw new ApiError('HTTP_ERROR', 'Scan not found.', {
            status: 404,
            retryable: false,
          });
        }
        return found;
      }
      ensureConfigured();

      const encodedScanId = encodeURIComponent(scanId);
      const url = buildApiUrl(baseUrl, `/api/scans/${encodedScanId}`, {
        device_id: deviceId,
      });
      const data = await requestJson(url, { method: 'GET' }, reportTimeoutMs);
      const report = validateScanReportPayload(data);
      return normalizeReportMediaUrls(report, baseUrl);
    },
  };
}

export const EXPO_PUBLIC_API_URL = normalizeBaseUrl(process.env.EXPO_PUBLIC_API_URL);
export const EXPO_PUBLIC_USE_MOCK = parseUseMockEnv(process.env.EXPO_PUBLIC_USE_MOCK);

export const apiClient = createApiClient({
  baseUrl: EXPO_PUBLIC_API_URL,
  useMock: EXPO_PUBLIC_USE_MOCK,
});
