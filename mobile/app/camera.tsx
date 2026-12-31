import React, { useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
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
import { colors, layout, radii, spacing, tabularNums } from '@/constants/theme';
import { useApp } from '@/context/AppContext';
import { useTypography } from '@/hooks/useTypography';
import { ApiError, apiClient, type UploadImageFile } from '@/services/api';
import { prepareImageForUpload } from '@/services/imagePrep';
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
      legibilityStatus: 'done',
      legibilityError: null,
    },
    {
      id: 'demo-page-2',
      pageNumber: 2,
      uri: null,
      isDemoSheet: true,
      legibility: MOCK_LEGIBILITY_CLEAR,
      legibilityStatus: 'done',
      legibilityError: null,
    },
  ];
}

export default function CameraScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const params = useLocalSearchParams<{ docType?: string }>();
  const {
    language,
    businessProfile,
    deviceId,
    deviceReady,
    deviceAuthExpired,
    deviceReconnecting,
    retryDeviceAuth,
    reconnectAsNewDevice,
    reportAuthExpired,
    isMockMode,
    addMockScan,
    upsertScanReport,
  } = useApp();
  const s = getStrings(language);
  const t = useTypography();

  const docType: DocType =
    params.docType === 'supplier_quote' ? 'supplier_quote' : 'shop_lease';

  const cameraRef = useRef<CameraView | null>(null);
  const legibilityTokensRef = useRef<Record<string, number>>({});
  const tokenCounterRef = useRef(0);
  const submittingRef = useRef(false);

  const [permission, requestPermission] = useCameraPermissions();
  const [flashEnabled, setFlashEnabled] = useState(false);
  const [cameraMode, setCameraMode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);

  // Only pre-seed demo pages when EXPO_PUBLIC_USE_MOCK=true.
  const [pages, setPages] = useState<CapturedPage[]>(() =>
    isMockMode ? buildInitialDemoPages() : []
  );
  const [selectedIndex, setSelectedIndex] = useState(0);

  const activePage = pages[selectedIndex] ?? null;
  const activeSheet = useMemo(
    () => getMockDocumentSheet(docType, activePage?.pageNumber ?? selectedIndex + 1),
    [docType, activePage?.pageNumber, selectedIndex]
  );

  const isCheckingAny = pages.some((p) => p.legibilityStatus === 'checking');
  const hasAnyError = pages.some((p) => p.legibilityStatus === 'error');
  const hasAnyBlurry = pages.some(
    (p) => p.legibilityStatus !== 'checking' && p.legibilityStatus !== 'error' && !p.legibility.is_legible
  );
  const activeIsChecking = activePage?.legibilityStatus === 'checking';
  const activeHasError = activePage?.legibilityStatus === 'error';
  const activeIsBlurry = activePage
    ? !activeIsChecking && !activeHasError && !activePage.legibility.is_legible
    : false;

  const canAnalyze = pages.length > 0 && !busy && !submitting && !isCheckingAny && !hasAnyError;

  const handleConfirmReconnect = () => {
    if (deviceReconnecting) return;
    Alert.alert(s.deviceAuthReconnectTitle, s.deviceAuthReconnectConfirmBody, [
      { text: s.cancel, style: 'cancel' },
      {
        text: s.deviceAuthReconnectConfirm,
        style: 'destructive',
        onPress: () => {
          void (async () => {
            const res = await reconnectAsNewDevice();
            if (res.ok) {
              setScanError(null);
            } else {
              setScanError(res.error ?? s.deviceAuthReconnectFailed);
            }
          })();
        },
      },
    ]);
  };

  const runLegibilityCheck = async (
    pageId: string,
    pageNumber: number,
    file: UploadImageFile
  ) => {
    const token = ++tokenCounterRef.current;
    legibilityTokensRef.current[pageId] = token;

    setPages((prev) =>
      prev.map((p) =>
        p.id === pageId
          ? { ...p, legibilityStatus: 'checking', legibilityError: null }
          : p
      )
    );

    try {
      if (!isMockMode && deviceAuthExpired) {
        throw new ApiError('HTTP_ERROR', s.deviceAuthExpiredBody, {
          status: 401,
          retryable: false,
        });
      }
      if (!isMockMode && (!deviceReady || !deviceId)) {
        const authResult = await retryDeviceAuth();
        if (!authResult.ok) {
          throw new Error(authResult.error ?? s.deviceAuthErrorBody);
        }
      }
      const result = await apiClient.checkLegibility(file, pageNumber);
      if (legibilityTokensRef.current[pageId] !== token) return;
      setPages((prev) =>
        prev.map((p) =>
          p.id === pageId
            ? {
                ...p,
                legibility: result,
                legibilityStatus: 'done',
                legibilityError: null,
              }
            : p
        )
      );
    } catch (err) {
      if (legibilityTokensRef.current[pageId] !== token) return;
      const message =
        err instanceof Error && err.message ? err.message : s.legibilityCheckFailed;
      if (err instanceof ApiError && err.status === 401) {
        reportAuthExpired(message);
      }
      setPages((prev) =>
        prev.map((p) =>
          p.id === pageId
            ? {
                ...p,
                legibilityStatus: 'error',
                legibilityError: message,
              }
            : p
        )
      );
    }
  };

  const addOrReplacePreparedPage = async (
    rawUri: string,
    knownSize?: { width?: number; height?: number },
    overrideTargetIndex?: number
  ) => {
    setScanError(null);
    const candidateIndex = overrideTargetIndex ?? selectedIndex;
    const targetIndex = candidateIndex < pages.length ? candidateIndex : pages.length;
    const nextPageNumber =
      targetIndex < pages.length ? pages[targetIndex].pageNumber : pages.length + 1;
    const pageId = `page-${Date.now()}-${nextPageNumber}`;

    // Client-side compression (max width 1600px, JPEG quality 0.85) before legibility/upload.
    const prepared = await prepareImageForUpload(rawUri, nextPageNumber, knownSize);

    const nextPage: CapturedPage = {
      id: pageId,
      pageNumber: nextPageNumber,
      uri: prepared.uri,
      isDemoSheet: false,
      width: prepared.width,
      height: prepared.height,
      mimeType: prepared.mimeType,
      fileName: prepared.fileName,
      legibility: MOCK_LEGIBILITY_CLEAR,
      legibilityStatus: isMockMode ? 'done' : 'checking',
      legibilityError: null,
    };

    setPages((prev) => {
      if (targetIndex < prev.length) {
        const copy = [...prev];
        copy[targetIndex] = nextPage;
        return copy;
      }
      return [...prev, nextPage];
    });
    setSelectedIndex(targetIndex);
    setCameraMode(false);

    if (!isMockMode) {
      await runLegibilityCheck(pageId, nextPageNumber, {
        uri: prepared.uri,
        name: prepared.fileName,
        type: prepared.mimeType,
      });
    }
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
        quality: 0.9,
        skipProcessing: false,
      });
      if (photo?.uri) {
        await addOrReplacePreparedPage(photo.uri, {
          width: photo.width,
          height: photo.height,
        });
      } else {
        Alert.alert(s.cameraErrorTitle, s.cameraErrorBody);
      }
    } catch {
      Alert.alert(s.cameraErrorTitle, s.cameraErrorBody);
    } finally {
      setBusy(false);
    }
  };

  const handlePickFromGallery = async (overrideTargetIndex?: number) => {
    try {
      const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!perm.granted) {
        Alert.alert(s.galleryErrorTitle, s.galleryErrorBody);
        return;
      }
      setBusy(true);
      const result = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ['images'],
        quality: 0.9,
        allowsMultipleSelection: false,
      });
      const asset = !result.canceled ? result.assets[0] : undefined;
      if (asset?.uri) {
        await addOrReplacePreparedPage(
          asset.uri,
          {
            width: asset.width,
            height: asset.height,
          },
          overrideTargetIndex
        );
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
      const nextIndex = pages.length;
      setSelectedIndex(nextIndex);
      await handlePickFromGallery(nextIndex);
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

  const handleRetryLegibility = () => {
    if (!activePage || !activePage.uri) return;
    void runLegibilityCheck(activePage.id, activePage.pageNumber, {
      uri: activePage.uri,
      name: activePage.fileName ?? `page-${activePage.pageNumber}.jpg`,
      type: activePage.mimeType ?? 'image/jpeg',
    });
  };

  const handleToggleMockLegibility = () => {
    if (!isMockMode || !activePage) return;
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

  const handleAnalyze = async () => {
    if (!canAnalyze || submittingRef.current) return;

    if (isMockMode) {
      submittingRef.current = true;
      try {
        const report = addMockScan(docType, pages);
        router.replace({ pathname: '/report/[id]', params: { id: report.id } });
      } finally {
        submittingRef.current = false;
      }
      return;
    }

    const files: UploadImageFile[] = pages
      .filter((page): page is CapturedPage & { uri: string } => Boolean(page.uri))
      .map((page) => ({
        uri: page.uri,
        name: page.fileName ?? `page-${page.pageNumber}.jpg`,
        type: page.mimeType ?? 'image/jpeg',
      }));

    if (files.length === 0) {
      setScanError(s.noPagesYet);
      return;
    }

    submittingRef.current = true;
    try {
      setSubmitting(true);
      setScanError(null);
      if (deviceAuthExpired) {
        setScanError(s.deviceAuthExpiredBody);
        return;
      }
      let effectiveDeviceId = deviceId ?? undefined;
      if (!deviceReady || !deviceId) {
        const authResult = await retryDeviceAuth();
        if (!authResult.ok) {
          setScanError(authResult.error ?? s.deviceAuthErrorBody);
          return;
        }
        effectiveDeviceId = authResult.deviceId ?? undefined;
      }
      const report = await apiClient.submitScan({
        files,
        deviceId: effectiveDeviceId,
        docType,
        businessProfile,
        language,
      });
      upsertScanReport(report);
      router.replace({ pathname: '/report/[id]', params: { id: report.id } });
    } catch (err) {
      const message =
        err instanceof Error && err.message ? err.message : s.scanFailedBody;
      if (err instanceof ApiError && err.status === 401) {
        reportAuthExpired(message);
      }
      setScanError(message);
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  const docShort = getDocShortLabel(docType, language);
  const totalLabel = Math.max(pages.length, selectedIndex + 1, 1);
  const pillText = `${s.pageOf(
    activePage?.pageNumber ?? selectedIndex + 1,
    totalLabel
  )} · ${docShort}`;

  const showLiveCamera =
    cameraMode || (!isMockMode && pages.length === 0 && Platform.OS !== 'web');

  return (
    <AppContainer dark edges={['top']}>
      <View style={styles.root}>
        {/* Top Camera Overlay Bar */}
        <View style={styles.topBar}>
          <Pressable
            onPress={() => router.back()}
            accessibilityRole="button"
            accessibilityLabel={s.close}
            disabled={submitting}
            style={styles.overlayCircleBtn}
          >
            <MaterialIcons name="close" size={24} color={colors.onSurface} />
          </Pressable>

          <View style={styles.pagePill}>
            <Text style={[t('labelMd'), styles.pagePillText, tabularNums]}>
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
            {showLiveCamera && permission?.granted ? (
              <CameraView
                ref={cameraRef}
                style={StyleSheet.absoluteFill}
                facing="back"
                enableTorch={flashEnabled}
              />
            ) : showLiveCamera && !permission?.granted ? (
              <View style={styles.permissionFallback}>
                <MaterialIcons name="no-photography" size={32} color={colors.onPrimary} />
                <Text style={[t('titleMd'), styles.permTitle]}>
                  {s.cameraPermissionTitle}
                </Text>
                <Text style={[t('bodyMd'), styles.permBody]}>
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
            ) : isMockMode ? (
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
            ) : (
              <View style={styles.permissionFallback}>
                <MaterialIcons name="document-scanner" size={36} color={colors.onPrimary} />
                <Text style={[t('bodyMd'), styles.permBody]}>
                  {s.noPagesYet}
                </Text>
              </View>
            )}

            <QuadBlurOverlay
              quadrant={
                !showLiveCamera && activePage && activeIsBlurry
                  ? activePage.legibility.problem_quadrant
                  : null
              }
              blurLabel={s.blurryPill}
            />
          </View>

          {/* Inline Scan Submission Error Banner (preserves captured photos for retry) */}
          {scanError ? (
            <View style={styles.errorBanner} accessibilityRole="alert">
              <MaterialIcons name="error-outline" size={22} color={colors.error} />
              <View style={styles.bannerTextWrap}>
                <Text style={[t('labelMd'), styles.errorBannerTitle]}>
                  {deviceAuthExpired ? s.deviceAuthErrorTitle : s.scanFailedTitle}
                </Text>
                <Text style={[t('bodyMd'), styles.errorBannerText]}>
                  {deviceAuthExpired ? s.deviceAuthExpiredBody : scanError}
                </Text>
                {deviceAuthExpired ? (
                  <Pressable
                    onPress={handleConfirmReconnect}
                    disabled={deviceReconnecting}
                    accessibilityRole="button"
                    accessibilityLabel={s.deviceAuthReconnectAction}
                    style={styles.inlineRetryBtn}
                  >
                    <Text style={[t('labelMd'), styles.inlineRetryText]}>
                      {deviceReconnecting ? s.deviceAuthReconnecting : s.deviceAuthReconnectAction}
                    </Text>
                  </Pressable>
                ) : null}
              </View>
            </View>
          ) : null}

          {/* Inline Legibility Status / Alert Banner */}
          {!showLiveCamera && activePage ? (
            activeIsChecking ? (
              <View style={styles.checkingBanner}>
                <ActivityIndicator size="small" color={colors.primary} />
                <Text style={[t('bodyMd'), styles.checkingBannerText]}>
                  {s.checkingLegibility}
                </Text>
              </View>
            ) : activeHasError ? (
              <View style={styles.errorBanner} accessibilityRole="alert">
                <MaterialIcons name="wifi-off" size={22} color={colors.error} />
                <View style={styles.bannerTextWrap}>
                  <Text style={[t('bodyMd'), styles.errorBannerText]}>
                    {deviceAuthExpired
                      ? s.deviceAuthExpiredBody
                      : activePage.legibilityError ?? s.legibilityCheckFailed}
                  </Text>
                  {deviceAuthExpired ? (
                    <Pressable
                      onPress={handleConfirmReconnect}
                      disabled={deviceReconnecting}
                      accessibilityRole="button"
                      accessibilityLabel={s.deviceAuthReconnectAction}
                      style={styles.inlineRetryBtn}
                    >
                      <Text style={[t('labelMd'), styles.inlineRetryText]}>
                        {deviceReconnecting ? s.deviceAuthReconnecting : s.deviceAuthReconnectAction}
                      </Text>
                    </Pressable>
                  ) : (
                    <Pressable
                      onPress={handleRetryLegibility}
                      accessibilityRole="button"
                      accessibilityLabel={s.retryCheck}
                      style={styles.inlineRetryBtn}
                    >
                      <Text style={[t('labelMd'), styles.inlineRetryText]}>
                        {s.retryCheck}
                      </Text>
                    </Pressable>
                  )}
                </View>
              </View>
            ) : activeIsBlurry ? (
              <View style={styles.warningBanner} accessibilityRole="alert">
                <MaterialIcons name="warning-amber" size={22} color={colors.warning} />
                <Text style={[t('bodyMd'), styles.warningBannerText]}>
                  {language === 'kn'
                    ? activePage.legibility.message_kn
                    : activePage.legibility.message_en}
                </Text>
              </View>
            ) : (
              <View style={styles.clearBanner}>
                <MaterialIcons name="check-circle-outline" size={22} color={colors.safe} />
                <Text style={[t('bodyMd'), styles.clearBannerText]}>
                  {language === 'kn'
                    ? activePage.legibility.message_kn
                    : activePage.legibility.message_en || s.clearStatusBanner}
                </Text>
              </View>
            )
          ) : null}

          {/* Mock Legibility Toggle strictly gated behind EXPO_PUBLIC_USE_MOCK=true */}
          {isMockMode && !showLiveCamera && activePage ? (
            <Pressable
              onPress={handleToggleMockLegibility}
              accessibilityRole="button"
              style={styles.demoToggleChip}
            >
              <MaterialIcons name="tune" size={16} color={colors.onPrimary} />
              <Text style={[t('labelSm'), styles.demoToggleText]}>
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
                const checking = page.legibilityStatus === 'checking';
                const errored = page.legibilityStatus === 'error';
                const blurry = !checking && !errored && !page.legibility.is_legible;
                return (
                  <Pressable
                    key={page.id}
                    onPress={() => {
                      setSelectedIndex(idx);
                      setCameraMode(false);
                    }}
                    disabled={submitting}
                    accessibilityRole="button"
                    accessibilityLabel={s.pageThumbA11y(page.pageNumber, blurry)}
                    style={[
                      styles.thumb,
                      errored
                        ? styles.thumbError
                        : blurry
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
                        {
                          backgroundColor: errored
                            ? colors.error
                            : blurry
                              ? colors.warning
                              : colors.primary,
                        },
                      ]}
                    >
                      <Text style={[t('labelSm'), styles.thumbNum, tabularNums]}>
                        {checking ? '…' : page.pageNumber}
                      </Text>
                    </View>
                  </Pressable>
                );
              })}

              {pages.length < MAX_PAGES ? (
                <Pressable
                  onPress={handleAddPagePress}
                  disabled={busy || submitting}
                  accessibilityRole="button"
                  accessibilityLabel={s.addPage}
                  style={styles.addThumb}
                >
                  <MaterialIcons name="add" size={20} color={colors.onSurfaceVariant} />
                  <Text style={[t('labelSm'), styles.addThumbNum, tabularNums]}>
                    {pages.length + 1}
                  </Text>
                </Pressable>
              ) : null}
            </ScrollView>

            {/* Primary forward action when legible; secondary "Scan Anyway" override when blurry */}
            {pages.length > 0 ? (
              !hasAnyBlurry ? (
                <Pressable
                  onPress={() => void handleAnalyze()}
                  disabled={!canAnalyze}
                  accessibilityRole="button"
                  accessibilityLabel={s.analyzePages}
                  accessibilityState={{ disabled: !canAnalyze, busy: submitting }}
                  style={({ pressed }) => [
                    styles.analyzePill,
                    !canAnalyze ? styles.disabledBtn : null,
                    pressed && canAnalyze ? styles.analyzePillPressed : null,
                  ]}
                >
                  {submitting ? (
                    <ActivityIndicator size="small" color={colors.onPrimary} />
                  ) : (
                    <Text style={[t('labelMd'), styles.analyzePillText]}>
                      {s.analyzePages}
                    </Text>
                  )}
                </Pressable>
              ) : (
                <Pressable
                  onPress={() => void handleAnalyze()}
                  disabled={!canAnalyze}
                  accessibilityRole="button"
                  accessibilityLabel={s.scanAnyway}
                  accessibilityState={{ disabled: !canAnalyze, busy: submitting }}
                  style={({ pressed }) => [
                    styles.scanAnywayBtn,
                    !canAnalyze ? styles.disabledBtn : null,
                    pressed && canAnalyze ? styles.scanAnywayPressed : null,
                  ]}
                >
                  {submitting ? (
                    <ActivityIndicator size="small" color={colors.primary} />
                  ) : (
                    <Text style={[t('labelMd'), styles.scanAnywayText]}>
                      {s.scanAnyway}
                    </Text>
                  )}
                </Pressable>
              )
            ) : null}
          </View>

          {submitting ? (
            <Text style={[t('labelMd'), styles.submittingLabel]}>
              {s.analyzingDocument}
            </Text>
          ) : null}

          <View style={styles.actions}>
            <PrimaryButton
              label={
                showLiveCamera
                  ? s.capturePhoto
                  : activePage
                    ? s.retakePhoto
                    : s.capturePhoto
              }
              icon="photo-camera"
              loading={busy}
              disabled={submitting}
              onPress={() => void handleRetakePress()}
            />
            <PrimaryButton
              label={s.uploadGallery}
              icon="photo-library"
              variant="secondary"
              disabled={busy || submitting}
              onPress={() => void handlePickFromGallery()}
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
  checkingBanner: {
    width: '100%',
    borderRadius: radii.lg,
    backgroundColor: colors.primaryContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.primary,
    padding: spacing.gutterMd,
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
  },
  checkingBannerText: {
    color: colors.onPrimaryContainer,
    flex: 1,
  },
  errorBanner: {
    width: '100%',
    borderRadius: radii.lg,
    backgroundColor: colors.errorContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.error,
    padding: spacing.gutterMd,
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.gutterSm,
  },
  bannerTextWrap: {
    flex: 1,
    gap: spacing.gutterXs,
  },
  errorBannerTitle: {
    color: colors.onErrorContainer,
  },
  errorBannerText: {
    color: colors.onErrorContainer,
  },
  inlineRetryBtn: {
    alignSelf: 'flex-start',
    minHeight: 36,
    paddingHorizontal: spacing.gutterMd,
    borderRadius: radii.full,
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.error,
    justifyContent: 'center',
    marginTop: spacing.gutterXs,
  },
  inlineRetryText: {
    color: colors.onErrorContainer,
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
  thumbError: {
    borderWidth: 2,
    borderColor: colors.error,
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
    minWidth: 120,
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
    minWidth: 112,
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
  disabledBtn: {
    opacity: 0.5,
  },
  submittingLabel: {
    color: colors.primary,
    textAlign: 'center',
  },
  actions: {
    gap: spacing.gutterSm,
  },
});
