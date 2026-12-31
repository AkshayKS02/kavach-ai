import React, { useMemo, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { AppContainer } from '@/components/AppContainer';
import { AuthErrorCard } from '@/components/AuthErrorCard';
import { LanguageToggle } from '@/components/LanguageToggle';
import { PrimaryButton } from '@/components/PrimaryButton';
import { ScanSummaryCard } from '@/components/ScanSummaryCard';
import { getStrings } from '@/constants/i18n';
import {
  colors,
  getTypographyStyle,
  layout,
  radii,
  spacing,
  tabularNums,
} from '@/constants/theme';
import { useApp } from '@/context/AppContext';
import type { HistoryDocFilter } from '@/types/api';

export default function HistoryScreen() {
  const router = useRouter();
  const {
    language,
    setLanguage,
    isMockMode,
    apiConfigured,
    fontsLoaded,
    scansLoading,
    scansRefreshing,
    scansError,
    deviceAuthError,
    deviceAuthExpired,
    deviceReconnecting,
    reconnectAsNewDevice,
    refreshScans,
    getScanSummaries,
  } = useApp();
  const [filter, setFilter] = useState<HistoryDocFilter>('all');

  const s = getStrings(language);
  const t = (token: Parameters<typeof getTypographyStyle>[0]) =>
    getTypographyStyle(token, language, fontsLoaded);
  const allSummaries = getScanSummaries();

  const filtered = useMemo(() => {
    if (filter === 'all') return allSummaries;
    return allSummaries.filter((item) => item.doc_type === filter);
  }, [allSummaries, filter]);

  const filters: Array<{ key: HistoryDocFilter; label: string }> = [
    { key: 'all', label: s.filterAllDocs },
    { key: 'shop_lease', label: s.filterLeaseDocs },
    { key: 'supplier_quote', label: s.filterQuoteDocs },
  ];

  return (
    <AppContainer>
      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.content}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl
            refreshing={scansRefreshing}
            onRefresh={() => void refreshScans({ isRefresh: true })}
            tintColor={colors.primary}
            colors={[colors.primary]}
          />
        }
      >
        <View style={styles.topBar}>
          <View style={styles.titleBlock}>
            <Text style={[t('titleLg'), styles.title]}>{s.historyTitle}</Text>
            <View style={styles.countPill}>
              <Text style={[t('labelSm'), styles.countText, tabularNums]}>
                {s.savedCount(allSummaries.length)}
              </Text>
            </View>
          </View>
          <LanguageToggle value={language} onChange={setLanguage} size="compact" />
        </View>

        {isMockMode ? (
          <View style={styles.offlineBanner}>
            <MaterialIcons name="cloud-off" size={16} color={colors.onWarningContainer} />
            <Text style={[t('labelSm'), styles.offlineBannerText]}>{s.offlineDemo}</Text>
          </View>
        ) : null}

        <View style={styles.filterRow} accessibilityRole="tablist">
          {filters.map((item) => {
            const active = item.key === filter;
            return (
              <Pressable
                key={item.key}
                onPress={() => setFilter(item.key)}
                accessibilityRole="tab"
                accessibilityState={{ selected: active }}
                style={[
                  styles.filterPill,
                  active ? styles.filterActive : styles.filterInactive,
                ]}
              >
                <Text
                  style={[
                    t('labelMd'),
                    { color: active ? colors.onPrimary : colors.onSurfaceVariant },
                  ]}
                >
                  {item.label}
                </Text>
              </Pressable>
            );
          })}
        </View>

        {scansLoading && allSummaries.length === 0 ? (
          <View style={styles.emptyCard}>
            <ActivityIndicator size="small" color={colors.primary} />
            <Text style={[t('bodyMd'), styles.emptyText]}>{s.loadingScans}</Text>
          </View>
        ) : scansError || deviceAuthExpired || deviceAuthError ? (
          <AuthErrorCard
            apiConfigured={apiConfigured}
            deviceAuthError={deviceAuthError}
            deviceAuthExpired={deviceAuthExpired}
            deviceReconnecting={deviceReconnecting}
            fallbackTitle={s.scansLoadError}
            fallbackMessage={scansError ?? s.scansLoadError}
            language={language}
            fontsLoaded={fontsLoaded}
            onRetry={() => void refreshScans({ isRefresh: false })}
            onReconnectConfirm={() => void reconnectAsNewDevice()}
          />
        ) : filtered.length > 0 ? (
          <View style={styles.list}>
            {filtered.map((summary) => (
              <ScanSummaryCard
                key={summary.id}
                summary={summary}
                language={language}
                showDocType
                onPress={() =>
                  router.push({ pathname: '/report/[id]', params: { id: summary.id } })
                }
              />
            ))}
          </View>
        ) : (
          <View style={styles.emptyCard}>
            <Text style={[t('bodyMd'), styles.emptyText]}>
              {allSummaries.length === 0 ? s.emptyLiveScans : s.emptyHistory}
            </Text>
            <PrimaryButton
              label={s.startFirstScan}
              icon="document-scanner"
              onPress={() =>
                router.push({ pathname: '/camera', params: { docType: 'shop_lease' } })
              }
            />
          </View>
        )}

        <Text style={[t('labelSm'), styles.disclaimer]}>
          {s.commercialFlagDisclaimer}
        </Text>
      </ScrollView>
    </AppContainer>
  );
}

const styles = StyleSheet.create({
  scroll: {
    flex: 1,
  },
  content: {
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterLg,
    paddingBottom: layout.bottomNavClearance,
    gap: spacing.gutterLg,
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  titleBlock: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
    flexShrink: 1,
  },
  title: {
    color: colors.onSurface,
  },
  countPill: {
    paddingHorizontal: spacing.gutterSm,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    backgroundColor: colors.primaryContainer,
  },
  countText: {
    color: colors.onPrimaryContainer,
  },
  offlineBanner: {
    alignSelf: 'flex-start',
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    backgroundColor: colors.warningContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.warning,
  },
  offlineBannerText: {
    color: colors.onWarningContainer,
  },
  filterRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterSm,
  },
  filterPill: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterLg,
    borderRadius: radii.full,
    borderWidth: layout.borderWidth,
    alignItems: 'center',
    justifyContent: 'center',
  },
  filterActive: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  filterInactive: {
    backgroundColor: colors.surfaceContainer,
    borderColor: colors.outlineVariant,
  },
  list: {
    gap: spacing.gutterMd,
  },
  emptyCard: {
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterLg,
    alignItems: 'center',
    gap: spacing.gutterMd,
  },
  emptyText: {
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
  disclaimer: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
    paddingHorizontal: spacing.gutterSm,
  },
});
