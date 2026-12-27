import AsyncStorage from '@react-native-async-storage/async-storage';
import * as Crypto from 'expo-crypto';

export const DEVICE_ID_STORAGE_KEY = 'kavach_device_id_v1';

const SAFE_DEVICE_ID_RE = /^[A-Za-z0-9._-]+$/;

let cachedDeviceId: string | null = null;
let inFlightPromise: Promise<string> | null = null;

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

function generateUuid(): string {
  if (typeof Crypto.randomUUID === 'function') {
    return Crypto.randomUUID();
  }
  const bytes = Crypto.getRandomBytes(16);
  // RFC 4122 version 4 UUID bits
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/**
 * Returns a persisted anonymous device UUID (no login/OAuth).
 * Deduplicates concurrent startup callers and falls back to an in-memory UUID
 * if AsyncStorage is unavailable.
 */
export async function getOrCreateDeviceId(): Promise<string> {
  if (cachedDeviceId && isValidDeviceId(cachedDeviceId)) {
    return cachedDeviceId;
  }
  if (inFlightPromise) {
    return inFlightPromise;
  }

  inFlightPromise = (async () => {
    try {
      const existing = await AsyncStorage.getItem(DEVICE_ID_STORAGE_KEY);
      if (isValidDeviceId(existing)) {
        cachedDeviceId = existing.trim();
        return cachedDeviceId;
      }
    } catch {
      // Storage unavailable; generate a session-scoped UUID below.
    }

    const generated = generateUuid();
    cachedDeviceId = generated;

    try {
      await AsyncStorage.setItem(DEVICE_ID_STORAGE_KEY, generated);
    } catch {
      // Keep generated UUID in memory for this session.
    }

    return generated;
  })();

  try {
    return await inFlightPromise;
  } finally {
    inFlightPromise = null;
  }
}

export function resetDeviceIdCacheForTests(): void {
  cachedDeviceId = null;
  inFlightPromise = null;
}
