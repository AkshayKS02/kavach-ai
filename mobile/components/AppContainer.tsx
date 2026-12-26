import React from 'react';
import { StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors, layout } from '@/constants/theme';

interface AppContainerProps {
  children: React.ReactNode;
  dark?: boolean;
  edges?: Array<'top' | 'bottom' | 'left' | 'right'>;
}

export function AppContainer({
  children,
  dark = false,
  edges = ['top'],
}: AppContainerProps) {
  const backgroundColor = dark ? colors.onSurface : colors.surface;
  return (
    <SafeAreaView style={[styles.safe, { backgroundColor }]} edges={edges}>
      <View style={[styles.frame, { backgroundColor }]}>{children}</View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    alignItems: 'center',
  },
  frame: {
    flex: 1,
    width: '100%',
    maxWidth: layout.maxContentWidth,
  },
});
