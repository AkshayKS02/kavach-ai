import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { StatusBadge } from '@/components/StatusBadge';
import { getDocShortLabel, getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, tabularNums } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import { formatINR, formatRelativeDate } from '@/utils/format';
import { mapStatusBadgeToVariant } from '@/utils/status';
import type { Language, ScanSummary } from '@/types/api';

interface ScanSummaryCardProps {
  summary: ScanSummary;
  language: Language;
  onPress: () => void;
  showDocType?: boolean;
}

export function ScanSummaryCard({
  summary,
  language,
  onPress,
  showDocType = false,
}: ScanSummaryCardProps) {
  const s = getStrings(language);
  const t = useTypography();
  const badgeVariant = mapStatusBadgeToVariant(summary.status_badge);

  const countText =
    summary.walk_away_count > 0 || summary.missing_count > 0
      ? s.trapCountSummary(summary.walk_away_count, summary.missing_count)
      : summary.status_badge === 'warning'
        ? s.reviewSuggested
        : s.safeToNegotiate;

  const isCritical = badgeVariant === 'error';
  const amountSuffix =
    summary.doc_type === 'shop_lease' ? s.trueCostSuffix : s.quoteTotalSuffix;

  const metaRight = isCritical
    ? `${formatINR(summary.true_monthly_cost)}${amountSuffix}`
    : formatRelativeDate(summary.created_at, language);

  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${summary.title}, ${countText}`}
      style={({ pressed }) => [
        styles.card,
        pressed ? styles.cardPressed : null,
      ]}
    >
      <View style={styles.topRow}>
        <View style={styles.titleWrap}>
          {showDocType ? (
            <View style={styles.docTypeRow}>
              <MaterialIcons
                name={summary.doc_type === 'shop_lease' ? 'storefront' : 'receipt-long'}
                size={16}
                color={colors.primary}
              />
              <Text style={[t('labelSm'), styles.docTypeText]}>
                {getDocShortLabel(summary.doc_type, language)}
              </Text>
            </View>
          ) : null}
          <Text style={[t('titleMd'), styles.title]}>{summary.title}</Text>
        </View>
        <MaterialIcons name="chevron-right" size={20} color={colors.onSurfaceVariant} />
      </View>

      <View style={styles.bottomRow}>
        <StatusBadge variant={badgeVariant} label={countText} />
        <Text
          style={[
            t(isCritical ? 'titleMd' : 'bodyMd'),
            isCritical ? styles.costText : styles.dateText,
            tabularNums,
          ]}
        >
          {metaRight}
        </Text>
      </View>
    </Pressable>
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
  cardPressed: {
    borderColor: colors.primary,
  },
  topRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  titleWrap: {
    flex: 1,
    gap: spacing.gutterXs,
  },
  docTypeRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
  },
  docTypeText: {
    color: colors.primary,
  },
  title: {
    color: colors.onSurface,
  },
  bottomRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  costText: {
    color: colors.onSurface,
  },
  dateText: {
    color: colors.onSurfaceVariant,
  },
});
