import React from 'react';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { colors } from '@/constants/theme';
import { AppProvider } from '@/context/AppContext';

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <AppProvider>
        <StatusBar style="dark" />
        <Stack
          screenOptions={{
            headerShown: false,
            contentStyle: { backgroundColor: colors.surface },
          }}
        >
          <Stack.Screen name="(tabs)" />
          <Stack.Screen
            name="camera"
            options={{
              presentation: 'fullScreenModal',
              contentStyle: { backgroundColor: colors.onSurface },
            }}
          />
          <Stack.Screen name="report/[id]" />
          <Stack.Screen name="clause/[scanId]/[findingId]" />
        </Stack>
      </AppProvider>
    </SafeAreaProvider>
  );
}
