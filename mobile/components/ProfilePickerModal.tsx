import React, { useState } from 'react';
import { Alert, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { PROFILE_OPTIONS, getProfileLabel, getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing } from '@/constants/theme';
import { useTypography } from '@/hooks/useTypography';
import type { BusinessProfile, Language } from '@/types/api';

interface ProfilePickerModalProps {
  value: BusinessProfile;
  onChange: (profile: BusinessProfile) => void;
  language: Language;
  onDeleteAllData?: () => Promise<{
    ok: boolean;
    deviceRevoked: boolean;
    deletedScans: number;
    failedScans: number;
    status?: 'revoked' | 'revoked_partial_cleanup';
    authExpired: boolean;
  }>;
}

export function ProfilePickerModal({
  value,
  onChange,
  language,
  onDeleteAllData,
}: ProfilePickerModalProps) {
  const [visible, setVisible] = useState(false);
  const [deletingAll, setDeletingAll] = useState(false);
  const s = getStrings(language);
  const t = useTypography();
  const activeLabel = getProfileLabel(value, language);

  const handleDeleteAllPress = () => {
    if (!onDeleteAllData || deletingAll) return;
    Alert.alert(s.deleteAllStep1Title, s.deleteAllStep1Body, [
      { text: s.cancel, style: 'cancel' },
      {
        text: s.deleteAllStep1Continue,
        style: 'destructive',
        onPress: () => {
          Alert.alert(s.deleteAllStep2Title, s.deleteAllStep2Body, [
            { text: s.cancel, style: 'cancel' },
            {
              text: s.deleteAllStep2Confirm,
              style: 'destructive',
              onPress: () => {
                void (async () => {
                  setDeletingAll(true);
                  const res = await onDeleteAllData();
                  setDeletingAll(false);
                  if (res.deviceRevoked) {
                    setVisible(false);
                    if (res.status === 'revoked_partial_cleanup' || res.failedScans > 0) {
                      Alert.alert(
                        s.deleteAllPartialTitle,
                        s.deleteAllPartialBody(res.deletedScans, res.failedScans)
                      );
                    } else {
                      Alert.alert(
                        s.deleteAllSuccessTitle,
                        s.deleteAllSuccessBody(res.deletedScans)
                      );
                    }
                    return;
                  }
                  if (res.authExpired) {
                    setVisible(false);
                    return;
                  }
                  Alert.alert(s.deleteAllFailedTitle, s.deleteAllFailedBody);
                })();
              },
            },
          ]);
        },
      },
    ]);
  };

  return (
    <>
      <Pressable
        onPress={() => setVisible(true)}
        accessibilityRole="button"
        accessibilityLabel={`${s.profilePrefix}: ${activeLabel}`}
        style={({ pressed }) => [
          styles.trigger,
          pressed ? styles.triggerPressed : null,
        ]}
      >
        <View style={styles.triggerLeft}>
          <MaterialIcons name="verified-user" size={20} color={colors.primary} />
          <Text
            style={[t('labelMd'), styles.triggerText]}
            numberOfLines={1}
          >
            {`${s.profilePrefix}: ${activeLabel}`}
          </Text>
        </View>
        <MaterialIcons name="keyboard-arrow-down" size={20} color={colors.onSurfaceVariant} />
      </Pressable>

      <Modal
        visible={visible}
        transparent
        animationType="fade"
        onRequestClose={() => setVisible(false)}
      >
        <Pressable style={styles.backdrop} onPress={() => setVisible(false)}>
          <Pressable style={styles.sheet} onPress={(e) => e.stopPropagation()}>
            <View style={styles.sheetHeader}>
              <View style={styles.sheetHeaderText}>
                <Text style={[t('titleLg'), styles.sheetTitle]}>
                  {s.profileSheetTitle}
                </Text>
                <Text style={[t('labelMd'), styles.sheetSubtitle]}>
                  {s.profileSheetSubtitle}
                </Text>
              </View>
              <Pressable
                onPress={() => setVisible(false)}
                accessibilityRole="button"
                accessibilityLabel={s.close}
                style={styles.closeBtn}
              >
                <MaterialIcons name="close" size={22} color={colors.onSurface} />
              </Pressable>
            </View>

            <ScrollView style={styles.optionsList} contentContainerStyle={styles.optionsContent}>
              {PROFILE_OPTIONS.map((option) => {
                const selected = option.value === value;
                return (
                  <Pressable
                    key={option.value}
                    onPress={() => {
                      onChange(option.value);
                      setVisible(false);
                    }}
                    accessibilityRole="radio"
                    accessibilityState={{ checked: selected }}
                    style={({ pressed }) => [
                      styles.optionRow,
                      selected
                        ? styles.optionSelected
                        : pressed
                          ? styles.optionPressed
                          : styles.optionDefault,
                    ]}
                  >
                    <View style={styles.optionTextWrap}>
                      <Text
                        style={[
                          t('titleMd'),
                          {
                            color: selected
                              ? colors.onPrimaryContainer
                              : colors.onSurface,
                          },
                        ]}
                      >
                        {language === 'kn' ? option.labelKn : option.labelEn}
                      </Text>
                      <Text
                        style={[
                          t('labelSm'),
                          {
                            color: selected
                              ? colors.onPrimaryContainer
                              : colors.onSurfaceVariant,
                          },
                        ]}
                      >
                        {language === 'kn' ? option.helperKn : option.helperEn}
                      </Text>
                    </View>
                    {selected ? (
                      <MaterialIcons
                        name="check"
                        size={20}
                        color={colors.onPrimaryContainer}
                      />
                    ) : null}
                  </Pressable>
                );
              })}
            </ScrollView>

            {onDeleteAllData ? (
              <View style={styles.privacySection}>
                <Text style={[t('labelSm'), styles.privacyTitle]}>
                  {s.dataPrivacySectionTitle}
                </Text>
                <Pressable
                  onPress={handleDeleteAllPress}
                  disabled={deletingAll}
                  accessibilityRole="button"
                  accessibilityLabel={s.deleteAllDataAction}
                  style={({ pressed }) => [
                    styles.deleteAllBtn,
                    pressed ? styles.deleteAllBtnPressed : null,
                  ]}
                >
                  <MaterialIcons name="delete-forever" size={20} color={colors.onErrorContainer} />
                  <Text style={[t('labelMd'), styles.deleteAllText]}>
                    {deletingAll ? s.deletingAllData : s.deleteAllDataAction}
                  </Text>
                </Pressable>
              </View>
            ) : null}
          </Pressable>
        </Pressable>
      </Modal>
    </>
  );
}

const styles = StyleSheet.create({
  trigger: {
    width: '100%',
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterLg,
    paddingVertical: spacing.gutterSm,
    borderRadius: radii.full,
    backgroundColor: colors.surfaceContainer,
    borderWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  triggerPressed: {
    borderColor: colors.primary,
  },
  triggerLeft: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.gutterSm,
    flex: 1,
    minWidth: 0,
  },
  triggerText: {
    color: colors.onSurface,
    flexShrink: 1,
  },
  backdrop: {
    flex: 1,
    backgroundColor: colors.modalScrim,
    justifyContent: 'flex-end',
    alignItems: 'center',
  },
  sheet: {
    width: '100%',
    maxWidth: layout.maxContentWidth,
    maxHeight: '80%',
    backgroundColor: colors.surfaceContainer,
    borderTopLeftRadius: radii.lg,
    borderTopRightRadius: radii.lg,
    borderTopWidth: layout.borderWidth,
    borderLeftWidth: layout.borderWidth,
    borderRightWidth: layout.borderWidth,
    borderColor: colors.outlineVariant,
    paddingHorizontal: spacing.pageMargin,
    paddingTop: spacing.gutterLg,
    paddingBottom: spacing.section,
    gap: spacing.gutterMd,
  },
  sheetHeader: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  sheetHeaderText: {
    flex: 1,
    gap: spacing.gutterXs,
  },
  sheetTitle: {
    color: colors.onSurface,
  },
  sheetSubtitle: {
    color: colors.onSurfaceVariant,
  },
  closeBtn: {
    width: layout.minTouchTarget,
    height: layout.minTouchTarget,
    borderRadius: radii.full,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: -spacing.gutterXs,
    marginRight: -spacing.gutterSm,
  },
  optionsList: {
    flexGrow: 0,
  },
  optionsContent: {
    gap: spacing.gutterSm,
  },
  optionRow: {
    minHeight: layout.minTouchTarget,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterMd,
    borderRadius: radii.md,
    borderWidth: layout.borderWidth,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: spacing.gutterSm,
  },
  optionDefault: {
    backgroundColor: colors.surfaceContainer,
    borderColor: colors.outlineVariant,
  },
  optionPressed: {
    backgroundColor: colors.surfaceContainerLow,
    borderColor: colors.outlineVariant,
  },
  optionSelected: {
    backgroundColor: colors.primaryContainer,
    borderColor: colors.primary,
  },
  optionTextWrap: {
    flex: 1,
    gap: spacing.gutterXs,
  },
  privacySection: {
    borderTopWidth: layout.borderWidth,
    borderTopColor: colors.outlineVariant,
    paddingTop: spacing.gutterMd,
    gap: spacing.gutterSm,
  },
  privacyTitle: {
    color: colors.onSurfaceVariant,
  },
  deleteAllBtn: {
    minHeight: layout.minTouchTarget,
    borderRadius: radii.md,
    borderWidth: layout.borderWidth,
    borderColor: colors.error,
    backgroundColor: colors.errorContainer,
    paddingHorizontal: spacing.gutterMd,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.gutterSm,
  },
  deleteAllBtnPressed: {
    opacity: 0.88,
  },
  deleteAllText: {
    color: colors.onErrorContainer,
    flexShrink: 1,
  },
});
