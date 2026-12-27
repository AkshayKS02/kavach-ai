import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import type { Language } from '@/types/api';

interface LanguageToggleProps {
  value: Language;
  onChange: (lang: Language) => void;
  size?: 'home' | 'compact';
}

export function LanguageToggle({
  value,
  onChange,
  size = 'home',
}: LanguageToggleProps) {
  const s = getStrings(value);
  const t = useTypography();
  const pillHeight = size === 'compact' ? 36 : 40;
  const textStyle = t(size === 'compact' ? 'labelSm' : 'labelMd');

  return (
    <View style={styles.track} accessibilityRole="radiogroup" accessibilityLabel={s.languageLabel}>
      <Pressable
        onPress={() => onChange('en')}
        accessibilityRole="radio"
        accessibilityState={{ checked: value === 'en' }}
        accessibilityLabel="English"
        style={[
          styles.pill,
          { minHeight: pillHeight },
          value === 'en' ? styles.activePill : styles.inactivePill,
        ]}
      >
        <Text
          style={[
            textStyle,
            value === 'en' ? styles.activeText : styles.inactiveText,
          ]}
        >
          EN
        </Text>
      </Pressable>

      <Pressable
        onPress={() => onChange('kn')}
        accessibilityRole="radio"
        accessibilityState={{ checked: value === 'kn' }}
        accessibilityLabel="Kannada"
        style={[
          styles.pill,
          { minHeight: pillHeight },
          value === 'kn' ? styles.activePill : styles.inactivePill,
        ]}
      >
        <Text
          style={[
            textStyle,
            value === 'kn' ? styles.activeText : styles.inactiveText,
          ]}
        >
          ಕನ್ನಡ
        </Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  track: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.full,
    padding: spacing.gutterXs,
    flexShrink: 0,
  },
  pill: {
    paddingHorizontal: spacing.gutterMd,
    borderRadius: radii.full,
    alignItems: 'center',
    justifyContent: 'center',
  },
  activePill: {
    backgroundColor: colors.primary,
  },
  inactivePill: {
    backgroundColor: colors.surfaceContainer,
  },
  activeText: {
    color: colors.onPrimary,
  },
  inactiveText: {
    color: colors.onSurfaceVariant,
  },
});
