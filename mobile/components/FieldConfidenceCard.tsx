import React, { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import type { ConfidenceLevel, FieldConfidence, Language } from '@/types/api';

interface FieldConfidenceCardProps {
  items: FieldConfidence[];
  language: Language;
}

export function FieldConfidenceCard({ items, language }: FieldConfidenceCardProps) {
  const s = getStrings(language);
  const t = useTypography();
  const [expanded, setExpanded] = useState(false);

  if (!items || items.length === 0) {
    return null;
  }

  const reviewCount = items.filter((item) => item.needs_review).length;
  const missingCount = items.filter((item) => item.level === 'missing').length;

  const badgeMeta = (level: ConfidenceLevel) => {
    switch (level) {
      case 'high':
        return {
          label: s.confidenceHigh,
          bg: colors.safeContainer,
          fg: colors.onSafeContainer,
        };
      case 'medium':
        return {
          label: s.confidenceMedium,
          bg: colors.primaryContainer,
          fg: colors.onPrimaryContainer,
        };
      case 'low':
        return {
          label: s.confidenceLow,
          bg: colors.warningContainer,
          fg: colors.onWarningContainer,
        };
      case 'missing':
      default:
        return {
          label: s.confidenceMissing,
          bg: colors.surfaceContainerLow,
          fg: colors.onSurfaceVariant,
        };
    }
  };

  return (
    <View style={styles.card}>
      <View style={styles.headerRow}>
        <Text style={[t('titleMd'), styles.title]}>{s.confidenceSectionTitle}</Text>
        <Pressable
          onPress={() => setExpanded((prev) => !prev)}
          accessibilityRole="button"
          accessibilityState={{ expanded }}
          style={styles.toggleBtn}
        >
          <Text style={[t('labelSm'), styles.toggleText]}>
            {expanded ? s.confidenceHideDetails : s.confidenceShowDetails}
          </Text>
          <MaterialIcons
            name={expanded ? 'expand-less' : 'expand-more'}
            size={20}
            color={colors.primary}
          />
        </Pressable>
      </View>

      <Text style={[t('labelSm'), styles.disclaimer]}>{s.confidenceDisclaimer}</Text>

      <View style={styles.summaryRow}>
        {reviewCount > 0 ? (
          <View style={styles.pillWarning}>
            <Text style={[t('labelSm'), styles.pillWarningText]}>
              {s.confidenceReviewCount(reviewCount)}
            </Text>
          </View>
        ) : null}
        {missingCount > 0 ? (
          <View style={styles.pillNeutral}>
            <Text style={[t('labelSm'), styles.pillNeutralText]}>
              {s.confidenceMissingCount(missingCount)}
            </Text>
          </View>
        ) : null}
      </View>

      {expanded ? (
        <View style={styles.list}>
          {items.map((item) => {
            const meta = badgeMeta(item.level);
            const label = language === 'kn' ? item.label_kn : item.label_en;
            const reason = language === 'kn' ? item.reason_kn : item.reason_en;
            return (
              <View key={item.field_name} style={styles.itemRow}>
                <View style={styles.itemLeft}>
                  <Text style={[t('labelMd'), styles.itemLabel]}>{label}</Text>
                  <View style={styles.metaLine}>
                    {item.source === 'handwritten' ? (
                      <Text style={[t('labelSm'), styles.sourceTag]}>
                        {s.confidenceHandwrittenSource}
                      </Text>
                    ) : item.source === 'unclear' ? (
                      <Text style={[t('labelSm'), styles.sourceTag]}>
                        {s.confidenceUnclearSource}
                      </Text>
                    ) : null}
                    {reason ? (
                      <Text style={[t('labelSm'), styles.reasonText]}>{reason}</Text>
                    ) : null}
                  </View>
                </View>
                <View style={[styles.levelPill, { backgroundColor: meta.bg }]}>
                  <Text style={[t('labelSm'), { color: meta.fg }]}>{meta.label}</Text>
                </View>
              </View>
            );
          })}
        </View>
      ) : null}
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
    padding: spacing.gutterLg,
    gap: spacing.gutterSm,
  },
  headerRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  title: {
    color: colors.onSurface,
    flexShrink: 1,
  },
  toggleBtn: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 36,
    paddingHorizontal: spacing.gutterSm,
    borderRadius: radii.full,
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
  },
  toggleText: {
    color: colors.primary,
  },
  disclaimer: {
    color: colors.onSurfaceVariant,
  },
  summaryRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterSm,
  },
  pillWarning: {
    backgroundColor: colors.warningContainer,
    borderRadius: radii.full,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
  },
  pillWarningText: {
    color: colors.onWarningContainer,
  },
  pillNeutral: {
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: radii.full,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
  },
  pillNeutralText: {
    color: colors.onSurfaceVariant,
  },
  list: {
    marginTop: spacing.gutterXs,
    borderTopWidth: layout.borderWidth,
    borderTopColor: colors.outlineVariant,
  },
  itemRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
    paddingVertical: spacing.gutterSm,
    borderBottomWidth: layout.borderWidth,
    borderBottomColor: colors.outlineVariant,
  },
  itemLeft: {
    flex: 1,
    gap: 2,
  },
  itemLabel: {
    color: colors.onSurface,
  },
  metaLine: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterXs,
  },
  sourceTag: {
    color: colors.onWarningContainer,
  },
  reasonText: {
    color: colors.onSurfaceVariant,
    flexShrink: 1,
  },
  levelPill: {
    borderRadius: radii.full,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
    flexShrink: 0,
  },
});
