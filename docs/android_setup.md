# NightShield — Android Build, Firebase FCM, AWS SNS & Device Verification Guide

NightShield's Android application lives in `mobile/` (Expo SDK 58, React Native, TypeScript, Expo Router) and connects to the **same AWS serverless backend** (`infra/template.yaml`) and **Cognito User Pool** as the Web PWA (`frontend/`).

---

## 1. Runtime Capability Matrix (Expo Go vs EAS Development Build)

| Feature | Expo Go (Android) | EAS Android Development / Preview Build |
| --- | --- | --- |
| Cognito / Mock Auth + `SecureStore` | Supported | Supported |
| Active Journey, Check-In countdown, Contacts OTP, SOS modal | Supported | Supported |
| Web ↔ Android journey state sync | Supported | Supported |
| Temporary Share Links + native Android Share Sheet | Supported | Supported |
| Local check-in fallback reminders (`expo-notifications`) | Supported | Supported |
| Foreground single-point & in-app location sharing | Supported | Supported |
| Remote **FCM Push Notifications** via AWS SNS | **Skipped cleanly** (removed from Expo Go in SDK 53+) | **Full support** (requires `google-services.json` + SNS Platform App) |
| **Background Foreground-Service Location** (`expo-task-manager`) | **Falls back to foreground-only** | **Full support** |

---

## 2. Local Development Workflow (Expo Go + Wireless or USB ADB)

### Prerequisites
- Node.js 22+ and npm (`mobile/`)
- Android SDK Platform Tools (`adb`) installed at `%LOCALAPPDATA%\Android\Sdk\platform-tools`
- Physical Android device with **Developer options → USB debugging** (or **Wireless debugging**) enabled

### Run Locally Against `local_dev_server.py`
1. Copy `mobile/.env.example` to `mobile/.env` if connecting to deployed AWS resources; otherwise the default local values apply:
   - `EXPO_PUBLIC_API_BASE_URL=http://127.0.0.1:8000`
   - `EXPO_PUBLIC_PUBLIC_WEB_URL=http://127.0.0.1:5173`
   - `EXPO_PUBLIC_AUTH_MODE=mock`
2. Forward local ports over ADB so the Android device can reach your PC's `127.0.0.1` ports:
   ```powershell
   adb reverse tcp:8000 tcp:8000
   adb reverse tcp:8081 tcp:8081
   ```
3. Start the Python local API server in `backend/`:
   ```powershell
   .\.venv\Scripts\python.exe -m src.shared.local_dev_server
   ```
4. Start Expo Metro in `mobile/`:
   ```powershell
   npx expo start -c --localhost --port 8081
   ```
   Open `exp://127.0.0.1:8081` in **Expo Go** on your phone.

---

## 3. Firebase Cloud Messaging (FCM v1) + AWS SNS Platform Application Setup

Remote push notifications (`CHECKIN_REMINDER`, `JOURNEY_OVERDUE`, `ESCALATION_STARTED`) are delivered from backend Lambda processors through **AWS SNS Mobile Push** (`SnsMobilePushAdapter`) to Android FCM.

### Step A — Create Firebase Project & Download `google-services.json`
1. Open the [Firebase Console](https://console.firebase.google.com/) and create or select a project.
2. Register an **Android app** with package name **`com.nightshield.app`** (matching `mobile/app.config.ts`).
3. Download `google-services.json` and save it at:
   ```text
   mobile/google-services.json
   ```
   *(Already gitignored via `mobile/.gitignore`; never commit Firebase credentials to Git. `mobile/app.config.ts` detects it automatically when building with EAS.)*
4. In Firebase Console → **Project Settings → Service accounts**, click **Generate new private key** (JSON credentials for **FCM HTTP v1 API**) and ensure **Firebase Cloud Messaging API (V1)** is enabled in Google Cloud Console.

### Step B — Create AWS SNS Platform Application (`GCM`) in `ap-southeast-2`
1. Open **AWS Console → Simple Notification Service (SNS) → Push notifications → Create platform application** (region: `ap-southeast-2`).
2. Platform: **Firebase Cloud Messaging (FCM)**.
3. Authentication method: **Token-based (FCM v1)** — upload/paste the Firebase Service Account JSON key downloaded above.
4. Copy the resulting **PlatformApplicationArn**, e.g.:
   ```text
   arn:aws:sns:ap-southeast-2:123456789012:app/GCM/nightshield-android-dev
   ```
5. Pass this ARN into SAM deployments via parameter `SnsFcmPlatformApplicationArn` in `infra/template.yaml` (e.g., inside `sam deploy --parameter-overrides SnsFcmPlatformApplicationArn=<ARN>`).

---

## 4. Building Android APKs with EAS (`mobile/eas.json`)

`mobile/eas.json` defines three Android build profiles:
- `development` (`developmentClient: true`, `buildType: "apk"`): custom dev client with native background location + FCM push.
- `preview` (`distribution: "internal"`, `buildType: "apk"`): standalone installable APK targeting your deployed AWS backend.
- `production` (`buildType: "app-bundle"`): Play Store AAB.

### Build & Install Commands
1. Configure `mobile/.env` (or EAS secrets) for deployed AWS Cognito + API Gateway:
   ```env
   EXPO_PUBLIC_API_BASE_URL=https://<api-id>.execute-api.ap-southeast-2.amazonaws.com
   EXPO_PUBLIC_PUBLIC_WEB_URL=https://<your-web-domain>
   EXPO_PUBLIC_AUTH_MODE=cognito
   EXPO_PUBLIC_COGNITO_USER_POOL_ID=ap-southeast-2_XXXXXXXXX
   EXPO_PUBLIC_COGNITO_CLIENT_ID=<cognito-app-client-id>
   ```
2. Log into Expo EAS and build the APK from `mobile/`:
   ```powershell
   npx eas-cli login
   npx eas-cli build -p android --profile development
   ```
   *(Or use `--profile preview` for a standalone QA APK without Metro dependency.)*
3. Download the built `.apk` and install it directly onto your ADB-connected Android device:
   ```powershell
   adb install path\to\nightshield.apk
   ```

---

## 5. Android Real-Device & Cross-Platform Verification Checklist

### Verified on Physical Android Device (`A015`, Android 16) in Expo Go (Sub-Phases 4–6)
- [x] Expo Go SDK 58 startup without `addPushTokenListener()` crash + honest Expo Go push banner on **Account**.
- [x] Sign Out, Sign Up + confirmation OTP, and Sign In session persistence (`MockAuthAdapter` + `SecureStore`).
- [x] Trusted contact OTP verification, `ACTIVE` journey creation, live check-in countdown, and **Confirm Check-In** advancement.
- [x] Two-step **Trigger SOS** confirmation modal (`ESCALATING` transition + `SOS_ALERT` emission) and **Cancel False Alarm** (`ESCALATION_FALSE_ALARM`).
- [x] Opt-in location consent toggle (`PATCH /api/v1/journeys/{id}/location-consent`), temporary share link creation, and instant **Revoke Link**.
- [x] Clean Android bottom tab icons, **OfflineBanner**, and Web ↔ Android live state reconciliation.

### Pending Physical EAS Development Build Verification (Post-AWS Deploy in M10)
- [ ] Real **FCM remote push delivery** through `DeviceTokensTable` + `SnsFcmPlatformApplicationArn` when overdue/escalated.
- [ ] Multi-device registration (`POST /api/v1/me/devices`), token rotation, and automatic endpoint cleanup (`DELETE /api/v1/me/devices/{deviceId}`).
- [ ] Android OS foreground-service background location (`startLocationUpdatesAsync`) during screen lock / app backgrounding and automatic stop on consent revocation from Web.
