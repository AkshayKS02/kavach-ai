import { useCallback } from 'react';
import { getTypographyStyle } from '@/constants/theme';
import { useApp } from '@/context/AppContext';

type TypographyToken = Parameters<typeof getTypographyStyle>[0];

/** Returns language- and font-aware text styles using bundled Inter / Noto Sans Kannada fonts. */
export function useTypography() {
  const { language, fontsLoaded } = useApp();
  return useCallback(
    (token: TypographyToken) => getTypographyStyle(token, language, fontsLoaded),
    [fontsLoaded, language]
  );
}
