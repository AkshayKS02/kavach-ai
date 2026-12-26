import type { Finding, StatusBadge } from '../types/api';

/**
 * Canonical status_badge derivation matching backend/app/schemas.py:ScanSummary.from_report:
 * - Any walk-away trap -> 'critical'
 * - Else any missing clause or negotiate finding -> 'warning'
 * - Else -> 'safe'
 */
export function computeStatusBadge(findings: Pick<Finding, 'category'>[]): StatusBadge {
  const hasWalkAway = findings.some((f) => f.category === 'walk_away_trap');
  if (hasWalkAway) {
    return 'critical';
  }
  const hasWarningLevel = findings.some(
    (f) => f.category === 'missing_clause' || f.category === 'negotiate'
  );
  if (hasWarningLevel) {
    return 'warning';
  }
  return 'safe';
}

export function mapStatusBadgeToVariant(
  badge: StatusBadge
): 'error' | 'warning' | 'safe' {
  switch (badge) {
    case 'critical':
      return 'error';
    case 'warning':
      return 'warning';
    case 'safe':
    default:
      return 'safe';
  }
}
