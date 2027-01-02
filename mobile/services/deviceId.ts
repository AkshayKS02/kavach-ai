import * as SecureStore from 'expo-secure-store';

export const DEVICE_CREDENTIALS_STORAGE_KEY = 'kavach_device_credentials_v2';

const SAFE_DEVICE_ID_RE = /^[A-Za-z0-9._-]+$/;
const SAFE_DEVICE_TOKEN_RE = /^[A-Za-z0-9_-]{32,128}$/;

export const SECURE_STORE_OPTIONS: SecureStore.SecureStoreOptions = {
  keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY,
};

export interface DeviceCredentials {
  deviceId: string;
  deviceToken: string;
}

let cachedCredentials: DeviceCredentials | null = null;
let sessionGeneration = 0;
let inFlightInitPromise: Promise<DeviceCredentials> | null = null;
let inFlightRotatePromise: Promise<DeviceCredentials> | null = null;
let inFlightReconnectPromise: Promise<DeviceCredentials> | null = null;

/**
 * Matches backend/app/db.py:validate_device_id constraints:
 * non-empty, <= 128 chars, no path traversal, only [A-Za-z0-9._-].
 */
export function isValidDeviceId(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const cleaned = value.trim();
  if (!cleaned || cleaned.length > 128) return false;
  if (cleaned === '.' || cleaned === '..' || cleaned.includes('..')) return false;
  return SAFE_DEVICE_ID_RE.test(cleaned);
}

/**
 * Matches backend/app/auth.py:is_well_formed_device_token constraints:
 * 32..128 URL-safe base64 characters.
 */
export function isValidDeviceToken(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  return SAFE_DEVICE_TOKEN_RE.test(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/**
 * Strictly parses a stored credential JSON blob.
 * Returns null if missing, malformed JSON, incomplete, or fails validation.
 */
export function parseStoredCredentials(raw: string | null | undefined): DeviceCredentials | null {
  if (typeof raw !== 'string' || !raw.trim()) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!isRecord(parsed)) return null;
    const deviceId = parsed.device_id;
    const deviceToken = parsed.device_token;
    if (!isValidDeviceId(deviceId) || !isValidDeviceToken(deviceToken)) {
      return null;
    }
    return {
      deviceId: deviceId.trim(),
      deviceToken,
    };
  } catch {
    return null;
  }
}

async function ensureSecureStoreAvailable(): Promise<void> {
  let available = false;
  try {
    available = await SecureStore.isAvailableAsync();
  } catch {
    available = false;
  }
  if (!available) {
    throw new Error('Secure credential storage is unavailable on this device.');
  }
}

async function loadDeviceCredentialsForGeneration(
  expectedGeneration: number
): Promise<DeviceCredentials | null> {
  if (cachedCredentials && expectedGeneration === sessionGeneration) {
    return cachedCredentials;
  }
  await ensureSecureStoreAvailable();
  if (expectedGeneration !== sessionGeneration) {
    return null;
  }
  const raw = await SecureStore.getItemAsync(DEVICE_CREDENTIALS_STORAGE_KEY, SECURE_STORE_OPTIONS);
  if (expectedGeneration !== sessionGeneration) {
    return null;
  }
  if (raw === null) {
    return null;
  }
  const parsed = parseStoredCredentials(raw);
  if (!parsed) {
    if (expectedGeneration !== sessionGeneration) {
      return null;
    }
    try {
      await SecureStore.deleteItemAsync(DEVICE_CREDENTIALS_STORAGE_KEY, SECURE_STORE_OPTIONS);
    } catch {
      // Ignore cleanup errors on corrupted entries.
    }
    return null;
  }
  if (expectedGeneration !== sessionGeneration) {
    return null;
  }
  cachedCredentials = parsed;
  return parsed;
}

/**
 * Loads validated credentials from memory or expo-secure-store.
 * Clears corrupted/incomplete entries so a clean registration can occur.
 * Never falls back to AsyncStorage and never logs credentials.
 */
export async function loadDeviceCredentials(): Promise<DeviceCredentials | null> {
  return loadDeviceCredentialsForGeneration(sessionGeneration);
}

async function persistDeviceCredentialsForGeneration(
  creds: DeviceCredentials,
  expectedGeneration: number
): Promise<void> {
  if (!isValidDeviceId(creds.deviceId) || !isValidDeviceToken(creds.deviceToken)) {
    throw new Error('Invalid device credentials received from server.');
  }
  await ensureSecureStoreAvailable();
  if (expectedGeneration !== sessionGeneration) {
    throw new Error('Device session was cleared while updating credentials.');
  }
  const cleanId = creds.deviceId.trim();
  const payload = JSON.stringify({
    device_id: cleanId,
    device_token: creds.deviceToken,
  });
  await SecureStore.setItemAsync(DEVICE_CREDENTIALS_STORAGE_KEY, payload, SECURE_STORE_OPTIONS);
  if (expectedGeneration !== sessionGeneration) {
    try {
      await SecureStore.deleteItemAsync(DEVICE_CREDENTIALS_STORAGE_KEY, SECURE_STORE_OPTIONS);
    } catch {
      // Ignore best-effort cleanup after concurrent session clear.
    }
    throw new Error('Device session was cleared while updating credentials.');
  }
  cachedCredentials = {
    deviceId: cleanId,
    deviceToken: creds.deviceToken,
  };
}

/**
 * Atomically persists validated { device_id, device_token } inside expo-secure-store.
 * Never writes bearer tokens to AsyncStorage.
 */
export async function persistDeviceCredentials(creds: DeviceCredentials): Promise<void> {
  await persistDeviceCredentialsForGeneration(creds, sessionGeneration);
}

/**
 * Clears cached and SecureStore-persisted device credentials and invalidates any
 * in-flight initialization or rotation so stale results cannot repopulate state.
 *
 * Note on strict mode: native SecureStore does not provide cross-call ACID
 * transactions. We check availability before mutating in-memory state; if the
 * OS delete call itself throws afterward, in-memory state stays cleared
 * (fail-closed) so a rejected token cannot be silently reused.
 */
export async function clearDeviceCredentials(options?: { strict?: boolean }): Promise<void> {
  if (options?.strict) {
    await ensureSecureStoreAvailable();
    sessionGeneration += 1;
    cachedCredentials = null;
    inFlightInitPromise = null;
    inFlightRotatePromise = null;
    await SecureStore.deleteItemAsync(DEVICE_CREDENTIALS_STORAGE_KEY, SECURE_STORE_OPTIONS);
    return;
  }

  sessionGeneration += 1;
  cachedCredentials = null;
  inFlightInitPromise = null;
  inFlightRotatePromise = null;

  try {
    await SecureStore.deleteItemAsync(DEVICE_CREDENTIALS_STORAGE_KEY, SECURE_STORE_OPTIONS);
  } catch {
    // Ignore delete failure when already absent or unavailable.
  }
}

/**
 * Initializes the anonymous device session once on startup:
 * 1) Joins an in-flight reconnect if one is active (prevents duplicate registration).
 * 2) Reuses in-memory credentials if present.
 * 3) Reuses valid SecureStore credentials if present (no unnecessary register call).
 * 4) Registers once via POST /api/devices/register and persists to SecureStore.
 * Deduplicates concurrent startup callers and throws on failure (never silent unauth).
 */
export async function initializeDeviceSession(
  registerFn: () => Promise<DeviceCredentials>
): Promise<DeviceCredentials> {
  if (inFlightReconnectPromise) {
    return inFlightReconnectPromise;
  }
  if (cachedCredentials) {
    return cachedCredentials;
  }
  if (inFlightInitPromise) {
    return inFlightInitPromise;
  }

  const expectedGeneration = sessionGeneration;
  const promise = (async () => {
    const existing = await loadDeviceCredentialsForGeneration(expectedGeneration);
    if (expectedGeneration !== sessionGeneration) {
      throw new Error('Device session was cleared during initialization.');
    }
    if (existing) {
      return existing;
    }

    const registered = await registerFn();
    if (expectedGeneration !== sessionGeneration) {
      throw new Error('Device session was cleared during initialization.');
    }
    await persistDeviceCredentialsForGeneration(registered, expectedGeneration);
    return cachedCredentials!;
  })();

  inFlightInitPromise = promise;
  try {
    return await promise;
  } finally {
    if (inFlightInitPromise === promise) {
      inFlightInitPromise = null;
    }
  }
}

/**
 * Performs an explicit, single-flight bearer-token rotation via POST /api/devices/rotate.
 * Never retries automatically, rejects while reconnect is active, and leaves existing
 * stored credentials untouched on failure so the only valid token is never discarded.
 */
export async function rotateDeviceSession(
  rotateFn: (currentToken: string) => Promise<DeviceCredentials>
): Promise<DeviceCredentials> {
  if (inFlightReconnectPromise) {
    throw new Error('Device reconnect is already in progress.');
  }
  if (inFlightRotatePromise) {
    return inFlightRotatePromise;
  }

  const expectedGeneration = sessionGeneration;
  const promise = (async () => {
    const current = await loadDeviceCredentialsForGeneration(expectedGeneration);
    if (expectedGeneration !== sessionGeneration) {
      throw new Error('Device session was cleared during rotation.');
    }
    if (!current) {
      throw new Error('No registered device credentials available to rotate.');
    }

    const next = await rotateFn(current.deviceToken);
    if (expectedGeneration !== sessionGeneration) {
      throw new Error('Device session was cleared during rotation.');
    }
    if (!isValidDeviceId(next.deviceId) || !isValidDeviceToken(next.deviceToken)) {
      throw new Error('Invalid rotated device credentials received from server.');
    }
    if (next.deviceId.trim() !== current.deviceId) {
      throw new Error('Rotated credentials did not match the current device ID.');
    }
    await persistDeviceCredentialsForGeneration(next, expectedGeneration);
    return cachedCredentials!;
  })();

  inFlightRotatePromise = promise;
  try {
    return await promise;
  } finally {
    if (inFlightRotatePromise === promise) {
      inFlightRotatePromise = null;
    }
  }
}

/**
 * Explicit user-confirmed recovery flow after an unrecoverable 401/auth failure.
 * Strictly clears old local credentials first, runs single-flight registration for a
 * brand-new anonymous identity, and never caches credentials on any failure.
 */
export async function reconnectDeviceSession(
  registerFn: () => Promise<DeviceCredentials>,
  hooks?: { onCredentialsCleared?: () => void }
): Promise<DeviceCredentials> {
  if (inFlightReconnectPromise) {
    return inFlightReconnectPromise;
  }

  const promise = (async () => {
    await clearDeviceCredentials({ strict: true });
    const expectedGeneration = sessionGeneration;
    hooks?.onCredentialsCleared?.();

    const registered = await registerFn();
    if (expectedGeneration !== sessionGeneration) {
      throw new Error('Device session was cleared during reconnect.');
    }
    await persistDeviceCredentialsForGeneration(registered, expectedGeneration);
    return cachedCredentials!;
  })();

  inFlightReconnectPromise = promise;
  try {
    return await promise;
  } finally {
    if (inFlightReconnectPromise === promise) {
      inFlightReconnectPromise = null;
    }
  }
}

export async function clearRevokedDeviceSession(): Promise<void> {
  if (inFlightReconnectPromise) {
    throw new Error('Cannot clear revoked session while reconnect is in progress.');
  }
  await clearDeviceCredentials({ strict: false });
}

export function getCachedDeviceCredentials(): DeviceCredentials | null {
  return cachedCredentials;
}

export function resetDeviceIdCacheForTests(): void {
  sessionGeneration = 0;
  cachedCredentials = null;
  inFlightInitPromise = null;
  inFlightRotatePromise = null;
  inFlightReconnectPromise = null;
}
