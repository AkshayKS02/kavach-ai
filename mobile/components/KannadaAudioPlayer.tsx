import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, tabularNums } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import { formatDuration } from '@/utils/format';
import type { Language } from '@/types/api';

const WAVEFORM_HEIGHTS = [8, 16, 12, 20, 12, 16, 8, 16, 20, 12, 8, 16, 12, 20, 8, 12];

interface KannadaAudioPlayerProps {
  label: string;
  language: Language;
  isPlaying: boolean;
  progress: number;
  durationSeconds: number;
  currentSeconds: number;
  onToggle: () => void;
  subtitle?: string;
}

export function KannadaAudioPlayer({
  label,
  language,
  isPlaying,
  progress,
  durationSeconds,
  currentSeconds,
  onToggle,
  subtitle,
}: KannadaAudioPlayerProps) {
  const s = getStrings(language);
  const t = useTypography();
  const activeBars = Math.round(
    Math.max(0, Math.min(1, progress)) * WAVEFORM_HEIGHTS.length
  );
  const displayTime = isPlaying
    ? formatDuration(currentSeconds)
    : formatDuration(durationSeconds);

  return (
    <View style={styles.container}>
      <View style={styles.card}>
        <Pressable
          onPress={onToggle}
          accessibilityRole="button"
          accessibilityLabel={
            isPlaying ? s.pauseAudioA11y(label) : s.playAudioA11y(label)
          }
          style={({ pressed }) => [
            styles.playBtn,
            pressed ? styles.playBtnPressed : null,
          ]}
        >
          <MaterialIcons
            name={isPlaying ? 'pause' : 'play-arrow'}
            size={28}
            color={colors.primary}
          />
        </Pressable>

        <View style={styles.meta}>
          <View style={styles.labelRow}>
            <Text style={[t('labelMd'), styles.label]} numberOfLines={1}>
              {label}
            </Text>
            <Text style={[t('labelSm'), styles.time, tabularNums]}>
              {displayTime}
            </Text>
          </View>

          <View style={styles.waveformRow} accessibilityElementsHidden>
            {WAVEFORM_HEIGHTS.map((height, idx) => (
              <View
                key={`bar-${idx}`}
                style={[
                  styles.bar,
                  {
                    height,
                    backgroundColor:
                      idx < activeBars
                        ? colors.onPrimary
                        : colors.waveformInactive,
                  },
                ]}
              />
            ))}
            {subtitle ? (
              <Text style={[t('labelSm'), styles.subtitle]} numberOfLines={1}>
                {subtitle}
              </Text>
            ) : null}
          </View>
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    width: '100%',
    backgroundColor: colors.surface,
    paddingHorizontal: spacing.pageMargin,
    paddingVertical: spacing.gutterSm,
    borderBottomWidth: layout.borderWidth,
    borderBottomColor: colors.outlineVariant,
  },
  card: {
    width: '100%',
    backgroundColor: colors.primary,
    borderRadius: radii.lg,
    padding: spacing.gutterMd,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterMd,
  },
  playBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radii.full,
    backgroundColor: colors.onPrimary,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  playBtnPressed: {
    opacity: 0.88,
  },
  meta: {
    flex: 1,
    minWidth: 0,
    gap: spacing.gutterXs,
  },
  labelRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  label: {
    color: colors.onPrimary,
    flexShrink: 1,
  },
  time: {
    color: colors.onPrimary,
    flexShrink: 0,
  },
  waveformRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    height: 20,
  },
  bar: {
    width: 4,
    borderRadius: radii.full,
  },
  subtitle: {
    color: colors.onPrimary,
    opacity: 0.8,
    marginLeft: spacing.gutterSm,
    flexShrink: 1,
  },
});
