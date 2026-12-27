import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, tabularNums } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import { formatINR } from '@/utils/format';
import type { CostBreakdown, DocType, Language } from '@/types/api';

interface CostComparisonCardProps {
  cost: CostBreakdown;
  docType: DocType;
  language: Language;
}

export function CostComparisonCard({
  cost,
  docType,
  language,
}: CostComparisonCardProps) {
  const s = getStrings(language);
  const t = useTypography();
  const isLease = docType === 'shop_lease';
  const heading = isLease ? s.trueEffectiveCost : s.trueEffectiveQuoteCost;
  const printedLabel = isLease ? s.printedRent : s.printedQuote;
  const effectiveLabel = isLease ? s.trueMonthlyCost : s.trueQuoteTotal;
  const hasIncrease = cost.true_monthly_cost > cost.printed_monthly_cost;

  return (
    <View style={styles.card}>
      <Text style={[t('titleMd'), styles.heading]}>{heading}</Text>

      <View style={styles.grid}>
        <View style={styles.printedBox}>
          <Text style={[t('labelSm'), styles.printedLabel]}>{printedLabel}</Text>
          <Text style={[t('headlineMd'), styles.printedValue, tabularNums]}>
            {formatINR(cost.printed_monthly_cost)}
          </Text>
        </View>

        <View style={hasIncrease ? styles.trueBoxAlert : styles.printedBox}>
          <Text
            style={[
              t('labelSm'),
              hasIncrease ? styles.trueLabelAlert : styles.printedLabel,
            ]}
          >
            {effectiveLabel}
          </Text>
          <Text
            style={[
              t('headlineMd'),
              hasIncrease ? styles.trueValueAlert : styles.printedValue,
              tabularNums,
            ]}
          >
            {formatINR(cost.true_monthly_cost)}
          </Text>
        </View>
      </View>

      {cost.add_ons.length > 0 ? (
        <View style={styles.chipsWrap}>
          {cost.add_ons.map((addon, idx) => (
            <View key={`${addon.label}-${idx}`} style={styles.chip}>
              <Text style={[t('labelSm'), styles.chipText, tabularNums]}>
                {addon.label}
              </Text>
            </View>
          ))}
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
    gap: spacing.gutterMd,
  },
  heading: {
    color: colors.onSurface,
  },
  grid: {
    flexDirection: 'row',
    gap: spacing.gutterMd,
  },
  printedBox: {
    flex: 1,
    borderRadius: radii.md,
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    padding: spacing.gutterMd,
    gap: spacing.gutterXs,
  },
  printedLabel: {
    color: colors.onSurfaceVariant,
  },
  printedValue: {
    color: colors.onSurface,
  },
  trueBoxAlert: {
    flex: 1,
    borderRadius: radii.md,
    backgroundColor: colors.errorContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.error,
    padding: spacing.gutterMd,
    gap: spacing.gutterXs,
  },
  trueLabelAlert: {
    color: colors.onErrorContainer,
  },
  trueValueAlert: {
    color: colors.onErrorContainer,
  },
  chipsWrap: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterSm,
  },
  chip: {
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    backgroundColor: colors.surfaceContainerLow,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
  },
  chipText: {
    color: colors.onSurface,
  },
});
