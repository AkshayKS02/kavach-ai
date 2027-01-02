import type {
  BusinessProfile,
  DocType,
  Language,
  LegibilityResponse,
  ScanReport,
  ScanSummary,
} from '../types/api';
import {
  MOCK_DEVICE_ID,
  MOCK_LEGIBILITY_CLEAR,
  MOCK_SCAN_REPORTS,
  deriveScanSummary,
} from './mockData';

export const DEFAULT_AUTH_TIMEOUT_MS = 15_000;
export const DEFAULT_LEGIBILITY_TIMEOUT_MS = 20_000;
export const DEFAULT_SCAN_TIMEOUT_MS = 90_000;
export const DEFAULT_LIST_TIMEOUT_MS = 15_000;
export const DEFAULT_REPORT_TIMEOUT_MS = 15_000;

export interface ApiDeviceCredentials {
  deviceId: string;
  deviceToken: string;
}

export interface ApiDeleteScanResponse {
  deleted: boolean;
  scanId: string;
  deletedBlobs: number;
}

export interface ApiDeleteDeviceResponse {
  status: 'revoked' | 'revoked_partial_cleanup';
  deviceRevoked: boolean;
  deletedScans: number;
  failedScans: number;
}

const SAFE_DEVICE_ID_RE = /^[A-Za-z0-9._-]+$/;
const SAFE_AUTH_TOKEN_RE = /^[A-Za-z0-9_-]{32,128}$/;

function isValidApiDeviceId(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const cleaned = value.trim();
  if (!cleaned || cleaned.length > 128) return false;
  if (cleaned === '.' || cleaned === '..' || cleaned.includes('..')) return false;
  return SAFE_DEVICE_ID_RE.test(cleaned);
}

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
  readonly cause?: unknown;

  constructor(
    code: ApiErrorCode,
    message: string,
    options?: { status?: number; retryable?: boolean; cause?: unknown }
  ) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = options?.status;
    this.retryable = options?.retryable ?? code !== 'CONFIG_ERROR';
    if (options && 'cause' in options) {
      this.cause = options.cause;
    }
  }
}

export interface UploadImageFile {
  uri: string;
  name: string;
  type: string;
}

export interface SubmitScanParams {
  files: UploadImageFile[];
  deviceId?: string;
  docType: DocType;
  businessProfile: BusinessProfile;
  language: Language;
  authToken?: string;
}

export interface ApiClientConfig {
  baseUrl?: string;
  useMock?: boolean;
  isDev?: boolean;
  authToken?: string | null;
  fetchImpl?: typeof fetch;
  platformOS?: string;
  authTimeoutMs?: number;
  legibilityTimeoutMs?: number;
  scanTimeoutMs?: number;
  listTimeoutMs?: number;
  reportTimeoutMs?: number;
}

export interface ValidateBaseUrlResult {
  ok: boolean;
  baseUrl: string;
  reason?: string;
}

const PLACEHOLDER_HOST_PATTERNS = [
  /\.invalid$/i,
  /\.example$/i,
  /(?:^|\.)example\.(?:com|org|net)$/i,
  /replace[-_]?with/i,
  /your[-_]?service/i,
  /your[-_]?backend/i,
  /placeholder/i,
];

export function validateApiBaseUrl(
  raw: string | null | undefined,
  options?: { isDev?: boolean }
): ValidateBaseUrlResult {
  const cleaned = normalizeBaseUrl(raw);
  if (!cleaned) {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL is not configured. Set EXPO_PUBLIC_API_URL or enable EXPO_PUBLIC_USE_MOCK=true.',
    };
  }
  if (/[<>]/.test(cleaned)) {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL is still set to a placeholder value. Configure a real HTTPS backend URL before running this build.',
    };
  }
  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL is invalid. Configure a valid HTTPS backend URL.',
    };
  }
  if (parsed.protocol !== 'https:' && parsed.protocol !== 'http:') {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL must use HTTPS (or HTTP in local development).',
    };
  }
  if (parsed.username || parsed.password) {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL must not embed credentials.',
    };
  }
  if (/[?#]/.test(cleaned) || parsed.search || parsed.hash) {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL must not include query strings or fragments.',
    };
  }
  const hostname = parsed.hostname.toLowerCase();
  if (!hostname || PLACEHOLDER_HOST_PATTERNS.some((rx) => rx.test(hostname))) {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Backend URL is still set to a placeholder value. Configure a real HTTPS backend URL before running this build.',
    };
  }
  const isDev = options?.isDev ?? isDevRuntime();
  if (!isDev && parsed.protocol !== 'https:') {
    return {
      ok: false,
      baseUrl: '',
      reason: 'Release builds require an HTTPS backend URL. HTTP is allowed only in local development.',
    };
  }
  return { ok: true, baseUrl: cleaned };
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
 * Resolves relative backend media paths (e.g. `/api/media/...?exp=...&sig=...`)
 * against the configured API base URL without duplicating existing query params.
 * Absolute `https://` and `file://` URLs are returned unchanged.
 * Absolute `http://` media URLs are rejected (return null) in release builds.
 */
export function resolveMediaUrl(
  url: string | null | undefined,
  baseUrl: string,
  options?: { isDev?: boolean }
): string | null {
  if (!url) return null;
  const trimmed = url.trim();
  if (!trimmed) return null;
  if (/^(https:\/\/|file:\/\/)/i.test(trimmed)) {
    return trimmed;
  }
  if (/^http:\/\//i.test(trimmed)) {
    const isDev = options?.isDev ?? isDevRuntime();
    return isDev ? trimmed : null;
  }
  const cleanBase = normalizeBaseUrl(baseUrl);
  if (!cleanBase) return trimmed;
  if (trimmed.startsWith('/')) {
    return `${cleanBase}${trimmed}`;
  }
  return `${cleanBase}/${trimmed}`;
}

export function normalizeReportMediaUrls(
  report: ScanReport,
  baseUrl: string,
  options?: { isDev?: boolean }
): ScanReport {
  return {
    ...report,
    image_urls: report.image_urls
      .map((uri) => resolveMediaUrl(uri, baseUrl, options))
      .filter((uri): uri is string => uri !== null),
    audio_summary_url: resolveMediaUrl(report.audio_summary_url, baseUrl, options),
    findings: report.findings.map((finding) => ({
      ...finding,
      audio_url: resolveMediaUrl(finding.audio_url, baseUrl, options),
    })),
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function validateDeviceCredentialsPayload(data: unknown): ApiDeviceCredentials {
  if (
    !isRecord(data) ||
    !isValidApiDeviceId(data.device_id) ||
    typeof data.device_token !== 'string' ||
    !SAFE_AUTH_TOKEN_RE.test(data.device_token)
  ) {
    throw new ApiError('PARSE_ERROR', 'Unexpected device registration response from server.', {
      retryable: true,
    });
  }
  return {
    deviceId: data.device_id.trim(),
    deviceToken: data.device_token,
  };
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
    case 401:
      return 'Device authentication failed. Please retry connecting this device.';
    case 403:
      return 'Access denied for this device.';
    case 404:
      return 'Scan report not found for this device.';
    case 409:
      return 'Device credential conflict. Please retry.';
    case 413:
      return 'Uploaded image is too large. Please retake or pick a smaller photo.';
    case 502:
      return 'Document analysis service is temporarily unavailable.';
    case 503:
      return 'Kavach authentication service is temporarily unavailable.';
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

function isDevRuntime(): boolean {
  const g = globalThis as { __DEV__?: boolean };
  return Boolean(g.__DEV__);
}

function safeLogPath(url: string): string {
  try {
    const parsed = new URL(url);
    return parsed.pathname;
  } catch {
    const qIdx = url.indexOf('?');
    return qIdx >= 0 ? url.slice(0, qIdx) : url;
  }
}

function isFormDataSerializationError(error: unknown): boolean {
  if (!(error instanceof Error)) return false;
  const msg = error.message || '';
  return (
    msg.includes('Unsupported FormData') ||
    msg.includes('FormDataPart') ||
    (error.name === 'TypeError' && msg.toLowerCase().includes('formdata'))
  );
}

interface ExpoFormDataBytePart {
  name: string;
  type: string;
  bytes: () => Promise<Uint8Array>;
}

function isLocalFileUri(uri: string): boolean {
  return /^(file|content):\/\//i.test(uri);
}

function readUriBytesWithXhr(uri: string): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('GET', uri, true);
    xhr.responseType = 'arraybuffer';
    xhr.onload = () => {
      // React Native Android XHR returns status 0 or 200 for local file:// and content:// URIs.
      if (
        (xhr.status === 0 || (xhr.status >= 200 && xhr.status < 300)) &&
        xhr.response instanceof ArrayBuffer
      ) {
        resolve(new Uint8Array(xhr.response));
        return;
      }
      reject(new Error(`XHR failed to read local URI (status ${xhr.status})`));
    };
    xhr.onerror = () => reject(new Error('XHR error reading local URI'));
    xhr.ontimeout = () => reject(new Error('XHR timeout reading local URI'));
    xhr.send();
  });
}

async function readUploadBytes(
  file: UploadImageFile,
  fetchImpl: typeof fetch
): Promise<Uint8Array> {
  if (!file.uri || typeof file.uri !== 'string' || !file.uri.trim()) {
    throw new ApiError('PARSE_ERROR', 'Selected image file URI is missing.', {
      retryable: false,
    });
  }

  let fetchError: unknown = null;
  let fetchStatus: number | undefined;
  let bytes: Uint8Array | null = null;

  // Expo Go on Android stores scoped cache under paths containing literal `%40` / `%2F`.
  // `Uri.fromFile()` double-encodes `%` to `%25`, and Expo SDK 58's
  // `OkHttpFileUrlInterceptor` passes `url.path` straight to `java.io.File()` without
  // URL-decoding, returning 404. Try the single-decoded URI if the raw URI returns 404.
  const candidateUris: string[] = [file.uri];
  if (isLocalFileUri(file.uri) && file.uri.includes('%')) {
    try {
      const decoded = decodeURIComponent(file.uri);
      if (decoded !== file.uri) {
        candidateUris.push(decoded);
      }
    } catch {
      // Ignore malformed percent-escape sequences.
    }
  }

  for (const candidateUri of candidateUris) {
    try {
      const fileRes = await fetchImpl(candidateUri);
      if (fileRes.ok) {
        const buffer = await fileRes.arrayBuffer();
        bytes = new Uint8Array(buffer);
        break;
      }
      fetchStatus = fileRes.status;
      fetchError = new Error(`Failed to read local URI via fetch (status ${fileRes.status})`);
    } catch (error) {
      fetchError = error;
    }
  }

  // On Expo Go Android, expo/fetch's OkHttpFileUrlInterceptor does not URL-decode
  // percent-encoded file:// cache paths (e.g. %2540anonymous...) and does not handle
  // content:// URIs. Fall back to React Native's XMLHttpRequest (ContentResolver).
  if (bytes === null && isLocalFileUri(file.uri) && typeof XMLHttpRequest === 'function') {
    try {
      bytes = await readUriBytesWithXhr(file.uri);
    } catch (xhrError) {
      if (isDevRuntime()) {
        console.warn('[Kavach API] Failed to read upload file URI:', {
          name: file.name,
          fetchStatus,
          fetchError: fetchError instanceof Error ? fetchError.message : String(fetchError),
          xhrError: xhrError instanceof Error ? xhrError.message : String(xhrError),
        });
      }
      throw new ApiError('PARSE_ERROR', 'Could not read the selected image file before upload.', {
        retryable: true,
        status: fetchStatus,
        cause: xhrError,
      });
    }
  }

  if (bytes === null) {
    if (isDevRuntime()) {
      console.warn('[Kavach API] Failed to read upload file URI:', {
        name: file.name,
        fetchStatus,
        errorMessage: fetchError instanceof Error ? fetchError.message : String(fetchError),
      });
    }
    throw new ApiError('PARSE_ERROR', 'Could not read the selected image file before upload.', {
      retryable: true,
      status: fetchStatus,
      cause: fetchError,
    });
  }

  if (bytes.byteLength === 0) {
    throw new ApiError('PARSE_ERROR', 'Selected image file is empty. Please retake or pick another photo.', {
      retryable: false,
    });
  }
  return bytes;
}

async function appendUploadFile(
  formData: FormData,
  fieldName: string,
  file: UploadImageFile,
  fetchImpl: typeof fetch,
  platformOS: string
): Promise<void> {
  const safeName = file.name && file.name.trim() ? file.name.trim() : 'upload.jpg';
  const safeType = file.type && file.type.trim() ? file.type.trim() : 'image/jpeg';

  if (platformOS === 'web') {
    const fileRes = await fetchImpl(file.uri);
    if (!fileRes.ok) {
      throw new ApiError('PARSE_ERROR', 'Could not read the selected image file before upload.', {
        retryable: true,
        status: fileRes.status,
      });
    }
    const blob = await fileRes.blob();
    if (!blob || blob.size === 0) {
      throw new ApiError('PARSE_ERROR', 'Selected image file is empty. Please retake or pick another photo.', {
        retryable: false,
      });
    }
    formData.append(fieldName, blob, safeName);
    return;
  }

  const bytes = await readUploadBytes({ ...file, name: safeName, type: safeType }, fetchImpl);
  const isReactNativeFormData = Array.isArray((formData as unknown as { _parts?: unknown })._parts);

  if (isReactNativeFormData) {
    // Expo SDK 58 replaces global fetch with expo/fetch, whose convertFormDataAsync()
    // does NOT support React Native's legacy { uri, name, type } object, and RN's Blob
    // cannot be constructed directly from ArrayBuffer/Uint8Array in JS.
    // Passing { name, type, bytes() } matches Expo's FormData part contract directly
    // while preserving filename, MIME type, and validated non-empty bytes.
    const bytePart: ExpoFormDataBytePart = {
      name: safeName,
      type: safeType,
      bytes: async () => bytes,
    };
    formData.append(fieldName, bytePart as unknown as Blob);
    return;
  }

  // Standard Web / Node FormData supports Blob with explicit filename and MIME type.
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  const blob = new Blob([copy], { type: safeType });
  formData.append(fieldName, blob, safeName);
}

export function createApiClient(config: ApiClientConfig = {}) {
  const baseUrl = normalizeBaseUrl(config.baseUrl);
  const useMock = Boolean(config.useMock);
  const fetchImpl = config.fetchImpl ?? globalThis.fetch;
  const platformOS = config.platformOS ?? detectPlatformOS();
  const authTimeoutMs = config.authTimeoutMs ?? DEFAULT_AUTH_TIMEOUT_MS;
  const legibilityTimeoutMs = config.legibilityTimeoutMs ?? DEFAULT_LEGIBILITY_TIMEOUT_MS;
  const scanTimeoutMs = config.scanTimeoutMs ?? DEFAULT_SCAN_TIMEOUT_MS;
  const listTimeoutMs = config.listTimeoutMs ?? DEFAULT_LIST_TIMEOUT_MS;
  const reportTimeoutMs = config.reportTimeoutMs ?? DEFAULT_REPORT_TIMEOUT_MS;

  let currentAuthToken: string | null = config.authToken ?? null;

  // In-memory store for offline mock submissions.
  let mockReports: ScanReport[] = [...MOCK_SCAN_REPORTS];

  const resolveAuthHeader = (tokenOverride?: string | null): Record<string, string> => {
    const token = tokenOverride !== undefined ? tokenOverride : currentAuthToken;
    if (!token || !SAFE_AUTH_TOKEN_RE.test(token)) {
      throw new ApiError(
        'CONFIG_ERROR',
        'Device session is not initialized. Please retry connecting this device.',
        { retryable: true }
      );
    }
    return { Authorization: `Bearer ${token}` };
  };

  const ensureConfigured = () => {
    const validation = validateApiBaseUrl(baseUrl, { isDev: config.isDev });
    if (!validation.ok) {
      throw new ApiError(
        'CONFIG_ERROR',
        validation.reason ?? 'Backend URL is not configured.',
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
      const errName = error instanceof Error ? error.name : typeof error;
      const errMsg = error instanceof Error ? error.message : String(error);
      if (errName === 'AbortError') {
        throw new ApiError(
          'TIMEOUT',
          'Request timed out. Check your connection and try again.',
          { retryable: true, cause: error }
        );
      }
      if (isDevRuntime()) {
        console.warn('[Kavach API] Request failed:', {
          method: init.method ?? 'GET',
          path: safeLogPath(url),
          errorName: errName,
          errorMessage: errMsg,
        });
      }
      if (isFormDataSerializationError(error)) {
        throw new ApiError(
          'PARSE_ERROR',
          'Could not prepare the image upload. Please retake or pick the photo again.',
          { retryable: true, cause: error }
        );
      }
      throw new ApiError(
        'NETWORK_ERROR',
        'Could not reach the Kavach server. Check your internet connection and API URL.',
        { retryable: true, cause: error }
      );
    } finally {
      clearTimeout(timer);
    }
  };

  return {
    baseUrl,
    isMockMode: useMock,
    isConfigured: useMock || baseUrl.length > 0,

    setAuthToken(token: string | null): void {
      currentAuthToken = token && SAFE_AUTH_TOKEN_RE.test(token) ? token : null;
    },

    async registerDevice(): Promise<ApiDeviceCredentials> {
      if (useMock) {
        return {
          deviceId: MOCK_DEVICE_ID,
          deviceToken: 'mock_offline_token_00000000000000000000000',
        };
      }
      ensureConfigured();
      const url = buildApiUrl(baseUrl, '/api/devices/register');
      const data = await requestJson(url, { method: 'POST' }, authTimeoutMs);
      return validateDeviceCredentialsPayload(data);
    },

    async rotateDeviceToken(currentToken?: string): Promise<ApiDeviceCredentials> {
      if (useMock) {
        throw new ApiError('CONFIG_ERROR', 'Token rotation is unavailable in offline demo mode.', {
          retryable: false,
        });
      }
      ensureConfigured();
      const headers = resolveAuthHeader(currentToken);
      const url = buildApiUrl(baseUrl, '/api/devices/rotate');
      const data = await requestJson(url, { method: 'POST', headers }, authTimeoutMs);
      return validateDeviceCredentialsPayload(data);
    },

    async checkLegibility(
      file: UploadImageFile,
      pageNumber: number,
      options?: { authToken?: string }
    ): Promise<LegibilityResponse> {
      if (useMock) {
        return MOCK_LEGIBILITY_CLEAR;
      }
      ensureConfigured();
      const headers = resolveAuthHeader(options?.authToken);

      const formData = new FormData();
      await appendUploadFile(formData, 'file', file, fetchImpl, platformOS);
      formData.append('page_number', String(Math.max(1, Math.floor(pageNumber))));

      const url = buildApiUrl(baseUrl, '/api/legibility');
      // Do NOT manually set Content-Type; fetch sets the multipart boundary.
      const data = await requestJson(
        url,
        { method: 'POST', headers, body: formData },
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
          device_id: params.deviceId ?? MOCK_DEVICE_ID,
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
      const headers = resolveAuthHeader(params.authToken);

      const formData = new FormData();
      if (params.deviceId) {
        formData.append('device_id', params.deviceId);
      }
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
        { method: 'POST', headers, body: formData },
        scanTimeoutMs
      );
      const report = validateScanReportPayload(data);
      return normalizeReportMediaUrls(report, baseUrl, { isDev: config.isDev });
    },

    async listScans(authToken?: string): Promise<ScanSummary[]> {
      if (useMock) {
        return mockReports.map(deriveScanSummary);
      }
      ensureConfigured();
      const headers = resolveAuthHeader(authToken);

      const url = buildApiUrl(baseUrl, '/api/scans');
      const data = await requestJson(url, { method: 'GET', headers }, listTimeoutMs);
      return validateScanSummariesPayload(data);
    },

    async getScanReport(scanId: string, authToken?: string): Promise<ScanReport> {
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
      const headers = resolveAuthHeader(authToken);

      const encodedScanId = encodeURIComponent(scanId);
      const url = buildApiUrl(baseUrl, `/api/scans/${encodedScanId}`);
      const data = await requestJson(url, { method: 'GET', headers }, reportTimeoutMs);
      const report = validateScanReportPayload(data);
      return normalizeReportMediaUrls(report, baseUrl, { isDev: config.isDev });
    },

    async deleteScan(scanId: string, authToken?: string): Promise<ApiDeleteScanResponse> {
      if (useMock) {
        const before = mockReports.length;
        mockReports = mockReports.filter((item) => item.id !== scanId);
        if (mockReports.length === before) {
          throw new ApiError('HTTP_ERROR', 'Scan not found.', {
            status: 404,
            retryable: false,
          });
        }
        return { deleted: true, scanId, deletedBlobs: 0 };
      }
      ensureConfigured();
      const headers = resolveAuthHeader(authToken);
      const encodedScanId = encodeURIComponent(scanId);
      const url = buildApiUrl(baseUrl, `/api/scans/${encodedScanId}`);
      const data = await requestJson(url, { method: 'DELETE', headers }, reportTimeoutMs);
      if (
        !isRecord(data) ||
        data.deleted !== true ||
        typeof data.scan_id !== 'string' ||
        typeof data.deleted_blobs !== 'number'
      ) {
        throw new ApiError('PARSE_ERROR', 'Unexpected scan delete response from server.', {
          retryable: true,
        });
      }
      return {
        deleted: true,
        scanId: data.scan_id,
        deletedBlobs: data.deleted_blobs,
      };
    },

    async deleteDevice(options?: {
      purgeData?: boolean;
      authToken?: string;
    }): Promise<ApiDeleteDeviceResponse> {
      const purgeData = options?.purgeData ?? true;
      if (useMock) {
        if (purgeData) {
          const count = mockReports.length;
          mockReports = [];
          return {
            status: 'revoked',
            deviceRevoked: true,
            deletedScans: count,
            failedScans: 0,
          };
        }
        return {
          status: 'revoked',
          deviceRevoked: true,
          deletedScans: 0,
          failedScans: 0,
        };
      }
      ensureConfigured();
      const headers = resolveAuthHeader(options?.authToken);
      const url = buildApiUrl(baseUrl, '/api/devices/me', {
        purge_data: purgeData ? 'true' : 'false',
      });
      const data = await requestJson(url, { method: 'DELETE', headers }, listTimeoutMs);
      if (
        !isRecord(data) ||
        (data.status !== 'revoked' && data.status !== 'revoked_partial_cleanup') ||
        typeof data.device_revoked !== 'boolean' ||
        typeof data.deleted_scans !== 'number' ||
        typeof data.failed_scans !== 'number'
      ) {
        throw new ApiError('PARSE_ERROR', 'Unexpected device deletion response from server.', {
          retryable: false,
        });
      }
      return {
        status: data.status,
        deviceRevoked: data.device_revoked,
        deletedScans: data.deleted_scans,
        failedScans: data.failed_scans,
      };
    },
  };
}

export const EXPO_PUBLIC_API_URL = normalizeBaseUrl(process.env.EXPO_PUBLIC_API_URL);
export const EXPO_PUBLIC_USE_MOCK = parseUseMockEnv(process.env.EXPO_PUBLIC_USE_MOCK);

export const apiClient = createApiClient({
  baseUrl: EXPO_PUBLIC_API_URL,
  useMock: EXPO_PUBLIC_USE_MOCK,
});
