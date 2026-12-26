import React, { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { MaterialIcons } from '@expo/vector-icons';
import { PROFILE_OPTIONS, getProfileLabel, getStrings } from '@/constants/i18n';
import { colors, layout, radii, spacing, typography } from '@/constants/theme';
import type { BusinessProfile, Language } from '@/types/api';

interface ProfilePickerModalProps {
  value: BusinessProfile;
  onChange: (profile: BusinessProfile) => void;
  language: Language;
}

export function ProfilePickerModal({
  value,
  onChange,
  language,
}: ProfilePickerModalProps) {
  const [visible, setVisible] = useState(false);
  const s = getStrings(language);
  const activeLabel = getProfileLabel(value, language);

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
            style={[typography.labelMd, styles.triggerText]}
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
                <Text style={[typography.titleLg, styles.sheetTitle]}>
                  {s.profileSheetTitle}
                </Text>
                <Text style={[typography.labelMd, styles.sheetSubtitle]}>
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
                          typography.titleMd,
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
                          typography.labelSm,
                          styles.optionHelper,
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
  optionHelper: {
    fontWeight: '400',
  },
});
