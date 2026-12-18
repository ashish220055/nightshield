import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig } from "vitest/config";

export default defineConfig({
  define: {
    global: "globalThis",
  },
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["shield-icon.svg"],
      manifest: {
        name: "NightShield — Personal Safety & Journey Monitor",
        short_name: "NightShield",
        description:
          "Privacy-first solo journey check-in and trusted-contact safety escalation PWA.",
        theme_color: "#0b1120",
        background_color: "#0b1120",
        display: "standalone",
        start_url: "/",
        icons: [
          {
            src: "shield-icon.svg",
            sizes: "any",
            type: "image/svg+xml",
            purpose: "any maskable",
          },
        ],
      },
    }),
  ],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./tests/setup.ts",
    env: {
      VITE_API_BASE_URL: "",
      VITE_AUTH_MODE: "mock",
      VITE_AWS_REGION: "ap-southeast-2",
      VITE_COGNITO_USER_POOL_ID: "",
      VITE_COGNITO_CLIENT_ID: "",
    },
  },
});
