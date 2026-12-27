import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';

export const MAX_UPLOAD_IMAGE_WIDTH = 1600;
export const UPLOAD_JPEG_QUALITY = 0.85;
export const MAX_UPLOAD_BYTES = 5 * 1024 * 1024; // 5 MB ceiling matching backend storage

export interface ResizeTarget {
  width: number;
  height: number;
}

export interface PreparedUploadImage {
  uri: string;
  width: number;
  height: number;
  mimeType: 'image/jpeg';
  fileName: string;
}

/**
 * Computes downscaled dimensions preserving aspect ratio only when width exceeds maxWidth.
 * Returns null if no resizing is needed (smaller images are never upscaled).
 */
export function computeResizeAction(
  width: number,
  height: number,
  maxWidth: number = MAX_UPLOAD_IMAGE_WIDTH
): ResizeTarget | null {
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
    return null;
  }
  if (width <= maxWidth) {
    return null;
  }
  const scale = maxWidth / width;
  return {
    width: Math.round(maxWidth),
    height: Math.max(1, Math.round(height * scale)),
  };
}

/**
 * Client-side compression before upload (max width 1600px, JPEG quality 0.85)
 * using the SDK 58 ImageManipulator contextual API.
 */
export async function prepareImageForUpload(
  uri: string,
  pageNumber: number,
  knownSize?: { width?: number; height?: number }
): Promise<PreparedUploadImage> {
  const safePage = Math.max(1, Math.floor(pageNumber));
  const loadOptions =
    knownSize?.width && knownSize.width > MAX_UPLOAD_IMAGE_WIDTH
      ? { maxWidth: MAX_UPLOAD_IMAGE_WIDTH }
      : undefined;

  const context = ImageManipulator.manipulate(uri, loadOptions);

  if (knownSize?.width && knownSize?.height) {
    const resizeTarget = computeResizeAction(
      knownSize.width,
      knownSize.height,
      MAX_UPLOAD_IMAGE_WIDTH
    );
    if (resizeTarget) {
      context.resize({ width: resizeTarget.width });
    }
  }

  let imageRef = await context.renderAsync();

  // If dimensions were unknown ahead of time, ensure width never exceeds MAX_UPLOAD_IMAGE_WIDTH.
  if (imageRef.width > MAX_UPLOAD_IMAGE_WIDTH) {
    const fallbackCtx = ImageManipulator.manipulate(imageRef);
    fallbackCtx.resize({ width: MAX_UPLOAD_IMAGE_WIDTH });
    imageRef = await fallbackCtx.renderAsync();
  }

  const saved = await imageRef.saveAsync({
    format: SaveFormat.JPEG,
    compress: UPLOAD_JPEG_QUALITY,
  });

  return {
    uri: saved.uri,
    width: saved.width,
    height: saved.height,
    mimeType: 'image/jpeg',
    fileName: `page-${safePage}-${Date.now()}.jpg`,
  };
}
