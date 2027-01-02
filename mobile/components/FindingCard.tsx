import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { StatusBadge, type StatusBadgeVariant } from '@/components/StatusBadge';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import type { Finding, Language } from '@/types/api';

interface FindingCardProps {
  finding: Finding;
  language: Language;
  indexNumber?: number;
  onPress: () => void;
}

export function FindingCard({
  finding,
  language,
  indexNumber,
  onPress,
}: FindingCardProps) {
  const s = getStrings(language);
  const t = useTypography();
  const title = language === 'kn' ? finding.title_kn : finding.title_en;
  const summary = language === 'kn' ? finding.summary_kn : finding.summary_en;

  let badgeVariant: StatusBadgeVariant = 'safe';
  let badgeLabel: string = s.negotiateBadge;

  if (finding.category === 'walk_away_trap') {
    badgeVariant = 'error';
    badgeLabel = s.walkAwayTrapBadge;
  } else if (finding.category === 'missing_clause') {
    badgeVariant = 'warning';
    badgeLabel = s.missingClauseBadge;
  }

  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`${badgeLabel}: ${title}`}
      style={({ pressed }) => [styles.card, pressed ? styles.cardPressed : null]}
    >
      <View style={styles.topRow}>
        <View style={styles.leftBadges}>
          {indexNumber !== undefined ? (
            <View
              style={[
                styles.numBadge,
                {
                  backgroundColor:
                    badgeVariant === 'error'
                      ? colors.error
                      : badgeVariant === 'warning'
                        ? colors.warning
                        : colors.safe,
                },
              ]}
            >
              <Text style={[t('labelSm'), styles.numText]}>{indexNumber}</Text>
            </View>
          ) : null}
          <StatusBadge variant={badgeVariant} label={badgeLabel} showIcon={false} />
          {finding.confidence_level === 'low' ? (
            <StatusBadge variant="warning" label={s.confidenceLowBadge} showIcon={false} />
          ) : null}
        </View>
        <MaterialIcons name="chevron-right" size={20} color={colors.onSurfaceVariant} />
      </View>

      <Text style={[t('titleMd'), styles.title]}>{title}</Text>
      <Text style={[t('bodyMd'), styles.summary]}>{summary}</Text>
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
  leftBadges: {
    flex: 1,
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: spacing.gutterSm,
    minWidth: 0,
  },
  numBadge: {
    width: 24,
    height: 24,
    borderRadius: radii.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  numText: {
    color: colors.onPrimary,
  },
  title: {
    color: colors.onSurface,
  },
  summary: {
    color: colors.onSurfaceVariant,
  },
});
