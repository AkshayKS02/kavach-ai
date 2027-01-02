import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { AnnotatedDocumentPreview } from '@/components/AnnotatedDocumentPreview';
import { AppContainer } from '@/components/AppContainer';
import { AuthErrorCard } from '@/components/AuthErrorCard';
import { CostComparisonCard } from '@/components/CostComparisonCard';
import { FieldConfidenceCard } from '@/components/FieldConfidenceCard';
import { FindingCard } from '@/components/FindingCard';
import { KannadaAudioPlayer } from '@/components/KannadaAudioPlayer';
import { LanguageToggle } from '@/components/LanguageToggle';
import { PrimaryButton } from '@/components/PrimaryButton';
import { getStrings } from '@/constants/i18n';
import { colors, getTypographyStyle, layout, radii, spacing } from '@/constants/theme';
import { useApp } from '@/context/AppContext';
import { useKannadaAudio } from '@/hooks/useKannadaAudio';
import { createMediaRefreshGuard } from '@/utils/mediaRefresh';
import type { Finding, ReportFilterTab } from '@/types/api';

export default function ReportScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string }>();
  const scanId = typeof params.id === 'string' ? params.id : '';
  const {
    language,
    setLanguage,
    fontsLoaded,
    getScanById,
    fetchReportById,
    refreshReportMedia,
    deleteScan,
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
  const isLoading = Boolean(scanId && reportLoadingById[scanId]);
  const loadError = scanId ? reportErrorById[scanId] ?? null : null;

  const [filterTab, setFilterTab] = useState<ReportFilterTab>('all');
  const [refreshing, setRefreshing] = useState(false);
  const [mediaRefreshing, setMediaRefreshing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [failedImagePages, setFailedImagePages] = useState<Record<number, boolean>>({});
  const mediaGuardRef = useRef(createMediaRefreshGuard(1));
  const mediaRefreshInFlightRef = useRef(false);
  const deletedRef = useRef(false);

  // Reset per-report media refresh guards when switching to a different scan.
  useEffect(() => {
    mediaGuardRef.current.reset();
    mediaRefreshInFlightRef.current = false;
    deletedRef.current = false;
    setFailedImagePages({});
    setMediaRefreshing(false);
  }, [scanId]);

  // Fetch full report via GET /api/scans/{id} (Bearer auth) when missing (e.g., after reload or deep link).
  useEffect(() => {
    if (!scanId || report || isMockMode || deletedRef.current) return;
    void fetchReportById(scanId);
  }, [fetchReportById, isMockMode, report, scanId]);

  const availablePages = useMemo(() => {
    if (!report) return [1];
    const pages = new Set<number>();
    for (let page = 1; page <= report.image_urls.length; page += 1) {
      pages.add(page);
    }
    report.findings.forEach((f) => {
      if (f.page_number !== null) {
        pages.add(f.page_number);
      }
    });
    if (pages.size === 0) pages.add(1);
    return Array.from(pages).sort((a, b) => a - b);
  }, [report]);

  const [activePage, setActivePage] = useState<number>(availablePages[0] ?? 1);

  useEffect(() => {
    setActivePage(availablePages[0] ?? 1);
    setFilterTab('all');
  }, [report?.id]);

  const summaryText = report
    ? language === 'kn'
      ? report.audio_summary_text_kn
      : report.audio_summary_text_en
    : '';

  const triggerMediaRefresh = useCallback(
    async (slotKey: string, failedUrl: string, onExhausted?: () => void) => {
      if (!scanId) {
        onExhausted?.();
        return;
      }
      const guard = mediaGuardRef.current;
      if (
        !guard.canRefresh(slotKey, failedUrl, {
          isMockMode,
          authExpired: deviceAuthExpired,
          inFlight: mediaRefreshInFlightRef.current,
        })
      ) {
        onExhausted?.();
        return;
      }
      guard.markAttempt(slotKey, failedUrl);
      mediaRefreshInFlightRef.current = true;
      setMediaRefreshing(true);
      try {
        const result = await refreshReportMedia(scanId);
        if (result.authExpired || !result.ok) {
          onExhausted?.();
          return;
        }
        if (slotKey.startsWith('image:')) {
          const pageIdx = Number(slotKey.split(':')[1]) - 1;
          const nextUrl = result.report?.image_urls[pageIdx] ?? null;
          if (nextUrl && nextUrl !== failedUrl) {
            setFailedImagePages((prev) => ({ ...prev, [pageIdx + 1]: false }));
          } else {
            onExhausted?.();
          }
        }
      } finally {
        mediaRefreshInFlightRef.current = false;
        setMediaRefreshing(false);
      }
    },
    [deviceAuthExpired, isMockMode, refreshReportMedia, scanId]
  );

  const handleSummaryAudioError = useCallback(
    (failedUrl: string) => {
      void triggerMediaRefresh('summary-audio', failedUrl);
    },
    [triggerMediaRefresh]
  );

  const audio = useKannadaAudio({
    audioUrl: report?.audio_summary_url ?? null,
    speechText: summaryText,
    speechLanguage: language === 'kn' ? 'kn-IN' : 'en-IN',
    estimatedDurationSeconds: 42,
    onRemoteError: handleSummaryAudioError,
    awaitingUrlRefresh: mediaRefreshing,
  });

  const findingIndexMap = useMemo(() => {
    const map: Record<string, number> = {};
    if (!report) return map;
    let counter = 1;
    report.findings.forEach((f) => {
      if (f.bbox !== null) {
        map[f.id] = counter++;
      }
    });
    return map;
  }, [report]);

  const counts = useMemo(() => {
    if (!report) return { all: 0, traps: 0, missing: 0 };
    return {
      all: report.findings.length,
      traps: report.findings.filter((f) => f.category === 'walk_away_trap').length,
      missing: report.findings.filter((f) => f.category === 'missing_clause').length,
    };
  }, [report]);

  const filteredFindings = useMemo<Finding[]>(() => {
    if (!report) return [];
    if (filterTab === 'all') return report.findings;
    return report.findings.filter((f) => f.category === filterTab);
  }, [report, filterTab]);

  const handleRefresh = async () => {
    if (!scanId || isMockMode) return;
    setRefreshing(true);
    const refreshed = await fetchReportById(scanId, { force: true });
    if (refreshed) {
      mediaGuardRef.current.reset();
      setFailedImagePages({});
    }
    setRefreshing(false);
  };

  if (!report && isLoading) {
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

  if (!report) {
    return (
      <AppContainer>
        <View style={styles.notFoundWrap}>
          <Text style={[t('titleLg'), styles.notFoundTitle]}>{s.scanNotFound}</Text>
          <PrimaryButton
            label={s.returnHome}
            onPress={() => router.replace('/')}
          />
        </View>
      </AppContainer>
    );
  }

  const pageImageUri = report.image_urls[activePage - 1] ?? null;
  const headerTitle =
    report.doc_type === 'shop_lease' ? s.reportTitleLease : s.reportTitleQuote;

  const openFinding = (finding: Finding) => {
    audio.stop();
    router.push({
      pathname: '/clause/[scanId]/[findingId]',
      params: { scanId: report.id, findingId: finding.id },
    });
  };

  const tabs: Array<{ key: ReportFilterTab; label: string }> = [
    { key: 'all', label: s.filterAll(counts.all) },
    { key: 'walk_away_trap', label: s.filterTraps(counts.traps) },
    { key: 'missing_clause', label: s.filterMissing(counts.missing) },
  ];

  const audioSubtitle =
    audio.source === 'speech'
      ? s.audioFallbackSpeech
      : audio.source === 'simulated'
        ? s.audioPreviewMode
        : undefined;

  const handleDeletePress = () => {
    if (!report || deleting) return;
    Alert.alert(s.deleteReportConfirmTitle, s.deleteReportConfirmBody, [
      { text: s.cancel, style: 'cancel' },
      {
        text: s.deleteReportConfirmAction,
        style: 'destructive',
        onPress: () => {
          void (async () => {
            audio.stop();
            deletedRef.current = true;
            setDeleting(true);
            const result = await deleteScan(report.id);
            setDeleting(false);
            if (result.ok) {
              router.replace('/');
              return;
            }
            if (result.notFound) {
              Alert.alert(s.deleteReportFailedTitle, s.deleteReportNotFoundBody);
              router.replace('/');
              return;
            }
            deletedRef.current = false;
            if (result.authExpired) {
              return;
            }
            Alert.alert(s.deleteReportFailedTitle, s.deleteReportFailedBody);
          })();
        },
      },
    ]);
  };

  return (
    <AppContainer>
      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.content}
        stickyHeaderIndices={[1]}
        showsVerticalScrollIndicator={false}
        refreshControl={
          !isMockMode ? (
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => void handleRefresh()}
              tintColor={colors.primary}
              colors={[colors.primary]}
            />
          ) : undefined
        }
      >
        {/* 0: Top Bar */}
        <View style={styles.topBar}>
          <View style={styles.topLeft}>
            <Pressable
              onPress={() => router.back()}
              accessibilityRole="button"
              accessibilityLabel={s.back}
              style={styles.iconBtn}
            >
              <MaterialIcons name="arrow-back" size={24} color={colors.onSurface} />
            </Pressable>
            <Text style={[t('titleLg'), styles.headerTitle]} numberOfLines={1}>
              {headerTitle}
            </Text>
          </View>
          <LanguageToggle value={language} onChange={setLanguage} size="compact" />
        </View>

        {/* 1: Sticky Kannada Audio Summary Player */}
        <KannadaAudioPlayer
          label={s.listenInKannada}
          language={language}
          isPlaying={audio.isPlaying}
          progress={audio.progress}
          durationSeconds={audio.durationSeconds}
          currentSeconds={audio.currentSeconds}
          onToggle={audio.toggle}
          subtitle={audio.isPlaying || audio.didFallbackFromUrl ? audioSubtitle : undefined}
        />

        {/* 2: Main Report Body */}
        <View style={styles.body}>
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

          <AnnotatedDocumentPreview
            docType={report.doc_type}
            pageNumber={activePage}
            imageUri={pageImageUri}
            findings={report.findings}
            availablePages={availablePages}
            onChangePage={setActivePage}
            onSelectFinding={openFinding}
            language={language}
            findingIndexMap={findingIndexMap}
            allowMockSheetFallback={isMockMode}
            imageRefreshing={mediaRefreshing && Boolean(failedImagePages[activePage])}
            imageLoadFailed={Boolean(failedImagePages[activePage])}
            onImageError={(failedUri) => {
              setFailedImagePages((prev) => ({ ...prev, [activePage]: true }));
              void triggerMediaRefresh(`image:${activePage}`, failedUri);
            }}
          />

          <CostComparisonCard
            cost={report.cost_breakdown}
            docType={report.doc_type}
            language={language}
          />

          {report.field_confidences && report.field_confidences.length > 0 ? (
            <FieldConfidenceCard items={report.field_confidences} language={language} />
          ) : null}

          {/* Functional Filter Tabs: All / Walk-Away Traps / Missing Clauses */}
          <View style={styles.riskSection}>
            <View style={styles.tabTrack} accessibilityRole="tablist">
              {tabs.map((tab) => {
                const active = tab.key === filterTab;
                return (
                  <Pressable
                    key={tab.key}
                    onPress={() => setFilterTab(tab.key)}
                    accessibilityRole="tab"
                    accessibilityState={{ selected: active }}
                    style={[
                      styles.tabBtn,
                      active ? styles.tabActive : styles.tabInactive,
                    ]}
                  >
                    <Text
                      style={[
                        t('labelSm'),
                        styles.tabText,
                        { color: active ? colors.onPrimary : colors.onSurfaceVariant },
                      ]}
                    >
                      {tab.label}
                    </Text>
                  </Pressable>
                );
              })}
            </View>

            {filteredFindings.length > 0 ? (
              <View style={styles.findingsList}>
                {filteredFindings.map((finding) => (
                  <FindingCard
                    key={finding.id}
                    finding={finding}
                    language={language}
                    indexNumber={findingIndexMap[finding.id]}
                    onPress={() => openFinding(finding)}
                  />
                ))}
              </View>
            ) : (
              <View style={styles.emptyTabCard}>
                <Text style={[t('bodyMd'), styles.emptyTabText]}>
                  {s.noFindingsInTab}
                </Text>
              </View>
            )}
          </View>

          <PrimaryButton
            label={deleting ? s.deletingReport : s.deleteReportAction}
            icon="delete-outline"
            variant="ghost"
            disabled={deleting}
            onPress={handleDeletePress}
          />

          <Text style={[t('labelSm'), styles.disclaimer]}>
            {s.commercialFlagDisclaimer}
          </Text>
        </View>
      </ScrollView>
    </AppContainer>
  );
}

const styles = StyleSheet.create({
  scroll: {
    flex: 1,
  },
  content: {
    paddingBottom: spacing.section,
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterMd,
    paddingBottom: spacing.gutterSm,
    backgroundColor: colors.surface,
  },
  topLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
    flex: 1,
    minWidth: 0,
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
    flexShrink: 1,
  },
  body: {
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterLg,
    gap: spacing.gutterLg,
  },
  riskSection: {
    gap: spacing.gutterMd,
  },
  tabTrack: {
    flexDirection: 'row',
    gap: spacing.gutterXs,
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterXs,
  },
  tabBtn: {
    flex: 1,
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterSm,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.md,
    alignItems: 'center',
    justifyContent: 'center',
  },
  tabActive: {
    backgroundColor: colors.primary,
  },
  tabInactive: {
    backgroundColor: colors.surfaceContainer,
  },
  tabText: {
    textAlign: 'center',
  },
  findingsList: {
    gap: spacing.gutterMd,
  },
  emptyTabCard: {
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterLg,
    alignItems: 'center',
  },
  emptyTabText: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
  },
  disclaimer: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
    paddingHorizontal: spacing.gutterSm,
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
