import React, { useEffect, useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  Pressable,
  StyleSheet,
  Text,
  View,
  type ImageLoadEvent,
  type LayoutChangeEvent,
} from 'react-native';
import Svg, { Line, Rect, Text as SvgText } from 'react-native-svg';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, tabularNums } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import { getMockDocumentSheet } from '@/services/mockDocumentAssets';
import {
  bboxToSvgRect,
  clampHitTarget,
  computeContainedRect,
} from '@/utils/format';
import type { BBox, DocType, Finding, Language } from '@/types/api';

const MOCK_SHEET_ASPECT = 1;
const BADGE_SIZE = 24;

interface AnnotatedDocumentPreviewProps {
  docType: DocType;
  pageNumber: number;
  imageUri?: string | null;
  findings: Finding[];
  availablePages: number[];
  onChangePage: (page: number) => void;
  onSelectFinding: (finding: Finding) => void;
  language: Language;
  findingIndexMap: Record<string, number>;
  onImageError?: (failedUri: string) => void;
  imageRefreshing?: boolean;
  imageLoadFailed?: boolean;
  /** Render the vector mock sheet when no imageUri is present (mock demo mode only). */
  allowMockSheetFallback?: boolean;
}

export function AnnotatedDocumentPreview({
  docType,
  pageNumber,
  imageUri,
  findings,
  availablePages,
  onChangePage,
  onSelectFinding,
  language,
  findingIndexMap,
  onImageError,
  imageRefreshing = false,
  imageLoadFailed = false,
  allowMockSheetFallback = false,
}: AnnotatedDocumentPreviewProps) {
  const s = getStrings(language);
  const t = useTypography();
  const [frameSize, setFrameSize] = useState<{ width: number; height: number }>({
    width: 320,
    height: layout.reportPreviewHeight,
  });
  const [imageAspectRatio, setImageAspectRatio] = useState<number>(0.78);

  useEffect(() => {
    let active = true;
    if (!imageUri) {
      return undefined;
    }
    Image.getSize(
      imageUri,
      (width, height) => {
        if (active && width > 0 && height > 0) {
          setImageAspectRatio(width / height);
        }
      },
      () => {
        // Keep safe default aspect ratio; onLoad also updates when available.
      }
    );
    return () => {
      active = false;
    };
  }, [imageUri]);

  const sheet = useMemo(
    () => getMockDocumentSheet(docType, pageNumber),
    [docType, pageNumber]
  );

  const pageFindings = useMemo(
    () =>
      findings.filter(
        (f): f is Finding & { bbox: BBox } =>
          f.page_number === pageNumber && f.bbox !== null
      ),
    [findings, pageNumber]
  );

  const contentRect = useMemo(
    () =>
      computeContainedRect(
        frameSize.width,
        frameSize.height,
        imageUri ? imageAspectRatio : MOCK_SHEET_ASPECT
      ),
    [frameSize.height, frameSize.width, imageAspectRatio, imageUri]
  );

  const handleLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    if (width > 0 && height > 0) {
      setFrameSize({ width, height });
    }
  };

  const handleImageLoad = (e: ImageLoadEvent) => {
    const { width, height } = e.nativeEvent.source;
    if (width > 0 && height > 0) {
      setImageAspectRatio(width / height);
    }
  };

  return (
    <View style={styles.card}>
      <View style={styles.headerRow}>
        <Text style={[t('labelMd'), styles.headerTitle]}>
          {s.annotatedClauses(pageNumber)}
        </Text>
        <Text style={[t('labelSm'), styles.headerHint]}>
          {s.tapBoxToInspect}
        </Text>
      </View>

      {availablePages.length > 1 ? (
        <View style={styles.pageSwitcher}>
          {availablePages.map((pg) => {
            const active = pg === pageNumber;
            return (
              <Pressable
                key={pg}
                onPress={() => onChangePage(pg)}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
                style={[
                  styles.pagePill,
                  active ? styles.pagePillActive : styles.pagePillInactive,
                ]}
              >
                <Text
                  style={[
                    t('labelSm'),
                    { color: active ? colors.onPrimary : colors.onSurfaceVariant },
                  ]}
                >
                  {s.pageTab(pg)}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ) : null}

      <View style={styles.previewFrame} onLayout={handleLayout}>
        {/* Content layer: aspect-preserved real photo, localized unavailable state, or mock SVG sheet */}
        {(imageUri && imageLoadFailed) || (!imageUri && !allowMockSheetFallback) ? (
          <View style={styles.imageFallbackWrap}>
            {imageRefreshing ? (
              <>
                <ActivityIndicator size="small" color={colors.primary} />
                <Text style={[t('labelMd'), styles.imageFallbackText]}>
                  {s.imageRefreshing}
                </Text>
              </>
            ) : (
              <Text style={[t('labelMd'), styles.imageFallbackText]}>
                {s.imageUnavailable}
              </Text>
            )}
          </View>
        ) : imageUri ? (
          <Image
            key={imageUri}
            source={{ uri: imageUri }}
            onLoad={handleImageLoad}
            onError={() => onImageError?.(imageUri)}
            resizeMode="contain"
            accessibilityLabel={s.annotatedClauses(pageNumber)}
            style={{
              position: 'absolute',
              left: contentRect.left,
              top: contentRect.top,
              width: contentRect.width,
              height: contentRect.height,
            }}
          />
        ) : (
          <Svg
            width={contentRect.width}
            height={contentRect.height}
            viewBox="0 0 1000 1000"
            preserveAspectRatio="xMidYMid meet"
            style={{
              position: 'absolute',
              left: contentRect.left,
              top: contentRect.top,
            }}
          >
            <Rect x={0} y={0} width={1000} height={1000} fill={colors.surface} />
            <Rect
              x={32}
              y={36}
              width={936}
              height={928}
              rx={16}
              fill={colors.surfaceContainer}
              stroke={colors.outlineVariant}
              strokeWidth={4}
            />
            <SvgText
              x={68}
              y={104}
              fill={colors.primary}
              fontSize={30}
              fontWeight="700"
            >
              {sheet.heading}
            </SvgText>
            <SvgText x={68} y={146} fill={colors.onSurfaceVariant} fontSize={22}>
              {sheet.subHeading}
            </SvgText>
            <Line
              x1={68}
              y1={172}
              x2={932}
              y2={172}
              stroke={colors.outlineVariant}
              strokeWidth={3}
            />
            {sheet.lines.map((line, idx) => (
              <SvgText
                key={`${line.y}-${idx}`}
                x={68}
                y={line.y}
                fill={line.muted ? colors.onSurfaceVariant : colors.onSurface}
                fontSize={line.size ?? 24}
                fontWeight={line.bold ? '700' : '400'}
              >
                {line.text}
              </SvgText>
            ))}
          </Svg>
        )}

        {/* Pixel-space SVG bounding-box layer (zero stroke/aspect distortion) */}
        <Svg
          width={contentRect.width}
          height={contentRect.height}
          viewBox={`0 0 ${contentRect.width} ${contentRect.height}`}
          style={{
            position: 'absolute',
            left: contentRect.left,
            top: contentRect.top,
          }}
        >
          {pageFindings.map((finding) => {
            const rect = bboxToSvgRect(finding.bbox);
            const isTrap = finding.category === 'walk_away_trap';
            const isMissing = finding.category === 'missing_clause';
            const strokeColor = isTrap
              ? colors.error
              : isMissing
                ? colors.warning
                : colors.safe;
            const fillColor = isTrap
              ? colors.errorOverlayFill
              : isMissing
                ? colors.warningOverlayFill
                : colors.safeOverlayFill;

            return (
              <Rect
                key={finding.id}
                x={(rect.x / 1000) * contentRect.width}
                y={(rect.y / 1000) * contentRect.height}
                width={(rect.width / 1000) * contentRect.width}
                height={(rect.height / 1000) * contentRect.height}
                rx={radii.sm}
                fill={fillColor}
                stroke={strokeColor}
                strokeWidth={2}
              />
            );
          })}
        </Svg>

        {/* Native circular numbered badges (never distorted into ovals) + clamped hit targets */}
        {pageFindings.map((finding) => {
          const rect = bboxToSvgRect(finding.bbox);
          const isTrap = finding.category === 'walk_away_trap';
          const isMissing = finding.category === 'missing_clause';
          const badgeColor = isTrap
            ? colors.error
            : isMissing
              ? colors.warning
              : colors.safe;
          const num = findingIndexMap[finding.id] ?? 1;

          const badgeLeft = Math.max(
            0,
            Math.min(
              frameSize.width - BADGE_SIZE,
              contentRect.left + (rect.x / 1000) * contentRect.width - BADGE_SIZE / 3
            )
          );
          const badgeTop = Math.max(
            0,
            Math.min(
              frameSize.height - BADGE_SIZE,
              contentRect.top + (rect.y / 1000) * contentRect.height - BADGE_SIZE / 3
            )
          );

          const hit = clampHitTarget(
            finding.bbox,
            contentRect,
            frameSize.width,
            frameSize.height,
            layout.minTouchTarget
          );
          const title = language === 'kn' ? finding.title_kn : finding.title_en;

          return (
            <React.Fragment key={`overlay-${finding.id}`}>
              <View
                pointerEvents="none"
                style={[
                  styles.numBadge,
                  {
                    left: badgeLeft,
                    top: badgeTop,
                    backgroundColor: badgeColor,
                  },
                ]}
              >
                <Text style={[t('labelSm'), styles.numBadgeText, tabularNums]}>
                  {num}
                </Text>
              </View>

              <Pressable
                onPress={() => onSelectFinding(finding)}
                accessibilityRole="button"
                accessibilityLabel={`${s.tapBoxToInspect}: ${title}`}
                style={[
                  styles.hitTarget,
                  {
                    left: hit.left,
                    top: hit.top,
                    width: hit.width,
                    height: hit.height,
                  },
                ]}
              />
            </React.Fragment>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    width: '100%',
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterMd,
    gap: spacing.gutterSm,
  },
  headerRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  headerTitle: {
    color: colors.onSurface,
  },
  headerHint: {
    color: colors.onSurfaceVariant,
  },
  pageSwitcher: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterSm,
  },
  pagePill: {
    minHeight: 36,
    paddingHorizontal: spacing.gutterMd,
    borderRadius: radii.full,
    borderWidth: layout.borderWidth,
    alignItems: 'center',
    justifyContent: 'center',
  },
  pagePillActive: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  pagePillInactive: {
    backgroundColor: colors.surface,
    borderColor: colors.outlineVariant,
  },
  previewFrame: {
    width: '100%',
    height: layout.reportPreviewHeight,
    borderRadius: radii.md,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    overflow: 'hidden',
    backgroundColor: colors.surface,
    position: 'relative',
  },
  numBadge: {
    position: 'absolute',
    width: BADGE_SIZE,
    height: BADGE_SIZE,
    borderRadius: BADGE_SIZE / 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  numBadgeText: {
    color: colors.onPrimary,
  },
  hitTarget: {
    position: 'absolute',
    backgroundColor: 'transparent',
  },
  imageFallbackWrap: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.gutterSm,
    padding: spacing.gutterLg,
    backgroundColor: colors.surface,
  },
  imageFallbackText: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
  },
});
