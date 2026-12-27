import React from 'react';
import { StyleSheet, Text, View, type ViewStyle } from 'react-native';
import { colors, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import type { ProblemQuadrant } from '@/types/api';

interface QuadBlurOverlayProps {
  quadrant: ProblemQuadrant | null;
  blurLabel: string;
}

function getQuadrantStyle(quadrant: ProblemQuadrant): ViewStyle {
  switch (quadrant) {
    case 'top_left':
      return { top: 16, left: 16, width: '44%', height: '34%' };
    case 'top_right':
      return { top: 16, right: 16, width: '44%', height: '34%' };
    case 'bottom_left':
      return { bottom: 16, left: 16, width: '44%', height: '34%' };
    case 'bottom_right':
      return { bottom: 16, right: 16, width: '44%', height: '30%' };
    case 'full_page':
    default:
      return { top: 16, bottom: 16, left: 16, right: 16 };
  }
}

export function QuadBlurOverlay({ quadrant, blurLabel }: QuadBlurOverlayProps) {
  const t = useTypography();
  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="none">
      {/* Four white L-shaped corner alignment brackets */}
      <View style={[styles.bracket, styles.topLeft]} />
      <View style={[styles.bracket, styles.topRight]} />
      <View style={[styles.bracket, styles.bottomLeft]} />
      <View style={[styles.bracket, styles.bottomRight]} />

      {quadrant ? (
        <View style={[styles.blurBox, getQuadrantStyle(quadrant)]}>
          <View style={styles.blurPill}>
            <Text style={[t('labelSm'), styles.blurText]}>{blurLabel}</Text>
          </View>
        </View>
      ) : null}
    </View>
  );
}

const BRACKET_SIZE = 24;

const styles = StyleSheet.create({
  bracket: {
    position: 'absolute',
    width: BRACKET_SIZE,
    height: BRACKET_SIZE,
    borderColor: colors.onPrimary,
  },
  topLeft: {
    top: 12,
    left: 12,
    borderTopWidth: 2,
    borderLeftWidth: 2,
    borderTopLeftRadius: radii.sm,
  },
  topRight: {
    top: 12,
    right: 12,
    borderTopWidth: 2,
    borderRightWidth: 2,
    borderTopRightRadius: radii.sm,
  },
  bottomLeft: {
    bottom: 12,
    left: 12,
    borderBottomWidth: 2,
    borderLeftWidth: 2,
    borderBottomLeftRadius: radii.sm,
  },
  bottomRight: {
    bottom: 12,
    right: 12,
    borderBottomWidth: 2,
    borderRightWidth: 2,
    borderBottomRightRadius: radii.sm,
  },
  blurBox: {
    position: 'absolute',
    borderWidth: 2,
    borderColor: colors.warning,
    backgroundColor: colors.warningOverlayFill,
    borderRadius: radii.md,
    padding: spacing.gutterXs,
    alignItems: 'flex-end',
    justifyContent: 'flex-start',
  },
  blurPill: {
    paddingHorizontal: spacing.gutterSm,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    backgroundColor: colors.warning,
  },
  blurText: {
    color: colors.onWarning,
  },
});
