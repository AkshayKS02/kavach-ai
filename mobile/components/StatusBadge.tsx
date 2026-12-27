import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { colors, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';

export type StatusBadgeVariant = 'error' | 'warning' | 'safe' | 'verified';

interface StatusBadgeProps {
  variant: StatusBadgeVariant;
  label: string;
  showIcon?: boolean;
}

const VARIANT_CONFIG: Record<
  StatusBadgeVariant,
  {
    bg: string;
    fg: string;
    icon: keyof typeof MaterialIcons.glyphMap;
  }
> = {
  error: {
    bg: colors.errorContainer,
    fg: colors.onErrorContainer,
    icon: 'error-outline',
  },
  warning: {
    bg: colors.warningContainer,
    fg: colors.onWarningContainer,
    icon: 'warning-amber',
  },
  safe: {
    bg: colors.safeContainer,
    fg: colors.onSafeContainer,
    icon: 'check-circle-outline',
  },
  verified: {
    bg: colors.primaryContainer,
    fg: colors.onPrimaryContainer,
    icon: 'verified',
  },
};

export function StatusBadge({
  variant,
  label,
  showIcon = true,
}: StatusBadgeProps) {
  const cfg = VARIANT_CONFIG[variant];
  const t = useTypography();

  return (
    <View
      style={[styles.badge, { backgroundColor: cfg.bg }]}
      accessibilityRole="text"
      accessibilityLabel={label}
    >
      {showIcon ? (
        <MaterialIcons name={cfg.icon} size={16} color={cfg.fg} />
      ) : null}
      <Text style={[t('labelSm'), styles.label, { color: cfg.fg }]}>
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    flexDirection: 'row',
    alignItems: 'center',
    alignSelf: 'flex-start',
    gap: spacing.gutterXs,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    flexShrink: 1,
  },
  label: {
    flexShrink: 1,
  },
});
