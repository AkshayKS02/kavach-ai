import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, tabularNums, typography } from '@/constants/theme';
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
  const printedLabel = docType === 'shop_lease' ? s.printedRent : s.printedQuote;

  return (
    <View style={styles.card}>
      <Text style={[typography.titleMd, styles.heading]}>{s.trueEffectiveCost}</Text>

      <View style={styles.grid}>
        <View style={styles.printedBox}>
          <Text style={[typography.labelSm, styles.printedLabel]}>{printedLabel}</Text>
          <Text style={[typography.headlineMd, styles.printedValue, tabularNums]}>
            {formatINR(cost.printed_monthly_cost)}
          </Text>
        </View>

        <View style={styles.trueBox}>
          <Text style={[typography.labelSm, styles.trueLabel]}>{s.trueMonthlyCost}</Text>
          <Text style={[typography.headlineMd, styles.trueValue, tabularNums]}>
            {formatINR(cost.true_monthly_cost)}
          </Text>
        </View>
      </View>

      {cost.add_ons.length > 0 ? (
        <View style={styles.chipsWrap}>
          {cost.add_ons.map((addon, idx) => (
            <View key={`${addon.label}-${idx}`} style={styles.chip}>
              <Text style={[typography.labelSm, styles.chipText, tabularNums]}>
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
  trueBox: {
    flex: 1,
    borderRadius: radii.md,
    backgroundColor: colors.errorContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.error,
    padding: spacing.gutterMd,
    gap: spacing.gutterXs,
  },
  trueLabel: {
    color: colors.onErrorContainer,
  },
  trueValue: {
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
