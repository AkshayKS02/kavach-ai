import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Linking,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import * as Clipboard from 'expo-clipboard';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { AppContainer } from '@/components/AppContainer';
import { AuthErrorCard } from '@/components/AuthErrorCard';
import { PrimaryButton } from '@/components/PrimaryButton';
import { StatusBadge } from '@/components/StatusBadge';
import { getStrings } from '@/constants/i18n';
import { colors, getTypographyStyle, layout, radii, spacing } from '@/constants/theme';
import { useApp } from '@/context/AppContext';
import { useKannadaAudio } from '@/hooks/useKannadaAudio';
import { buildWhatsAppUrl } from '@/utils/format';
import { createMediaRefreshGuard } from '@/utils/mediaRefresh';

export default function ClauseDetailScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const params = useLocalSearchParams<{ scanId?: string; findingId?: string }>();
  const scanId = typeof params.scanId === 'string' ? params.scanId : '';
  const {
    language,
    fontsLoaded,
    getScanById,
    fetchReportById,
    refreshReportMedia,
    reportLoadingById,
    reportErrorById,
    deviceAuthError,
    deviceAuthExpired,
    deviceReconnecting,
    reconnectAsNewDevice,
    isMockMode,
    apiConfigured,
  } = useApp();
  const s = getStrings(language);
  const t = (token: Parameters<typeof getTypographyStyle>[0]) =>
    getTypographyStyle(token, language, fontsLoaded);

  const report = scanId ? getScanById(scanId) : undefined;
  const isLoadingReport = Boolean(scanId && reportLoadingById[scanId]);
  const loadError = scanId ? reportErrorById[scanId] ?? null : null;
  const finding = report?.findings.find((item) => item.id === params.findingId);

  // Support deep links straight to a clause before the report is cached.
  useEffect(() => {
    if (!scanId || report || isMockMode) return;
    void fetchReportById(scanId);
  }, [fetchReportById, isMockMode, report, scanId]);

  const defaultOffer = finding
    ? language === 'kn'
      ? finding.counter_offer_kn
      : finding.counter_offer_en
    : '';

  const [draftMessage, setDraftMessage] = useState(defaultOffer);
  const [isDirty, setIsDirty] = useState(false);
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const prevFindingIdRef = useRef<string | undefined>(finding?.id);
  const audioGuardRef = useRef(createMediaRefreshGuard(1));
  const [audioRefreshing, setAudioRefreshing] = useState(false);

  useEffect(() => {
    audioGuardRef.current.reset();
    setAudioRefreshing(false);
  }, [scanId, finding?.id]);

  useEffect(() => {
    if (prevFindingIdRef.current !== finding?.id) {
      prevFindingIdRef.current = finding?.id;
      setDraftMessage(defaultOffer);
      setIsDirty(false);
      return;
    }
    // Preserve user counter-offer edits when toggling EN/KN.
    if (!isDirty) {
      setDraftMessage(defaultOffer);
    }
  }, [defaultOffer, finding?.id, isDirty]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) {
        clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const handleFindingAudioError = useCallback(
    (failedUrl: string) => {
      if (!scanId || !finding?.id) return;
      const slotKey = `finding-audio:${finding.id}`;
      if (
        !audioGuardRef.current.canRefresh(slotKey, failedUrl, {
          isMockMode,
          authExpired: deviceAuthExpired,
          inFlight: audioRefreshing,
        })
      ) {
        return;
      }
      audioGuardRef.current.markAttempt(slotKey, failedUrl);
      setAudioRefreshing(true);
      void refreshReportMedia(scanId).finally(() => {
        setAudioRefreshing(false);
      });
    },
    [audioRefreshing, deviceAuthExpired, finding?.id, isMockMode, refreshReportMedia, scanId]
  );

  const audio = useKannadaAudio({
    audioUrl: finding?.audio_url ?? null,
    speechText: finding?.explanation_kn ?? '',
    speechLanguage: 'kn-IN',
    estimatedDurationSeconds: 18,
    onRemoteError: handleFindingAudioError,
    awaitingUrlRefresh: audioRefreshing,
  });

  if (!report && isLoadingReport) {
    return (
      <AppContainer>
        <View style={styles.notFoundWrap}>
          <ActivityIndicator size="large" color={colors.primary} />
          <Text style={[t('bodyMd'), styles.stateText]}>{s.loadingReport}</Text>
        </View>
      </AppContainer>
    );
  }

  if (!report && (loadError || deviceAuthExpired)) {
    return (
      <AppContainer>
        <View style={styles.notFoundWrap}>
          <AuthErrorCard
            apiConfigured={apiConfigured}
            deviceAuthError={deviceAuthError}
            deviceAuthExpired={deviceAuthExpired}
            deviceReconnecting={deviceReconnecting}
            fallbackTitle={s.reportLoadError}
            fallbackMessage={loadError ?? s.reportLoadError}
            language={language}
            fontsLoaded={fontsLoaded}
            onRetry={() => {
              if (scanId) {
                void fetchReportById(scanId, { force: true });
              }
            }}
            onReconnectConfirm={() => {
              void (async () => {
                const res = await reconnectAsNewDevice();
                if (res.ok) {
                  router.replace('/');
                }
              })();
            }}
          />
          <PrimaryButton
            label={s.returnHome}
            variant="secondary"
            onPress={() => router.replace('/')}
          />
        </View>
      </AppContainer>
    );
  }

  if (!report || !finding) {
    return (
      <AppContainer>
        <View style={styles.notFoundWrap}>
          <Text style={[t('titleLg'), styles.notFoundTitle]}>{s.findingNotFound}</Text>
          <PrimaryButton label={s.returnHome} onPress={() => router.replace('/')} />
        </View>
      </AppContainer>
    );
  }

  const title = language === 'kn' ? finding.title_kn : finding.title_en;
  const explanation = language === 'kn' ? finding.explanation_kn : finding.explanation_en;
  const trimmedQuote = finding.verbatim_quote?.trim() ?? '';
  const sectionOneHeading =
    finding.page_number !== null
      ? finding.is_omission
        ? s.relatedClauseMissing(finding.page_number)
        : s.foundOnPage(finding.page_number)
      : finding.is_omission
        ? s.termMissingNoPage
        : s.detectedFindingNoPage;

  const handleWhatsApp = async () => {
    const url = buildWhatsAppUrl(draftMessage || defaultOffer);
    try {
      const supported = await Linking.canOpenURL(url);
      if (supported) {
        await Linking.openURL(url);
      } else {
        Alert.alert(s.whatsAppErrorTitle, s.whatsAppErrorBody);
      }
    } catch {
      Alert.alert(s.whatsAppErrorTitle, s.whatsAppErrorBody);
    }
  };

  const handleCopy = async () => {
    await Clipboard.setStringAsync(draftMessage || defaultOffer);
    setCopied(true);
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    copyTimerRef.current = setTimeout(() => setCopied(false), 2000);
  };

  return (
    <AppContainer>
      {/* Top Bar */}
      <View style={styles.topBar}>
        <Pressable
          onPress={() => {
            audio.stop();
            router.back();
          }}
          accessibilityRole="button"
          accessibilityLabel={s.back}
          style={styles.iconBtn}
        >
          <MaterialIcons name="arrow-back" size={24} color={colors.onSurface} />
        </Pressable>
        <Text style={[t('titleLg'), styles.headerTitle]} numberOfLines={2}>
          {title}
        </Text>
      </View>

      <ScrollView
        style={styles.scroll}
        contentContainerStyle={[
          styles.content,
          { paddingBottom: layout.detailFooterClearance + insets.bottom },
        ]}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        {/* Section 1: Source Clause (Dynamic heading for omission vs detected clause) */}
        {deviceAuthExpired ? (
          <AuthErrorCard
            apiConfigured={apiConfigured}
            deviceAuthError={deviceAuthError}
            deviceAuthExpired={deviceAuthExpired}
            deviceReconnecting={deviceReconnecting}
            fallbackTitle={s.reportLoadError}
            fallbackMessage={deviceAuthError ?? s.reportLoadError}
            language={language}
            fontsLoaded={fontsLoaded}
            onRetry={() => {
              if (scanId) {
                void fetchReportById(scanId, { force: true });
              }
            }}
            onReconnectConfirm={() => {
              void (async () => {
                const res = await reconnectAsNewDevice();
                if (res.ok) {
                  router.replace('/');
                }
              })();
            }}
          />
        ) : null}

        <View style={styles.card}>
          <View style={styles.cardHeaderRow}>
            <Text style={[t('titleMd'), styles.cardHeading]}>
              {sectionOneHeading}
            </Text>
            <StatusBadge variant="verified" label={s.ruleEngineVerified} />
          </View>

          <View style={styles.quoteBox}>
            {trimmedQuote.length > 0 ? (
              <Text style={[t('bodyMd'), styles.quoteText]}>
                <Text style={styles.quoteHighlight}>{trimmedQuote}</Text>
              </Text>
            ) : (
              <Text style={[t('bodyMd'), styles.noQuoteText]}>
                {s.noAnchorQuote}
              </Text>
            )}
          </View>

          {finding.is_handwritten_override ||
          finding.needs_human_review ||
          finding.confidence_level === 'low' ? (
            <View style={styles.metaBadgesRow}>
              {finding.is_handwritten_override ? (
                <StatusBadge variant="warning" label={s.handwrittenOverrideBadge} />
              ) : null}
              {finding.needs_human_review ? (
                <StatusBadge variant="warning" label={s.caReviewBadge} />
              ) : null}
              {finding.confidence_level === 'low' ? (
                <StatusBadge variant="warning" label={s.confidenceLowBadge} />
              ) : null}
            </View>
          ) : null}

          {finding.statutory_ref ? (
            <View style={styles.statutoryRow}>
              <MaterialIcons name="gavel" size={16} color={colors.onWarningContainer} />
              <Text style={[t('labelSm'), styles.statutoryText]}>
                {`${s.statutoryRefLabel}: ${finding.statutory_ref}`}
              </Text>
            </View>
          ) : null}
        </View>

        {/* Section 2: Plain Explanation + Kannada Audio Button */}
        <View style={styles.card}>
          <Text style={[t('titleMd'), styles.cardHeading]}>
            {s.plainExplanation}
          </Text>
          <Text style={[t('bodyMd'), styles.explanationText]}>
            {explanation}
          </Text>
          <PrimaryButton
            label={
              audio.isPlaying
                ? s.pauseKannadaExplanation
                : s.playKannadaExplanation
            }
            icon={audio.isPlaying ? 'pause' : 'volume-up'}
            onPress={audio.toggle}
          />
          {audio.didFallbackFromUrl ? (
            <Text style={[t('labelSm'), styles.audioFallbackNote]}>
              {s.audioFallbackSpeech}
            </Text>
          ) : null}
        </View>

        {/* Section 3: Editable Polite Counter-Offer */}
        <View style={styles.card}>
          <View style={styles.cardHeaderRow}>
            <Text style={[t('titleMd'), styles.cardHeading]}>
              {s.politeCounterOffer}
            </Text>
            {isDirty || draftMessage !== defaultOffer ? (
              <Pressable
                onPress={() => {
                  setDraftMessage(defaultOffer);
                  setIsDirty(false);
                }}
                accessibilityRole="button"
                accessibilityLabel={s.resetDraft}
                style={styles.resetBtn}
              >
                <Text style={[t('labelSm'), styles.resetText]}>
                  {s.resetDraft}
                </Text>
              </Pressable>
            ) : (
              <Text style={[t('labelSm'), styles.hintText]}>
                {s.tapToEdit}
              </Text>
            )}
          </View>

          <TextInput
            value={draftMessage}
            onChangeText={(text) => {
              setDraftMessage(text);
              setIsDirty(true);
            }}
            multiline
            numberOfLines={5}
            textAlignVertical="top"
            accessibilityLabel={s.politeCounterOffer}
            style={[t('bodyMd'), styles.textArea]}
          />
        </View>

        <Text style={[t('labelSm'), styles.disclaimer]}>
          {s.commercialFlagDisclaimer}
        </Text>
      </ScrollView>

      {/* Fixed Bottom Sticky Footer */}
      <View
        style={[
          styles.footer,
          { paddingBottom: Math.max(spacing.gutterMd, insets.bottom) },
        ]}
      >
        <View style={styles.footerInner}>
          <PrimaryButton
            label={s.sendWhatsApp}
            icon="chat"
            variant="whatsapp"
            onPress={() => void handleWhatsApp()}
          />
          <PrimaryButton
            label={copied ? s.messageCopied : s.copyMessage}
            icon={copied ? 'check' : 'content-copy'}
            variant="ghost"
            onPress={() => void handleCopy()}
          />
        </View>
      </View>
    </AppContainer>
  );
}

const styles = StyleSheet.create({
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterMd,
    paddingBottom: spacing.gutterSm,
    backgroundColor: colors.surface,
    borderBottomWidth: layout.borderWidth,
    borderBottomColor: colors.outlineVariant,
  },
  iconBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radii.full,
    alignItems: 'center',
    justifyContent: 'center',
    marginLeft: -spacing.gutterSm,
  },
  headerTitle: {
    color: colors.onSurface,
    flex: 1,
  },
  scroll: {
    flex: 1,
  },
  content: {
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterLg,
    gap: spacing.gutterLg,
  },
  card: {
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterLg,
    gap: spacing.gutterMd,
  },
  cardHeaderRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  cardHeading: {
    color: colors.onSurface,
    flexShrink: 1,
  },
  quoteBox: {
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.md,
    padding: spacing.gutterMd,
  },
  quoteText: {
    color: colors.onWarningContainer,
  },
  quoteHighlight: {
    backgroundColor: colors.warningContainer,
    color: colors.onWarningContainer,
  },
  noQuoteText: {
    color: colors.onSurfaceVariant,
  },
  metaBadgesRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterSm,
  },
  statutoryRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.gutterSm,
    backgroundColor: colors.warningContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.warning,
    borderRadius: radii.md,
    padding: spacing.gutterSm,
  },
  statutoryText: {
    color: colors.onWarningContainer,
    flex: 1,
  },
  explanationText: {
    color: colors.onSurfaceVariant,
  },
  audioFallbackNote: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
  },
  hintText: {
    color: colors.onSurfaceVariant,
  },
  resetBtn: {
    minHeight: 32,
    paddingHorizontal: spacing.gutterSm,
    justifyContent: 'center',
  },
  resetText: {
    color: colors.primary,
  },
  textArea: {
    minHeight: 120,
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.md,
    padding: spacing.gutterMd,
    color: colors.onSurface,
  },
  disclaimer: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
  },
  footer: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    alignItems: 'center',
    backgroundColor: colors.surfaceContainer,
    borderTopWidth: layout.borderWidth,
    borderTopColor: colors.outlineVariant,
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterMd,
  },
  footerInner: {
    width: '100%',
    maxWidth: layout.maxContentWidth,
    gap: spacing.gutterXs,
  },
  notFoundWrap: {
    flex: 1,
    padding: spacing.pageMargin,
    justifyContent: 'center',
    gap: spacing.gutterLg,
  },
  notFoundTitle: {
    color: colors.onSurface,
    textAlign: 'center',
  },
  stateText: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
  },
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
