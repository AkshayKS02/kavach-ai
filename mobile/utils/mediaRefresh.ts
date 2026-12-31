/**
 * Pure decision helpers for automatic signed media URL refresh (M-2).
 * Kept free of React Native imports so Node verification scripts can test every
 * retry, deduplication, auth-expiry, and audio-resume edge case directly.
 */

export interface MediaRefreshDecisionInput {
  url: string | null | undefined;
  /** Distinct remote URLs that have already triggered a refresh attempt. */
  attemptedUrls: ReadonlySet<string>;
  /** Number of refreshes already performed for this media slot (e.g., page 1 or summary audio). */
  slotRefreshCount: number;
  maxRefreshesPerSlot?: number;
  isMockMode: boolean;
  authExpired: boolean;
  inFlight: boolean;
}

export function isRefreshableRemoteUrl(url: string | null | undefined): url is string {
  if (!url) return false;
  return /^https?:\/\/.+/i.test(url.trim());
}

/**
 * Allows at most `maxRefreshesPerSlot` (default: 1) authenticated report refreshes
 * per media slot and never retries the exact same failed URL or runs when auth is expired.
 */
export function shouldAttemptMediaRefresh(input: MediaRefreshDecisionInput): boolean {
  const maxRefreshes = input.maxRefreshesPerSlot ?? 1;
  if (input.isMockMode || input.authExpired || input.inFlight) {
    return false;
  }
  if (!isRefreshableRemoteUrl(input.url)) {
    return false;
  }
  const normalized = input.url.trim();
  if (input.slotRefreshCount >= maxRefreshes) {
    return false;
  }
  if (input.attemptedUrls.has(normalized)) {
    return false;
  }
  return true;
}

/**
 * Computes a safe seek position when resuming audio after a signed URL refresh.
 */
export function resolveAudioResumePosition(
  savedPositionSeconds: number,
  durationSeconds: number
): number {
  if (!Number.isFinite(savedPositionSeconds) || savedPositionSeconds <= 0.5) {
    return 0;
  }
  if (!Number.isFinite(durationSeconds) || durationSeconds <= 0) {
    return savedPositionSeconds;
  }
  return Math.max(0, Math.min(savedPositionSeconds, Math.max(0, durationSeconds - 0.5)));
}

/**
 * Lightweight guard preventing infinite refresh loops across image/audio slots.
 */
export function createMediaRefreshGuard(maxRefreshesPerSlot = 1) {
  const attemptedUrls = new Set<string>();
  const slotCounts = new Map<string, number>();

  return {
    canRefresh(
      slotKey: string,
      url: string | null | undefined,
      state: { isMockMode: boolean; authExpired: boolean; inFlight: boolean }
    ): boolean {
      return shouldAttemptMediaRefresh({
        url,
        attemptedUrls,
        slotRefreshCount: slotCounts.get(slotKey) ?? 0,
        maxRefreshesPerSlot,
        isMockMode: state.isMockMode,
        authExpired: state.authExpired,
        inFlight: state.inFlight,
      });
    },
    markAttempt(slotKey: string, url: string): void {
      attemptedUrls.add(url.trim());
      slotCounts.set(slotKey, (slotCounts.get(slotKey) ?? 0) + 1);
    },
    reset(): void {
      attemptedUrls.clear();
      slotCounts.clear();
    },
    hasExhaustedSlot(slotKey: string): boolean {
      return (slotCounts.get(slotKey) ?? 0) >= maxRefreshesPerSlot;
    },
  };
}
