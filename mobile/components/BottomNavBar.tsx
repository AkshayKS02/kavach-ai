import React from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import type { Language } from '@/types/api';

interface BottomNavBarProps {
  activeTab: 'index' | 'history';
  language: Language;
  onSelectHome: () => void;
  onSelectScan: () => void;
  onSelectHistory: () => void;
}

export function BottomNavBar({
  activeTab,
  language,
  onSelectHome,
  onSelectScan,
  onSelectHistory,
}: BottomNavBarProps) {
  const insets = useSafeAreaInsets();
  const s = getStrings(language);
  const t = useTypography();
  const homeActive = activeTab === 'index';
  const historyActive = activeTab === 'history';

  return (
    <View
      style={[
        styles.wrapper,
        { paddingBottom: Math.max(spacing.gutterSm, insets.bottom) },
      ]}
    >
      <View style={styles.row}>
        <Pressable
          onPress={onSelectHome}
          accessibilityRole="tab"
          accessibilityState={{ selected: homeActive }}
          accessibilityLabel={s.navHome}
          style={styles.tabBtn}
        >
          <MaterialIcons
            name="home"
            size={24}
            color={homeActive ? colors.primary : colors.onSurfaceVariant}
          />
          <Text
            style={[
              t('labelSm'),
              { color: homeActive ? colors.primary : colors.onSurfaceVariant },
            ]}
          >
            {s.navHome}
          </Text>
        </Pressable>

        <View style={styles.scanSlot}>
          <Pressable
            onPress={onSelectScan}
            accessibilityRole="button"
            accessibilityLabel={s.navScan}
            style={({ pressed }) => [
              styles.scanFab,
              pressed ? styles.scanFabPressed : null,
            ]}
          >
            <MaterialIcons name="document-scanner" size={26} color={colors.onPrimary} />
          </Pressable>
          <Text style={[t('labelSm'), styles.scanLabel]}>{s.navScan}</Text>
        </View>

        <Pressable
          onPress={onSelectHistory}
          accessibilityRole="tab"
          accessibilityState={{ selected: historyActive }}
          accessibilityLabel={s.navHistory}
          style={styles.tabBtn}
        >
          <MaterialIcons
            name="history"
            size={24}
            color={historyActive ? colors.primary : colors.onSurfaceVariant}
          />
          <Text
            style={[
              t('labelSm'),
              { color: historyActive ? colors.primary : colors.onSurfaceVariant },
            ]}
          >
            {s.navHistory}
          </Text>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrapper: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    backgroundColor: colors.surfaceContainer,
    borderTopWidth: layout.borderWidth,
    borderTopColor: colors.outlineVariant,
    paddingHorizontal: spacing.gutterLg,
    paddingTop: spacing.gutterSm,
  },
  row: {
    width: '100%',
    maxWidth: layout.maxContentWidth,
    flexDirection: 'row',
    alignItems: 'flex-end',
    justifyContent: 'space-between',
  },
  tabBtn: {
    flex: 1,
    minHeight: layout.minTouchTarget,
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.gutterXs,
    borderRadius: radii.md,
  },
  scanSlot: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'flex-end',
  },
  scanFab: {
    marginTop: -24,
    width: 56,
    height: 56,
    borderRadius: radii.full,
    backgroundColor: colors.primary,
    borderWidth: 4,
    borderColor: colors.surfaceContainer,
    alignItems: 'center',
    justifyContent: 'center',
  },
  scanFabPressed: {
    backgroundColor: colors.onPrimaryContainer,
  },
  scanLabel: {
    color: colors.primary,
    marginTop: spacing.gutterXs,
  },
});
