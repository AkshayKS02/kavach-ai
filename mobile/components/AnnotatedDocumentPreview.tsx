import React, { useMemo, useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View, type LayoutChangeEvent } from 'react-native';
import Svg, { Circle, Line, Rect, Text as SvgText } from 'react-native-svg';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, typography } from '@/constants/theme';
import { getMockDocumentSheet } from '@/services/mockDocumentAssets';
import { bboxToSvgRect } from '@/utils/format';
import type { DocType, Finding, Language } from '@/types/api';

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
}: AnnotatedDocumentPreviewProps) {
  const s = getStrings(language);
  const [frameSize, setFrameSize] = useState<{ width: number; height: number }>({
    width: 320,
    height: layout.reportPreviewHeight,
  });

  const sheet = useMemo(
    () => getMockDocumentSheet(docType, pageNumber),
    [docType, pageNumber]
  );

  const pageFindings = useMemo(
    () =>
      findings.filter(
        (f): f is Finding & { bbox: [number, number, number, number] } =>
          f.page_number === pageNumber && f.bbox !== null
      ),
    [findings, pageNumber]
  );

  const handleLayout = (e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    if (width > 0 && height > 0) {
      setFrameSize({ width, height });
    }
  };

  return (
    <View style={styles.card}>
      <View style={styles.headerRow}>
        <Text style={[typography.labelMd, styles.headerTitle]}>
          {s.annotatedClauses(pageNumber)}
        </Text>
        <Text style={[typography.labelSm, styles.headerHint]}>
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
                    typography.labelSm,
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
        {imageUri ? (
          <Image
            source={{ uri: imageUri }}
            style={StyleSheet.absoluteFill}
            resizeMode="stretch"
            accessibilityLabel={s.annotatedClauses(pageNumber)}
          />
        ) : null}

        <Svg
          width={frameSize.width}
          height={frameSize.height}
          viewBox="0 0 1000 1000"
          preserveAspectRatio="none"
          style={StyleSheet.absoluteFill}
        >
          {!imageUri ? (
            <>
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
            </>
          ) : null}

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
            const num = findingIndexMap[finding.id] ?? 1;

            return (
              <React.Fragment key={finding.id}>
                <Rect
                  x={rect.x}
                  y={rect.y}
                  width={rect.width}
                  height={rect.height}
                  rx={16}
                  fill={fillColor}
                  stroke={strokeColor}
                  strokeWidth={8}
                />
                <Circle
                  cx={Math.max(36, rect.x)}
                  cy={Math.max(36, rect.y)}
                  r={36}
                  fill={strokeColor}
                />
                <SvgText
                  x={Math.max(36, rect.x)}
                  y={Math.max(36, rect.y) + 12}
                  textAnchor="middle"
                  fill={colors.onPrimary}
                  fontSize={36}
                  fontWeight="700"
                >
                  {String(num)}
                </SvgText>
              </React.Fragment>
            );
          })}
        </Svg>

        {/* Native accessible press overlays aligned from normalized 0..1000 coordinates */}
        {pageFindings.map((finding) => {
          const rect = bboxToSvgRect(finding.bbox);
          const left = (rect.x / 1000) * frameSize.width;
          const top = (rect.y / 1000) * frameSize.height;
          const width = Math.max(layout.minTouchTarget, (rect.width / 1000) * frameSize.width);
          const height = Math.max(layout.minTouchTarget, (rect.height / 1000) * frameSize.height);
          const title = language === 'kn' ? finding.title_kn : finding.title_en;

          return (
            <Pressable
              key={`hit-${finding.id}`}
              onPress={() => onSelectFinding(finding)}
              accessibilityRole="button"
              accessibilityLabel={`${s.tapBoxToInspect}: ${title}`}
              style={[
                styles.hitTarget,
                { left, top, width, height },
              ]}
            />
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
  hitTarget: {
    position: 'absolute',
    backgroundColor: 'transparent',
  },
});
