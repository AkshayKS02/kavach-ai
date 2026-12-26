import React from 'react';
import { Tabs, useRouter } from 'expo-router';
import { BottomNavBar } from '@/components/BottomNavBar';
import { useApp } from '@/context/AppContext';

export default function TabsLayout() {
  const router = useRouter();
  const { language } = useApp();

  return (
    <Tabs
      screenOptions={{ headerShown: false }}
      tabBar={({ state, navigateToTab }) => {
        const routeName = state.routes[state.index]?.name === 'history' ? 'history' : 'index';
        const homeRoute = state.routes.find((r) => r.name === 'index');
        const historyRoute = state.routes.find((r) => r.name === 'history');
        return (
          <BottomNavBar
            activeTab={routeName}
            language={language}
            onSelectHome={() => {
              if (homeRoute) navigateToTab(homeRoute.key);
            }}
            onSelectHistory={() => {
              if (historyRoute) navigateToTab(historyRoute.key);
            }}
            onSelectScan={() =>
              router.push({ pathname: '/camera', params: { docType: 'shop_lease' } })
            }
          />
        );
      }}
    >
      <Tabs.Screen name="index" />
      <Tabs.Screen name="history" />
    </Tabs>
  );
}
