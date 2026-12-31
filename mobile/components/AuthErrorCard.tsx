import React from 'react';
import { Alert, StyleSheet, Text, View } from 'react-native';
import { PrimaryButton } from '@/components/PrimaryButton';
import { getStrings } from '@/constants/i18n';
import { colors, getTypographyStyle, layout, radii, spacing } from '@/constants/theme';
import type { Language } from '@/types/api';

interface AuthErrorCardProps {
  apiConfigured: boolean;
  deviceAuthError: string | null;
  deviceAuthExpired: boolean;
  deviceReconnecting: boolean;
  fallbackTitle: string;
  fallbackMessage: string;
  language: Language;
  fontsLoaded: boolean;
  onRetry: () => void;
  onReconnectConfirm: () => void;
}

export function AuthErrorCard({
  apiConfigured,
  deviceAuthError,
  deviceAuthExpired,
  deviceReconnecting,
  fallbackTitle,
  fallbackMessage,
  language,
  fontsLoaded,
  onRetry,
  onReconnectConfirm,
}: AuthErrorCardProps) {
  const s = getStrings(language);
  const t = (token: Parameters<typeof getTypographyStyle>[0]) =>
    getTypographyStyle(token, language, fontsLoaded);

  const showNotConfigured = !apiConfigured;
  const showExpiredAuth = apiConfigured && deviceAuthExpired;
  const showInitAuthError = apiConfigured && !deviceAuthExpired && Boolean(deviceAuthError);

  const title = showNotConfigured
    ? s.apiNotConfiguredTitle
    : showExpiredAuth || showInitAuthError
      ? s.deviceAuthErrorTitle
      : fallbackTitle;

  const body = showNotConfigured
    ? s.apiNotConfiguredBody
    : showExpiredAuth
      ? deviceAuthError
        ? `${s.deviceAuthExpiredBody}\n${deviceAuthError}`
        : s.deviceAuthExpiredBody
      : showInitAuthError
        ? deviceAuthError!
        : fallbackMessage;

  const handlePressReconnect = () => {
    if (deviceReconnecting) return;
    Alert.alert(s.deviceAuthReconnectTitle, s.deviceAuthReconnectConfirmBody, [
      { text: s.cancel, style: 'cancel' },
      {
        text: s.deviceAuthReconnectConfirm,
        style: 'destructive',
        onPress: onReconnectConfirm,
      },
    ]);
  };

  return (
    <View style={styles.errorCard} accessibilityRole="alert">
      <Text style={[t('titleMd'), styles.errorTitle]}>{title}</Text>
      <Text style={[t('bodyMd'), styles.errorText]}>{body}</Text>
      {showNotConfigured ? null : showExpiredAuth ? (
        <PrimaryButton
          label={deviceReconnecting ? s.deviceAuthReconnecting : s.deviceAuthReconnectAction}
          icon="refresh"
          variant="secondary"
          loading={deviceReconnecting}
          disabled={deviceReconnecting}
          onPress={handlePressReconnect}
        />
      ) : (
        <PrimaryButton
          label={s.retry}
          icon="refresh"
          variant="secondary"
          onPress={onRetry}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  errorCard: {
    backgroundColor: colors.errorContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.error,
    borderRadius: radii.lg,
    padding: spacing.gutterLg,
    gap: spacing.gutterSm,
  },
  errorTitle: {
    color: colors.onErrorContainer,
  },
  errorText: {
    color: colors.onErrorContainer,
  },
});
