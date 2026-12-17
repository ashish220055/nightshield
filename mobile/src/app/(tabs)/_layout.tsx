import { ActivityIndicator, type ColorValue, StyleSheet, Text, View } from "react-native";
import { Redirect, Tabs } from "expo-router";
import { OfflineBanner } from "../../components/OfflineBanner";
import { useAuth } from "../../context/AuthContext";
import { colors } from "../../theme/tokens";

type TabKind = "active" | "journeys" | "contacts" | "account";

function TabIcon({
  kind,
  color,
  focused,
}: {
  kind: TabKind;
  color: ColorValue;
  focused: boolean;
}) {
  if (kind === "active") {
    return (
      <View style={[styles.iconRing, { borderColor: color }]}>
        <View
          style={[
            styles.iconDot,
            { backgroundColor: color, opacity: focused ? 1 : 0.65 },
          ]}
        />
      </View>
    );
  }
  if (kind === "journeys") {
    return (
      <View style={styles.iconStack}>
        <View style={[styles.iconBar, { backgroundColor: color, width: 14 }]} />
        <View style={[styles.iconBar, { backgroundColor: color, width: 10 }]} />
        <View style={[styles.iconBar, { backgroundColor: color, width: 14 }]} />
      </View>
    );
  }
  if (kind === "contacts") {
    return (
      <View style={styles.personWrap}>
        <View style={[styles.personHead, { borderColor: color }]} />
        <View style={[styles.personShoulders, { borderColor: color }]} />
      </View>
    );
  }
  return (
    <View style={[styles.iconSquare, { borderColor: color }]}>
      <View style={[styles.iconInnerBar, { backgroundColor: color }]} />
    </View>
  );
}

export default function TabsLayout() {
  const { session, isLoading } = useAuth();

  if (isLoading) {
    return (
      <View style={styles.loadingScreen}>
        <ActivityIndicator size="large" color={colors.accent} />
        <Text style={styles.loadingText}>Restoring encrypted session...</Text>
      </View>
    );
  }

  if (!session) {
    return <Redirect href="/sign-in" />;
  }

  return (
    <View style={styles.shell}>
      <OfflineBanner />
      <Tabs
        screenOptions={{
          headerStyle: { backgroundColor: colors.bgPrimary },
          headerTintColor: colors.textPrimary,
          tabBarStyle: {
            backgroundColor: colors.bgSurface,
            borderTopColor: colors.border,
          },
          tabBarActiveTintColor: colors.accent,
          tabBarInactiveTintColor: colors.textSecondary,
        }}
      >
        <Tabs.Screen
          name="index"
          options={{
            title: "Active",
            tabBarIcon: ({ color, focused }) => (
              <TabIcon kind="active" color={color} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="journeys"
          options={{
            title: "Journeys",
            tabBarIcon: ({ color, focused }) => (
              <TabIcon kind="journeys" color={color} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="contacts"
          options={{
            title: "Contacts",
            tabBarIcon: ({ color, focused }) => (
              <TabIcon kind="contacts" color={color} focused={focused} />
            ),
          }}
        />
        <Tabs.Screen
          name="account"
          options={{
            title: "Account",
            tabBarIcon: ({ color, focused }) => (
              <TabIcon kind="account" color={color} focused={focused} />
            ),
          }}
        />
      </Tabs>
    </View>
  );
}

const styles = StyleSheet.create({
  shell: {
    flex: 1,
    backgroundColor: colors.bgPrimary,
  },
  loadingScreen: {
    flex: 1,
    backgroundColor: colors.bgPrimary,
    alignItems: "center",
    justifyContent: "center",
    gap: 12,
  },
  loadingText: {
    color: colors.textSecondary,
    fontSize: 14,
  },
  iconRing: {
    width: 18,
    height: 18,
    borderRadius: 9,
    borderWidth: 2,
    alignItems: "center",
    justifyContent: "center",
  },
  iconDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  iconStack: {
    gap: 3,
    alignItems: "flex-start",
    justifyContent: "center",
  },
  iconBar: {
    height: 2.5,
    borderRadius: 2,
  },
  personWrap: {
    alignItems: "center",
    justifyContent: "center",
    gap: 2,
  },
  personHead: {
    width: 7,
    height: 7,
    borderRadius: 3.5,
    borderWidth: 1.8,
  },
  personShoulders: {
    width: 13,
    height: 6,
    borderTopLeftRadius: 6,
    borderTopRightRadius: 6,
    borderWidth: 1.8,
    borderBottomWidth: 0,
  },
  iconSquare: {
    width: 16,
    height: 16,
    borderRadius: 4,
    borderWidth: 2,
    alignItems: "center",
    justifyContent: "center",
  },
  iconInnerBar: {
    width: 6,
    height: 6,
    borderRadius: 2,
  },
});
