import React, { useEffect, useMemo, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { AnnotatedDocumentPreview } from '@/components/AnnotatedDocumentPreview';
import { AppContainer } from '@/components/AppContainer';
import { CostComparisonCard } from '@/components/CostComparisonCard';
import { FindingCard } from '@/components/FindingCard';
import { KannadaAudioPlayer } from '@/components/KannadaAudioPlayer';
import { LanguageToggle } from '@/components/LanguageToggle';
import { PrimaryButton } from '@/components/PrimaryButton';
import { getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, typography } from '@/constants/theme';
import { useApp } from '@/context/AppContext';
import { useKannadaAudio } from '@/hooks/useKannadaAudio';
import type { Finding, ReportFilterTab } from '@/types/api';

export default function ReportScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string }>();
  const { language, setLanguage, getScanById } = useApp();
  const s = getStrings(language);

  const report = params.id ? getScanById(params.id) : undefined;
  const [filterTab, setFilterTab] = useState<ReportFilterTab>('all');

  const availablePages = useMemo(() => {
    if (!report) return [1];
    const pages = new Set<number>();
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

  const audio = useKannadaAudio({
    audioUrl: report?.audio_summary_url ?? null,
    speechText: summaryText,
    speechLanguage: language === 'kn' ? 'kn-IN' : 'en-IN',
    estimatedDurationSeconds: 42,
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

  if (!report) {
    return (
      <AppContainer>
        <View style={styles.notFoundWrap}>
          <Text style={[typography.titleLg, styles.notFoundTitle]}>{s.scanNotFound}</Text>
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

  return (
    <AppContainer>
      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.content}
        stickyHeaderIndices={[1]}
        showsVerticalScrollIndicator={false}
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
            <Text style={[typography.titleLg, styles.headerTitle]} numberOfLines={1}>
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
          subtitle={audio.isPlaying ? audioSubtitle : undefined}
        />

        {/* 2: Main Report Body */}
        <View style={styles.body}>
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
          />

          <CostComparisonCard
            cost={report.cost_breakdown}
            docType={report.doc_type}
            language={language}
          />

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
                        typography.labelSm,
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
                <Text style={[typography.bodyMd, styles.emptyTabText]}>
                  {s.noFindingsInTab}
                </Text>
              </View>
            )}
          </View>

          <Text style={[typography.labelSm, styles.disclaimer]}>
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
    fontWeight: '400',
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
});
