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

function formatSignedINR(delta: number): string {
  if (delta > 0) return `+${formatINR(delta)}`;
  if (delta < 0) return `-${formatINR(Math.abs(delta))}`;
  return formatINR(0);
}

function formatRatePct(rate: number): string {
  const pct = rate * 100;
  return Number.isInteger(pct) ? `${pct}` : pct.toFixed(1).replace(/\.0$/, '');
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
  const delta = cost.true_monthly_cost - cost.printed_monthly_cost;
  const hasIncrease = delta > 0;
  const hasDecrease = delta < 0;

  const adjustments = cost.adjustments ?? [];
  const oppMonthly = cost.deposit_opportunity_cost_monthly ?? 0;
  const oppRate = cost.deposit_opportunity_cost_annual_rate ?? 0.12;
  const effectiveDeposit = cost.effective_deposit_amount ?? null;
  const monthlyCashOutflow = cost.monthly_cash_outflow ?? null;
  const showDepositDisclosure = isLease && oppMonthly > 0;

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

        <View
          style={
            hasIncrease
              ? styles.trueBoxAlert
              : hasDecrease
                ? styles.trueBoxSafe
                : styles.printedBox
          }
        >
          <Text
            style={[
              t('labelSm'),
              hasIncrease
                ? styles.trueLabelAlert
                : hasDecrease
                  ? styles.trueLabelSafe
                  : styles.printedLabel,
            ]}
          >
            {effectiveLabel}
          </Text>
          <Text
            style={[
              t('headlineMd'),
              hasIncrease
                ? styles.trueValueAlert
                : hasDecrease
                  ? styles.trueValueSafe
                  : styles.printedValue,
              tabularNums,
            ]}
          >
            {formatINR(cost.true_monthly_cost)}
          </Text>
        </View>
      </View>

      {hasIncrease || hasDecrease ? (
        <Text
          style={[
            t('labelSm'),
            hasDecrease ? styles.deltaNoteSafe : styles.deltaNoteAlert,
            tabularNums,
          ]}
        >
          {hasDecrease
            ? s.costLoweredSummary(formatINR(Math.abs(delta)))
            : s.costIncreasedSummary(formatINR(delta))}
        </Text>
      ) : null}

      {adjustments.length > 0 ? (
        <View style={styles.breakdownBox}>
          <Text style={[t('labelSm'), styles.breakdownTitle]}>
            {s.costBreakdownTitle}
          </Text>
          {adjustments.map((adj, idx) => {
            const label = language === 'kn' ? adj.label_kn : adj.label_en;
            const basis = language === 'kn' ? adj.basis_kn : adj.basis_en;
            const isNegative = adj.delta < 0;
            return (
              <View key={`${adj.field}-${adj.kind}-${idx}`} style={styles.adjRow}>
                <View style={styles.adjLeft}>
                  <View style={styles.adjLabelRow}>
                    <Text style={[t('labelMd'), styles.adjLabel]}>{label}</Text>
                    {adj.is_override ? (
                      <View style={styles.miniTagOverride}>
                        <Text style={[t('labelSm'), styles.miniTagOverrideText]}>
                          {s.costOverrideLabel}
                        </Text>
                      </View>
                    ) : null}
                    {adj.is_assumed ? (
                      <View style={styles.miniTagAssumed}>
                        <Text style={[t('labelSm'), styles.miniTagAssumedText]}>
                          {s.costAssumedLabel}
                        </Text>
                      </View>
                    ) : null}
                  </View>
                  {basis ? (
                    <Text style={[t('labelSm'), styles.adjBasis, tabularNums]}>
                      {basis}
                    </Text>
                  ) : null}
                  {!adj.included_in_total ? (
                    <Text style={[t('labelSm'), styles.adjMeta]}>
                      {s.costNotInTotalNote}
                    </Text>
                  ) : null}
                </View>
                <Text
                  style={[
                    t('labelMd'),
                    isNegative
                      ? styles.adjDeltaNegative
                      : !adj.included_in_total
                        ? styles.adjDeltaMuted
                        : styles.adjDeltaPositive,
                    tabularNums,
                  ]}
                >
                  {formatSignedINR(adj.delta)}
                </Text>
              </View>
            );
          })}
        </View>
      ) : cost.add_ons.length > 0 ? (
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

      {showDepositDisclosure ? (
        <View style={styles.disclosureBox}>
          <Text style={[t('labelSm'), styles.disclosureTitle]}>
            {s.costDepositAssumptionTitle(formatRatePct(oppRate))}
          </Text>
          {effectiveDeposit !== null ? (
            <Text style={[t('labelSm'), styles.disclosureBody, tabularNums]}>
              {`${formatINR(effectiveDeposit)} × (${formatRatePct(oppRate)}% ÷ 12) = ${formatINR(oppMonthly)}${s.perMonthShort}`}
            </Text>
          ) : null}
          <Text style={[t('labelSm'), styles.disclosureBody]}>
            {s.costDepositAssumptionNote}
          </Text>
          {monthlyCashOutflow !== null ? (
            <Text style={[t('labelSm'), styles.cashOutflowRow, tabularNums]}>
              {`${s.costActualCashOutflow}: ${formatINR(monthlyCashOutflow)}${s.perMonthShort}`}
            </Text>
          ) : null}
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
  trueBoxSafe: {
    flex: 1,
    borderRadius: radii.md,
    backgroundColor: colors.safeContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.safe,
    padding: spacing.gutterMd,
    gap: spacing.gutterXs,
  },
  trueLabelSafe: {
    color: colors.onSafeContainer,
  },
  trueValueSafe: {
    color: colors.onSafeContainer,
  },
  deltaNoteAlert: {
    color: colors.onErrorContainer,
  },
  deltaNoteSafe: {
    color: colors.onSafeContainer,
  },
  breakdownBox: {
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.md,
    padding: spacing.gutterMd,
    gap: spacing.gutterSm,
  },
  breakdownTitle: {
    color: colors.onSurfaceVariant,
  },
  adjRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
    paddingTop: spacing.gutterXs,
    borderTopWidth: layout.borderWidth,
    borderTopColor: colors.outlineVariant,
  },
  adjLeft: {
    flex: 1,
    gap: 2,
  },
  adjLabelRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: spacing.gutterXs,
  },
  adjLabel: {
    color: colors.onSurface,
    flexShrink: 1,
  },
  adjBasis: {
    color: colors.onSurfaceVariant,
  },
  adjMeta: {
    color: colors.onSurfaceVariant,
  },
  adjDeltaPositive: {
    color: colors.onSurface,
    flexShrink: 0,
  },
  adjDeltaNegative: {
    color: colors.onSafeContainer,
    flexShrink: 0,
  },
  adjDeltaMuted: {
    color: colors.onSurfaceVariant,
    flexShrink: 0,
  },
  miniTagOverride: {
    backgroundColor: colors.warningContainer,
    borderRadius: radii.full,
    paddingHorizontal: spacing.gutterSm,
    paddingVertical: 2,
  },
  miniTagOverrideText: {
    color: colors.onWarningContainer,
  },
  miniTagAssumed: {
    backgroundColor: colors.primaryContainer,
    borderRadius: radii.full,
    paddingHorizontal: spacing.gutterSm,
    paddingVertical: 2,
  },
  miniTagAssumedText: {
    color: colors.onPrimaryContainer,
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
  disclosureBox: {
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.md,
    padding: spacing.gutterMd,
    gap: spacing.gutterXs,
  },
  disclosureTitle: {
    color: colors.onPrimaryContainer,
  },
  disclosureBody: {
    color: colors.onSurfaceVariant,
  },
  cashOutflowRow: {
    color: colors.onSurface,
    paddingTop: spacing.gutterXs,
  },
});
