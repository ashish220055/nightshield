import NetInfo from "@react-native-community/netinfo";
import { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { colors, radii, spacing } from "../theme/tokens";

export function OfflineBanner() {
  const [isOffline, setIsOffline] = useState(false);

  useEffect(() => {
    let active = true;
    void NetInfo.fetch()
      .then((state) => {
        if (active) {
          setIsOffline(state.isConnected === false);
        }
      })
      .catch(() => undefined);

    const unsubscribe = NetInfo.addEventListener((state) => {
      setIsOffline(state.isConnected === false);
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  if (!isOffline) return null;

  return (
    <View style={styles.banner} accessibilityRole="alert">
      <Text style={styles.title}>Offline — Network Disconnected</Text>
      <Text style={styles.body}>
        Check-ins, SOS, and live location uploads require internet access. Your active journey
        timers continue running on NightShield servers; if in danger, call 112 or 911 directly.
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    backgroundColor: "rgba(245, 158, 11, 0.16)",
    borderBottomColor: colors.warn,
    borderBottomWidth: 1,
    paddingHorizontal: spacing.md,
    paddingVertical: spacing.xs,
    borderRadius: radii.sm,
    marginHorizontal: spacing.md,
    marginTop: spacing.xs,
    gap: 2,
  },
  title: {
    color: colors.warn,
    fontSize: 13,
    fontWeight: "700",
  },
  body: {
    color: colors.textPrimary,
    fontSize: 12,
    lineHeight: 16,
  },
});
