import React, { useEffect, useState } from 'react';
import { Inter_500Medium } from '@expo-google-fonts/inter/500Medium';
import { Inter_600SemiBold } from '@expo-google-fonts/inter/600SemiBold';
import { Inter_700Bold } from '@expo-google-fonts/inter/700Bold';
import { NotoSansKannada_400Regular } from '@expo-google-fonts/noto-sans-kannada/400Regular';
import { NotoSansKannada_500Medium } from '@expo-google-fonts/noto-sans-kannada/500Medium';
import { NotoSansKannada_600SemiBold } from '@expo-google-fonts/noto-sans-kannada/600SemiBold';
import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { colors } from '@/constants/theme';
import { AppProvider } from '@/context/AppContext';

const FONT_LOAD_TIMEOUT_MS = 3000;

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    Inter_500Medium,
    Inter_600SemiBold,
    Inter_700Bold,
    NotoSansKannada_400Regular,
    NotoSansKannada_500Medium,
    NotoSansKannada_600SemiBold,
  });
  const [timedOut, setTimedOut] = useState(false);

  // Never block startup indefinitely on web/offline/tests if font loading stalls.
  useEffect(() => {
    if (fontsLoaded || fontError) return;
    const timer = setTimeout(() => setTimedOut(true), FONT_LOAD_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [fontsLoaded, fontError]);

  const ready = fontsLoaded || Boolean(fontError) || timedOut;
  if (!ready) {
    return null;
  }

  return (
    <SafeAreaProvider>
      <AppProvider fontsLoaded={fontsLoaded && !fontError}>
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
