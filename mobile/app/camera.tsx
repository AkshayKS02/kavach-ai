import React, { useMemo, useRef, useState } from 'react';
import {
  Alert,
  Image,
  Linking,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as ImagePicker from 'expo-image-picker';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Svg, { Line, Rect, Text as SvgText } from 'react-native-svg';
import { AppContainer } from '@/components/AppContainer';
import { PrimaryButton } from '@/components/PrimaryButton';
import { QuadBlurOverlay } from '@/components/QuadBlurOverlay';
import { getDocShortLabel, getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, tabularNums, typography } from '@/constants/theme';
import { useApp } from '@/context/AppContext';
import {
  MOCK_LEGIBILITY_BLURRY,
  MOCK_LEGIBILITY_CLEAR,
} from '@/services/mockData';
import { getMockDocumentSheet } from '@/services/mockDocumentAssets';
import type { CapturedPage, DocType } from '@/types/api';

const MAX_PAGES = 3;

function buildInitialDemoPages(): CapturedPage[] {
  return [
    {
      id: 'demo-page-1',
      pageNumber: 1,
      uri: null,
      isDemoSheet: true,
      legibility: MOCK_LEGIBILITY_BLURRY,
    },
    {
      id: 'demo-page-2',
      pageNumber: 2,
      uri: null,
      isDemoSheet: true,
      legibility: MOCK_LEGIBILITY_CLEAR,
    },
  ];
}

export default function CameraScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const params = useLocalSearchParams<{ docType?: string }>();
  const { language, addMockScan } = useApp();
  const s = getStrings(language);

  const docType: DocType =
    params.docType === 'supplier_quote' ? 'supplier_quote' : 'shop_lease';

  const cameraRef = useRef<CameraView | null>(null);
  const [permission, requestPermission] = useCameraPermissions();
  const [flashEnabled, setFlashEnabled] = useState(false);
  const [cameraMode, setCameraMode] = useState(false);
  const [busy, setBusy] = useState(false);

  // Pre-seed demo pages matching Screen 2 so the legibility gate can be inspected immediately offline.
  const [pages, setPages] = useState<CapturedPage[]>(buildInitialDemoPages);
  const [selectedIndex, setSelectedIndex] = useState(0);

  const activePage = pages[selectedIndex] ?? null;
  const activeSheet = useMemo(
    () => getMockDocumentSheet(docType, activePage?.pageNumber ?? selectedIndex + 1),
    [docType, activePage?.pageNumber, selectedIndex]
  );

  const hasAnyBlurry = pages.some((p) => !p.legibility.is_legible);
  const activeIsBlurry = activePage ? !activePage.legibility.is_legible : false;

  const updateOrAddPage = (uri: string | null, isDemoSheet: boolean) => {
    setPages((prev) => {
      const nextPageNumber =
        selectedIndex < prev.length ? prev[selectedIndex].pageNumber : prev.length + 1;
      const nextPage: CapturedPage = {
        id: `page-${Date.now()}-${nextPageNumber}`,
        pageNumber: nextPageNumber,
        uri,
        isDemoSheet,
        legibility: MOCK_LEGIBILITY_CLEAR,
      };
      if (selectedIndex < prev.length) {
        const copy = [...prev];
        copy[selectedIndex] = nextPage;
        return copy;
      }
      return [...prev, nextPage];
    });
    setCameraMode(false);
  };

  const showPermissionDeniedAlert = () => {
    Alert.alert(s.cameraDeniedAlertTitle, s.cameraDeniedAlertBody, [
      { text: s.cancel, style: 'cancel' },
      {
        text: s.openSettings,
        onPress: () => {
          void Linking.openSettings();
        },
      },
    ]);
  };

  const handleCapture = async () => {
    if (!cameraRef.current) {
      Alert.alert(s.cameraErrorTitle, s.cameraErrorBody);
      return;
    }
    try {
      setBusy(true);
      const photo = await cameraRef.current.takePictureAsync({
        quality: 0.85,
        skipProcessing: false,
      });
      if (photo?.uri) {
        updateOrAddPage(photo.uri, false);
      } else {
        Alert.alert(s.cameraErrorTitle, s.cameraErrorBody);
      }
    } catch {
      Alert.alert(s.cameraErrorTitle, s.cameraErrorBody);
    } finally {
      setBusy(false);
    }
  };

  const handlePickFromGallery = async () => {
    try {
      const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) {
        Alert.alert(s.galleryErrorTitle, s.galleryErrorBody);
        return;
      }
      setBusy(true);
      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'],
        quality: 0.85,
        allowsMultipleSelection: false,
      });
      if (!result.canceled && result.assets[0]?.uri) {
        updateOrAddPage(result.assets[0].uri, false);
      }
    } catch {
      Alert.alert(s.galleryErrorTitle, s.galleryErrorBody);
    } finally {
      setBusy(false);
    }
  };

  const handleRetakePress = async () => {
    if (cameraMode) {
      await handleCapture();
      return;
    }
    if (Platform.OS === 'web') {
      // On web preview where native CameraView may be unavailable, toggle clear demo or pick file.
      await handlePickFromGallery();
      return;
    }
    if (!permission?.granted) {
      const res = await requestPermission();
      if (!res.granted) {
        showPermissionDeniedAlert();
        return;
      }
    }
    setCameraMode(true);
  };

  const handleAddPagePress = async () => {
    if (Platform.OS === 'web') {
      await handlePickFromGallery();
      return;
    }
    if (!permission?.granted) {
      const res = await requestPermission();
      if (!res.granted) {
        showPermissionDeniedAlert();
        return;
      }
    }
    setSelectedIndex(pages.length);
    setCameraMode(true);
  };

  const handleToggleMockLegibility = () => {
    if (!activePage) return;
    setPages((prev) =>
      prev.map((p, idx) =>
        idx === selectedIndex
          ? {
              ...p,
              legibility: p.legibility.is_legible
                ? MOCK_LEGIBILITY_BLURRY
                : MOCK_LEGIBILITY_CLEAR,
            }
          : p
      )
    );
  };

  const handleAnalyze = () => {
    if (pages.length === 0) return;
    const report = addMockScan(docType, pages);
    router.replace({ pathname: '/report/[id]', params: { id: report.id } });
  };

  const docShort = getDocShortLabel(docType, language);
  const totalLabel = Math.max(pages.length, selectedIndex + 1);
  const pillText = `${s.pageOf(
    activePage?.pageNumber ?? selectedIndex + 1,
    totalLabel
  )} · ${docShort}`;

  return (
    <AppContainer dark edges={['top']}>
      <View style={styles.root}>
        {/* Top Camera Overlay Bar */}
        <View style={styles.topBar}>
          <Pressable
            onPress={() => router.back()}
            accessibilityRole="button"
            accessibilityLabel={s.close}
            style={styles.overlayCircleBtn}
          >
            <MaterialIcons name="close" size={24} color={colors.onSurface} />
          </Pressable>

          <View style={styles.pagePill}>
            <Text style={[typography.labelMd, styles.pagePillText, tabularNums]}>
              {pillText}
            </Text>
          </View>

          <Pressable
            onPress={() => setFlashEnabled((v) => !v)}
            accessibilityRole="button"
            accessibilityLabel={s.toggleFlash}
            accessibilityState={{ selected: flashEnabled }}
            style={[
              styles.overlayCircleBtn,
              flashEnabled ? styles.flashActiveBtn : null,
            ]}
          >
            <MaterialIcons
              name={flashEnabled ? 'flash-on' : 'flash-off'}
              size={22}
              color={flashEnabled ? colors.onPrimary : colors.onSurface}
            />
          </Pressable>
        </View>

        {/* Main Viewfinder / Preview Area */}
        <View style={styles.main}>
          <View style={styles.viewfinder}>
            {cameraMode && permission?.granted ? (
              <CameraView
                ref={cameraRef}
                style={StyleSheet.absoluteFill}
                facing="back"
                enableTorch={flashEnabled}
              />
            ) : cameraMode && !permission?.granted ? (
              <View style={styles.permissionFallback}>
                <MaterialIcons name="no-photography" size={32} color={colors.onPrimary} />
                <Text style={[typography.titleMd, styles.permTitle]}>
                  {s.cameraPermissionTitle}
                </Text>
                <Text style={[typography.bodyMd, styles.permBody]}>
                  {s.cameraPermissionBody}
                </Text>
                <PrimaryButton label={s.grantPermission} onPress={requestPermission} />
              </View>
            ) : activePage?.uri ? (
              <Image
                source={{ uri: activePage.uri }}
                style={StyleSheet.absoluteFill}
                resizeMode="cover"
                accessibilityLabel={pillText}
              />
            ) : (
              <Svg
                width="100%"
                height="100%"
                viewBox="0 0 1000 1000"
                preserveAspectRatio="xMidYMid meet"
                style={StyleSheet.absoluteFill}
              >
                <Rect x={0} y={0} width={1000} height={1000} fill={colors.surface} />
                <Rect
                  x={42}
                  y={42}
                  width={916}
                  height={916}
                  rx={18}
                  fill={colors.surfaceContainer}
                  stroke={colors.outlineVariant}
                  strokeWidth={4}
                />
                <SvgText
                  x={76}
                  y={112}
                  fill={colors.primary}
                  fontSize={30}
                  fontWeight="700"
                >
                  {activeSheet.heading}
                </SvgText>
                <SvgText x={76} y={156} fill={colors.onSurfaceVariant} fontSize={22}>
                  {activeSheet.subHeading}
                </SvgText>
                <Line
                  x1={76}
                  y1={182}
                  x2={924}
                  y2={182}
                  stroke={colors.outlineVariant}
                  strokeWidth={3}
                />
                {activeSheet.lines.map((line, idx) => (
                  <SvgText
                    key={`${line.y}-${idx}`}
                    x={76}
                    y={line.y}
                    fill={line.muted ? colors.onSurfaceVariant : colors.onSurface}
                    fontSize={line.size ?? 24}
                    fontWeight={line.bold ? '700' : '400'}
                  >
                    {line.text}
                  </SvgText>
                ))}
              </Svg>
            )}

            <QuadBlurOverlay
              quadrant={
                !cameraMode && activePage && !activePage.legibility.is_legible
                  ? activePage.legibility.problem_quadrant
                  : null
              }
              blurLabel={s.blurryPill}
            />
          </View>

          {/* Inline Legibility Alert Banner */}
          {!cameraMode && activePage ? (
            activeIsBlurry ? (
              <View style={styles.warningBanner} accessibilityRole="alert">
                <MaterialIcons name="warning-amber" size={22} color={colors.warning} />
                <Text style={[typography.bodyMd, styles.warningBannerText]}>
                  {language === 'kn'
                    ? activePage.legibility.message_kn
                    : activePage.legibility.message_en}
                </Text>
              </View>
            ) : (
              <View style={styles.clearBanner}>
                <MaterialIcons name="check-circle-outline" size={22} color={colors.safe} />
                <Text style={[typography.bodyMd, styles.clearBannerText]}>
                  {s.clearStatusBanner}
                </Text>
              </View>
            )
          ) : null}

          {/* Mock Legibility Toggle for offline demo inspection (removed when live API wired in Task 5) */}
          {!cameraMode && activePage ? (
            <Pressable
              onPress={handleToggleMockLegibility}
              accessibilityRole="button"
              style={styles.demoToggleChip}
            >
              <MaterialIcons name="tune" size={16} color={colors.onPrimary} />
              <Text style={[typography.labelSm, styles.demoToggleText]}>
                {activeIsBlurry ? s.previewClearToggle : s.previewBlurToggle}
              </Text>
            </Pressable>
          ) : null}
        </View>

        {/* Bottom Drawer Controls & Multi-Page Thumbnail Strip */}
        <View
          style={[
            styles.drawer,
            { paddingBottom: Math.max(spacing.gutterLg, insets.bottom + spacing.gutterSm) },
          ]}
        >
          <View style={styles.stripRow}>
            <ScrollView
              horizontal
              showsHorizontalScrollIndicator={false}
              contentContainerStyle={styles.thumbStrip}
            >
              {pages.map((page, idx) => {
                const selected = idx === selectedIndex;
                const blurry = !page.legibility.is_legible;
                return (
                  <Pressable
                    key={page.id}
                    onPress={() => {
                      setSelectedIndex(idx);
                      setCameraMode(false);
                    }}
                    accessibilityRole="button"
                    accessibilityLabel={s.pageThumbA11y(page.pageNumber, blurry)}
                    style={[
                      styles.thumb,
                      blurry
                        ? styles.thumbWarning
                        : selected
                          ? styles.thumbSelected
                          : styles.thumbDefault,
                    ]}
                  >
                    {page.uri ? (
                      <Image
                        source={{ uri: page.uri }}
                        style={StyleSheet.absoluteFill}
                        resizeMode="cover"
                      />
                    ) : (
                      <View style={styles.thumbPlaceholder}>
                        <MaterialIcons
                          name="description"
                          size={20}
                          color={colors.onSurfaceVariant}
                        />
                      </View>
                    )}
                    <View
                      style={[
                        styles.thumbFooter,
                        { backgroundColor: blurry ? colors.warning : colors.primary },
                      ]}
                    >
                      <Text style={[typography.labelSm, styles.thumbNum, tabularNums]}>
                        {page.pageNumber}
                      </Text>
                    </View>
                  </Pressable>
                );
              })}

              {pages.length < MAX_PAGES ? (
                <Pressable
                  onPress={handleAddPagePress}
                  accessibilityRole="button"
                  accessibilityLabel={s.addPage}
                  style={styles.addThumb}
                >
                  <MaterialIcons name="add" size={20} color={colors.onSurfaceVariant} />
                  <Text style={[typography.labelSm, styles.addThumbNum, tabularNums]}>
                    {pages.length + 1}
                  </Text>
                </Pressable>
              ) : null}
            </ScrollView>

            {/* Primary forward action when legible; secondary "Scan Anyway" override when blurry */}
            {!hasAnyBlurry ? (
              <Pressable
                onPress={handleAnalyze}
                accessibilityRole="button"
                accessibilityLabel={s.analyzePages}
                style={({ pressed }) => [
                  styles.analyzePill,
                  pressed ? styles.analyzePillPressed : null,
                ]}
              >
                <Text style={[typography.labelMd, styles.analyzePillText]}>
                  {s.analyzePages}
                </Text>
              </Pressable>
            ) : (
              <Pressable
                onPress={handleAnalyze}
                accessibilityRole="button"
                accessibilityLabel={s.scanAnyway}
                style={({ pressed }) => [
                  styles.scanAnywayBtn,
                  pressed ? styles.scanAnywayPressed : null,
                ]}
              >
                <Text style={[typography.labelMd, styles.scanAnywayText]}>
                  {s.scanAnyway}
                </Text>
              </Pressable>
            )}
          </View>

          <View style={styles.actions}>
            <PrimaryButton
              label={
                cameraMode
                  ? s.capturePhoto
                  : activePage
                    ? s.retakePhoto
                    : s.capturePhoto
              }
              icon="photo-camera"
              loading={busy}
              onPress={handleRetakePress}
            />
            <PrimaryButton
              label={s.uploadGallery}
              icon="photo-library"
              variant="secondary"
              disabled={busy}
              onPress={handlePickFromGallery}
            />
          </View>
        </View>
      </View>
    </AppContainer>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    justifyContent: 'space-between',
    backgroundColor: colors.onSurface,
  },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterMd,
    paddingBottom: spacing.gutterSm,
  },
  overlayCircleBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radii.full,
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  flashActiveBtn: {
    backgroundColor: colors.primary,
    borderColor: colors.primary,
  },
  pagePill: {
    minHeight: 40,
    paddingHorizontal: spacing.gutterLg,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 1,
  },
  pagePillText: {
    color: colors.onSurface,
  },
  main: {
    flex: 1,
    paddingHorizontal: spacing.pageMargin,
    paddingVertical: spacing.gutterSm,
    justifyContent: 'center',
    gap: spacing.gutterMd,
  },
  viewfinder: {
    width: '100%',
    flex: 1,
    maxHeight: layout.cameraPreviewHeight,
    minHeight: 220,
    borderRadius: radii.lg,
    borderWidth: layout.borderWidth,
    borderColor: colors.outline,
    overflow: 'hidden',
    backgroundColor: colors.onSurface,
    position: 'relative',
  },
  permissionFallback: {
    flex: 1,
    padding: spacing.gutterLg,
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.gutterMd,
    backgroundColor: colors.onSurface,
  },
  permTitle: {
    color: colors.onPrimary,
    textAlign: 'center',
  },
  permBody: {
    color: colors.surfaceContainerLow,
    textAlign: 'center',
  },
  warningBanner: {
    width: '100%',
    borderRadius: radii.lg,
    backgroundColor: colors.warningContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.warning,
    padding: spacing.gutterMd,
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.gutterSm,
  },
  warningBannerText: {
    color: colors.onWarningContainer,
    flex: 1,
  },
  clearBanner: {
    width: '100%',
    borderRadius: radii.lg,
    backgroundColor: colors.safeContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.safe,
    padding: spacing.gutterMd,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
  },
  clearBannerText: {
    color: colors.onSafeContainer,
    flex: 1,
  },
  demoToggleChip: {
    alignSelf: 'center',
    minHeight: 36,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterXs,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
    borderRadius: radii.full,
    borderWidth: layout.borderWidth,
    borderColor: colors.outline,
  },
  demoToggleText: {
    color: colors.onPrimary,
  },
  drawer: {
    backgroundColor: colors.surfaceContainer,
    borderTopLeftRadius: radii.lg,
    borderTopRightRadius: radii.lg,
    borderTopWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterMd,
    gap: spacing.gutterMd,
  },
  stripRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  thumbStrip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
  },
  thumb: {
    width: 48,
    height: 56,
    borderRadius: radii.default,
    overflow: 'hidden',
    backgroundColor: colors.surface,
    position: 'relative',
  },
  thumbDefault: {
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
  },
  thumbSelected: {
    borderWidth: 2,
    borderColor: colors.primary,
  },
  thumbWarning: {
    borderWidth: 2,
    borderColor: colors.warning,
  },
  thumbPlaceholder: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'flex-start',
    paddingTop: 8,
  },
  thumbFooter: {
    position: 'absolute',
    bottom: 0,
    left: 0,
    right: 0,
    alignItems: 'center',
    paddingVertical: 1,
  },
  thumbNum: {
    color: colors.onPrimary,
  },
  addThumb: {
    width: 48,
    height: 56,
    borderRadius: radii.default,
    borderWidth: layout.borderWidth,
    borderStyle: 'dashed',
    borderColor: colors.outline,
    backgroundColor: colors.surface,
    alignItems: 'center',
    justifyContent: 'center',
  },
  addThumbNum: {
    color: colors.onSurfaceVariant,
  },
  analyzePill: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterMd,
    borderRadius: radii.md,
    backgroundColor: colors.primary,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  analyzePillPressed: {
    backgroundColor: colors.onPrimaryContainer,
  },
  analyzePillText: {
    color: colors.onPrimary,
  },
  scanAnywayBtn: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterMd,
    borderRadius: radii.md,
    backgroundColor: colors.surface,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  scanAnywayPressed: {
    backgroundColor: colors.primaryContainer,
  },
  scanAnywayText: {
    color: colors.primary,
  },
  actions: {
    gap: spacing.gutterSm,
  },
});
