import type { TextStyle } from 'react-native';

/**
 * Canonical Kavach design tokens derived from design/DESIGN.md.
 * Flat light-mode paper aesthetic: zero gradients, zero blur, zero border-l-4 stripes,
 * zero heavy drop shadows. Only the Camera viewfinder uses dark charcoal (#1A1C1E).
 */
export const colors = {
  // Brand & Trust Anchor
  primary: '#1E3A5F',
  onPrimary: '#FFFFFF',
  primaryContainer: '#EBF1FF',
  onPrimaryContainer: '#001C3B',

  // Secondary / Safe / WhatsApp CTA
  secondary: '#15803D',
  onSecondary: '#FFFFFF',
  secondaryContainer: '#DCFCE7',
  onSecondaryContainer: '#005323',

  // Surfaces & Ink Neutrals
  surface: '#FAF9F6',
  onSurface: '#1A1C1E',
  surfaceContainer: '#FFFFFF',
  onSurfaceContainer: '#1A1C1E',
  surfaceContainerLow: '#F1F0F4',
  onSurfaceVariant: '#46474A',
  outline: '#77777A',
  outlineVariant: '#E5E7EB',

  // Semantic Risk States
  error: '#C62828',
  onError: '#FFFFFF',
  errorContainer: '#FEE2E2',
  onErrorContainer: '#93000E',
  warning: '#B45309',
  onWarning: '#FFFFFF',
  warningContainer: '#FEF3C7',
  onWarningContainer: '#763300',
  safe: '#15803D',
  onSafe: '#FFFFFF',
  safeContainer: '#DCFCE7',
  onSafeContainer: '#005323',

  // Translucent overlay tints matching design/DESIGN.md (40% container opacity)
  errorOverlayFill: 'rgba(254, 226, 226, 0.4)',
  warningOverlayFill: 'rgba(254, 243, 199, 0.4)',
  safeOverlayFill: 'rgba(220, 252, 231, 0.4)',
  waveformInactive: 'rgba(255, 255, 255, 0.4)',
  modalScrim: 'rgba(26, 28, 30, 0.5)',
} as const;

export const spacing = {
  gutterXs: 4,
  gutterSm: 8,
  gutterMd: 12,
  gutterLg: 16,
  gutterXl: 20,
  section: 24,
  pageMargin: 16,
} as const;

export const radii = {
  sm: 4,
  default: 8,
  md: 12,
  lg: 16,
  xl: 24,
  full: 9999,
} as const;

/**
 * Type scale with Kannada-safe line heights (1.5x-1.56x on body copy)
 * so ascenders, vowel signs, and ottakshara conjuncts never clip.
 */
export const typography: Record<
  | 'headlineLg'
  | 'headlineMd'
  | 'titleLg'
  | 'titleMd'
  | 'bodyLg'
  | 'bodyMd'
  | 'labelLg'
  | 'labelMd'
  | 'labelSm',
  TextStyle
> = {
  headlineLg: {
    fontSize: 24,
    lineHeight: 36,
    letterSpacing: -0.3,
    fontWeight: '700',
  },
  headlineMd: {
    fontSize: 20,
    lineHeight: 30,
    letterSpacing: -0.2,
    fontWeight: '700',
  },
  titleLg: {
    fontSize: 18,
    lineHeight: 28,
    letterSpacing: -0.1,
    fontWeight: '600',
  },
  titleMd: {
    fontSize: 16,
    lineHeight: 24,
    letterSpacing: 0,
    fontWeight: '600',
  },
  bodyLg: {
    fontSize: 18,
    lineHeight: 28,
    letterSpacing: 0,
    fontWeight: '400',
  },
  bodyMd: {
    fontSize: 16,
    lineHeight: 25,
    letterSpacing: 0,
    fontWeight: '400',
  },
  labelLg: {
    fontSize: 15,
    lineHeight: 22,
    letterSpacing: 0,
    fontWeight: '600',
  },
  labelMd: {
    fontSize: 14,
    lineHeight: 21,
    letterSpacing: 0,
    fontWeight: '500',
  },
  labelSm: {
    fontSize: 12,
    lineHeight: 18,
    letterSpacing: 0.1,
    fontWeight: '600',
  },
};

export const tabularNums: TextStyle = {
  fontVariant: ['tabular-nums'],
};

export const layout = {
  maxContentWidth: 393,
  minTouchTarget: 48,
  bottomNavClearance: 108,
  detailFooterClearance: 156,
  cameraPreviewHeight: 360,
  reportPreviewHeight: 232,
  borderWidth: 1,
} as const;
