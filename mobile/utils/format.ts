import type { BBox, Language } from '../types/api';

/**
 * Formats an integer/numeric value with Indian comma grouping (e.g. 250000 -> "₹2,50,000").
 */
export function formatINR(amount: number): string {
  const rounded = Math.round(amount);
  const sign = rounded < 0 ? '-' : '';
  const digits = Math.abs(rounded).toString();

  if (digits.length <= 3) {
    return `${sign}₹${digits}`;
  }

  const lastThree = digits.slice(-3);
  const rest = digits.slice(0, -3);
  const groupedRest = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ',');
  return `${sign}₹${groupedRest},${lastThree}`;
}

export function formatDuration(totalSeconds: number): string {
  const clamped = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${mins}:${secs.toString().padStart(2, '0')}`;
}

export function formatRelativeDate(iso: string, lang: Language): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return '';
  }

  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const diffDays = Math.round((startOfToday - startOfDate) / (24 * 60 * 60 * 1000));

  if (diffDays <= 0) {
    return lang === 'kn' ? 'ಇಂದು' : 'Today';
  }
  if (diffDays === 1) {
    return lang === 'kn' ? 'ನಿನ್ನೆ' : 'Yesterday';
  }

  return date.toLocaleDateString(lang === 'kn' ? 'kn-IN' : 'en-IN', {
    day: 'numeric',
    month: 'short',
  });
}

export function buildWhatsAppUrl(message: string): string {
  return `https://wa.me/?text=${encodeURIComponent(message.trim())}`;
}

export interface NormalizedRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * Clamps and converts normalized [y_min, x_min, y_max, x_max] (0..1000) bbox
 * to SVG rect coordinates in the same 0..1000 space.
 */
export function bboxToSvgRect(bbox: BBox): NormalizedRect {
  const clamp = (v: number) => Math.max(0, Math.min(1000, v));
  const yMin = clamp(bbox[0]);
  const xMin = clamp(bbox[1]);
  const yMax = clamp(bbox[2]);
  const xMax = clamp(bbox[3]);
  const minDim = 40;
  const rawWidth = Math.max(minDim, xMax - xMin);
  const rawHeight = Math.max(minDim, yMax - yMin);
  const x = Math.min(xMin, 1000 - rawWidth);
  const y = Math.min(yMin, 1000 - rawHeight);
  return {
    x: Math.max(0, x),
    y: Math.max(0, y),
    width: Math.min(1000, rawWidth),
    height: Math.min(1000, rawHeight),
  };
}

export interface PixelRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * Computes the rendered image/document rectangle inside a container frame
 * when preserving aspect ratio (equivalent to resizeMode="contain").
 */
export function computeContainedRect(
  frameWidth: number,
  frameHeight: number,
  contentAspectRatio: number
): PixelRect {
  const safeFrameW = Math.max(1, frameWidth);
  const safeFrameH = Math.max(1, frameHeight);
  const safeAspect = contentAspectRatio > 0 ? contentAspectRatio : 1;
  const frameAspect = safeFrameW / safeFrameH;

  if (frameAspect > safeAspect) {
    const height = safeFrameH;
    const width = height * safeAspect;
    return {
      left: (safeFrameW - width) / 2,
      top: 0,
      width,
      height,
    };
  }

  const width = safeFrameW;
  const height = width / safeAspect;
  return {
    left: 0,
    top: (safeFrameH - height) / 2,
    width,
    height,
  };
}

/**
 * Converts a normalized 0..1000 bbox inside contentRect into a pixel hit target
 * with minimum touch size, clamped strictly within [0, frameWidth] x [0, frameHeight].
 */
export function clampHitTarget(
  bbox: BBox,
  contentRect: PixelRect,
  frameWidth: number,
  frameHeight: number,
  minTouchSize: number
): PixelRect {
  const rect = bboxToSvgRect(bbox);
  const safeFrameW = Math.max(minTouchSize, frameWidth);
  const safeFrameH = Math.max(minTouchSize, frameHeight);

  const rawWidth = (rect.width / 1000) * contentRect.width;
  const rawHeight = (rect.height / 1000) * contentRect.height;
  const width = Math.min(safeFrameW, Math.max(minTouchSize, rawWidth));
  const height = Math.min(safeFrameH, Math.max(minTouchSize, rawHeight));

  const rawLeft = contentRect.left + (rect.x / 1000) * contentRect.width;
  const rawTop = contentRect.top + (rect.y / 1000) * contentRect.height;

  const left = Math.max(0, Math.min(safeFrameW - width, rawLeft));
  const top = Math.max(0, Math.min(safeFrameH - height, rawTop));

  return { left, top, width, height };
}

export function isValidPlayableUrl(url: string | null | undefined): url is string {
  if (!url) return false;
  return /^https?:\/\/.+/.test(url) || /^file:\/\/.+/.test(url);
}
