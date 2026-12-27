import React from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { colors, layout, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';

export type ButtonVariant = 'primary' | 'whatsapp' | 'secondary' | 'ghost';

interface PrimaryButtonProps {
  label: string;
  onPress: () => void;
  variant?: ButtonVariant;
  icon?: keyof typeof MaterialIcons.glyphMap;
  disabled?: boolean;
  loading?: boolean;
  accessibilityLabel?: string;
}

export function PrimaryButton({
  label,
  onPress,
  variant = 'primary',
  icon,
  disabled = false,
  loading = false,
  accessibilityLabel,
}: PrimaryButtonProps) {
  const t = useTypography();
  const isDisabled = disabled || loading;

  const palette = (() => {
    switch (variant) {
      case 'whatsapp':
        return {
          bg: colors.safe,
          pressedBg: colors.onSafeContainer,
          fg: colors.onSafe,
          borderColor: colors.safe,
          borderWidth: 0,
        };
      case 'secondary':
        return {
          bg: colors.surfaceContainer,
          pressedBg: colors.primaryContainer,
          fg: colors.primary,
          borderColor: colors.outlineVariant,
          borderWidth: layout.borderWidth,
        };
      case 'ghost':
        return {
          bg: colors.surfaceContainer,
          pressedBg: colors.primaryContainer,
          fg: colors.primary,
          borderColor: 'transparent',
          borderWidth: 0,
        };
      default:
        return {
          bg: colors.primary,
          pressedBg: colors.onPrimaryContainer,
          fg: colors.onPrimary,
          borderColor: colors.primary,
          borderWidth: 0,
        };
    }
  })();

  return (
    <Pressable
      onPress={onPress}
      disabled={isDisabled}
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      style={({ pressed }) => [
        styles.button,
        {
          backgroundColor: pressed && !isDisabled ? palette.pressedBg : palette.bg,
          borderColor: palette.borderColor,
          borderWidth: palette.borderWidth,
          opacity: isDisabled ? 0.5 : pressed ? 0.92 : 1,
        },
      ]}
    >
      {loading ? (
        <ActivityIndicator size="small" color={palette.fg} />
      ) : (
        <View style={styles.content}>
          {icon ? <MaterialIcons name={icon} size={20} color={palette.fg} /> : null}
          <Text style={[t('labelLg'), styles.label, { color: palette.fg }]}>
            {label}
          </Text>
        </View>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    width: '100%',
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterXl,
    paddingVertical: spacing.gutterMd,
    borderRadius: radii.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  content: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.gutterSm,
  },
  label: {
    textAlign: 'center',
    flexShrink: 1,
  },
});
