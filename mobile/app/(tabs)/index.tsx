import React from 'react';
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
import { ProfilePickerModal } from '@/components/ProfilePickerModal';
import { ScanSummaryCard } from '@/components/ScanSummaryCard';
import { getStrings } from '@/constants/i18n';
import { colors, getTypographyStyle, layout, radii, spacing } from '@/constants/theme';
import { useApp } from '@/context/AppContext';

export default function HomeScreen() {
  const router = useRouter();
  const {
    language,
    setLanguage,
    businessProfile,
    setBusinessProfile,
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
    deleteDeviceData,
    refreshScans,
    getScanSummaries,
  } = useApp();

  const s = getStrings(language);
  const recentScans = getScanSummaries().slice(0, 5);
  const t = (token: Parameters<typeof getTypographyStyle>[0]) =>
    getTypographyStyle(token, language, fontsLoaded);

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
        {/* 1. Compact Top Bar */}
        <View style={styles.topBar}>
          <View style={styles.brandRow}>
            <View style={styles.shieldBadge}>
              <MaterialIcons name="shield" size={22} color={colors.onPrimary} />
            </View>
            <Text style={[t('headlineMd'), styles.brandText]}>
              {s.brandName}
            </Text>
          </View>

          <LanguageToggle value={language} onChange={setLanguage} size="home" />
        </View>

        {/* 2. Business Profile Selector (all 4 enums) */}
        <ProfilePickerModal
          value={businessProfile}
          onChange={setBusinessProfile}
          language={language}
          onDeleteAllData={() => deleteDeviceData({ purgeData: true })}
        />

        {/* 3. Primary Section: Check Before You Sign */}
        <View style={styles.section}>
          <Text style={[t('titleLg'), styles.sectionTitle]}>
            {s.checkBeforeSign}
          </Text>

          <View style={styles.cardStack}>
            <Pressable
              onPress={() =>
                router.push({ pathname: '/camera', params: { docType: 'shop_lease' } })
              }
              accessibilityRole="button"
              accessibilityLabel={s.shopLeaseTitle}
              style={({ pressed }) => [
                styles.actionCard,
                pressed ? styles.cardPressed : null,
              ]}
            >
              <View style={styles.iconTile}>
                <MaterialIcons name="storefront" size={26} color={colors.primary} />
              </View>
              <View style={styles.actionTextWrap}>
                <View style={styles.actionTitleRow}>
                  <Text style={[t('titleMd'), styles.cardTitle]}>
                    {s.shopLeaseTitle}
                  </Text>
                  <MaterialIcons name="chevron-right" size={22} color={colors.primary} />
                </View>
                <Text style={[t('bodyMd'), styles.cardSubtitle]}>
                  {s.shopLeaseSubtitle}
                </Text>
              </View>
            </Pressable>

            <Pressable
              onPress={() =>
                router.push({ pathname: '/camera', params: { docType: 'supplier_quote' } })
              }
              accessibilityRole="button"
              accessibilityLabel={s.supplierQuoteTitle}
              style={({ pressed }) => [
                styles.actionCard,
                pressed ? styles.cardPressed : null,
              ]}
            >
              <View style={styles.iconTile}>
                <MaterialIcons name="receipt-long" size={26} color={colors.primary} />
              </View>
              <View style={styles.actionTextWrap}>
                <View style={styles.actionTitleRow}>
                  <Text style={[t('titleMd'), styles.cardTitle]}>
                    {s.supplierQuoteTitle}
                  </Text>
                  <MaterialIcons name="chevron-right" size={22} color={colors.primary} />
                </View>
                <Text style={[t('bodyMd'), styles.cardSubtitle]}>
                  {s.supplierQuoteSubtitle}
                </Text>
              </View>
            </Pressable>
          </View>
        </View>

        {/* 4. Recent Scans */}
        <View style={styles.section}>
          <View style={styles.recentHeader}>
            <Text style={[t('titleLg'), styles.sectionTitle]}>
              {s.recentScans}
            </Text>
            {isMockMode ? (
              <View style={styles.offlineChip}>
                <MaterialIcons name="cloud-off" size={16} color={colors.onWarningContainer} />
                <Text style={[t('labelSm'), styles.offlineText]}>{s.offlineDemo}</Text>
              </View>
            ) : (
              <View style={styles.savedChip}>
                <MaterialIcons name="cloud-done" size={18} color={colors.onSurfaceVariant} />
                <Text style={[t('labelSm'), styles.savedText]}>{s.saved}</Text>
              </View>
            )}
          </View>

          {scansLoading && recentScans.length === 0 ? (
            <View style={styles.stateCard}>
              <ActivityIndicator size="small" color={colors.primary} />
              <Text style={[t('bodyMd'), styles.stateText]}>{s.loadingScans}</Text>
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
          ) : recentScans.length > 0 ? (
            <View style={styles.cardStack}>
              {recentScans.map((summary) => (
                <ScanSummaryCard
                  key={summary.id}
                  summary={summary}
                  language={language}
                  onPress={() =>
                    router.push({ pathname: '/report/[id]', params: { id: summary.id } })
                  }
                />
              ))}
            </View>
          ) : (
            <View style={styles.stateCard}>
              <Text style={[t('bodyMd'), styles.stateText]}>{s.emptyLiveScans}</Text>
            </View>
          )}
        </View>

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
    gap: spacing.section,
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterMd,
  },
  brandRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
  },
  shieldBadge: {
    width: 40,
    height: 40,
    borderRadius: radii.md,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandText: {
    color: colors.primary,
  },
  section: {
    gap: spacing.gutterMd,
  },
  sectionTitle: {
    color: colors.onSurface,
  },
  cardStack: {
    gap: spacing.gutterMd,
  },
  actionCard: {
    width: '100%',
    minHeight: 96,
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterLg,
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.gutterMd,
  },
  cardPressed: {
    borderColor: colors.primary,
  },
  iconTile: {
    width: 48,
    height: 48,
    borderRadius: radii.md,
    backgroundColor: colors.primaryContainer,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  actionTextWrap: {
    flex: 1,
    minWidth: 0,
    gap: spacing.gutterXs,
  },
  actionTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  cardTitle: {
    color: colors.onSurface,
    flexShrink: 1,
  },
  cardSubtitle: {
    color: colors.onSurfaceVariant,
  },
  recentHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  savedChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
  },
  savedText: {
    color: colors.onSurfaceVariant,
  },
  offlineChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
    paddingHorizontal: spacing.gutterSm,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    backgroundColor: colors.warningContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.warning,
  },
  offlineText: {
    color: colors.onWarningContainer,
  },
  stateCard: {
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    borderRadius: radii.lg,
    padding: spacing.gutterLg,
    alignItems: 'center',
    gap: spacing.gutterSm,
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
  disclaimer: {
    color: colors.onSurfaceVariant,
    textAlign: 'center',
    paddingHorizontal: spacing.gutterSm,
  },
});
