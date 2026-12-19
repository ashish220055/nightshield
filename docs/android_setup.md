# NightShield — Android Build, Firebase FCM, AWS SNS & Device Verification Guide

NightShield's Android application lives in `mobile/` (Expo SDK 58, React Native, TypeScript, Expo Router) and connects to the **same AWS serverless backend** (`infra/template.yaml`) and **Cognito User Pool** as the Web PWA (`frontend/`).

---

## 1. Runtime Capability Matrix (Expo Go vs Preview APK vs Dev Build + FCM)

| Feature | Expo Go (Android) | EAS Preview APK (`--profile preview`, no `google-services.json`) | EAS Dev / Preview APK + Firebase (`google-services.json`) |
| --- | --- | --- | --- |
| Cognito / Mock Auth + `SecureStore` | Supported | Supported (baked from `eas.json` `preview.env`) | Supported |
| Active Journey, Check-In countdown, Contacts, SOS modal | Supported | Supported | Supported |
| Web ↔ Android journey state sync | Supported | Supported | Supported |
| Temporary Share Links + native Android Share Sheet | Supported | Supported | Supported |
| Local check-in fallback reminders (`expo-notifications`) | Supported | Supported | Supported |
| Foreground single-point & in-app location sharing | Supported | Supported | Supported |
| **Background Foreground-Service Location** (`expo-task-manager`) | **Falls back to foreground-only** | **Full support** | **Full support** |
| Live Metro JS reload & native dev debugging | Supported | **Disabled** (release-like standalone JS bundle; requires `--profile development` + `expo-dev-client`) | Supported with `--profile development` + `expo-dev-client` |
| Remote **FCM Push Notifications** via AWS SNS | **Skipped cleanly** (removed from Expo Go in SDK 53+) | **Gracefully unavailable** (no crash; Account shows fallback status) | **Full support** (requires `mobile/google-services.json` + Firebase FCM v1 key + AWS SNS `SnsFcmPlatformApplicationArn`) |

> **Preview APK Note:** While `SnsFcmPlatformApplicationArn` and `mobile/google-services.json` are deferred, the existing FCM code in `mobile/src/services/pushNotifications.ts` and `PushLifecycleBridge` remains intact and safely catches missing Firebase configuration at runtime without blocking app startup or local check-in reminders.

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
   *(Already gitignored via `mobile/.gitignore`; never commit Firebase credentials to Git. `mobile/.easignore` forces EAS Build to upload this gitignored file, and `mobile/app.config.ts` attaches it automatically.)*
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
1. Configure `mobile/.env` for local runs, and ensure `mobile/eas.json` (`build.preview.env`) points to your deployed AWS Cognito + API Gateway (`https://4nsaehlr93.execute-api.ap-southeast-2.amazonaws.com`) so EAS Cloud Build does not fall back to `127.0.0.1` (`mobile/.env` is gitignored):
   ```env
   EXPO_PUBLIC_API_BASE_URL=https://fvis2jtplc.execute-api.ap-southeast-2.amazonaws.com
   EXPO_PUBLIC_PUBLIC_WEB_URL=https://nightshield.amplify.app
   EXPO_PUBLIC_AUTH_MODE=cognito
   EXPO_PUBLIC_COGNITO_USER_POOL_ID=ap-southeast-2_v13WCLvRx
   EXPO_PUBLIC_COGNITO_CLIENT_ID=2hrosj283pjmno9gbg9dsh76g9
   ```
2. Log into Expo EAS, link the EAS project ID (first build only), and build the standalone APK from `mobile/`:
   ```powershell
   npx eas-cli login
   npx eas-cli init
   npx eas-cli build -p android --profile preview
   ```
   *(Use `--profile development` with `expo-dev-client` and `mobile/google-services.json` for live Metro debugging and full remote FCM verification.)*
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

### Verified on Physical Android Device (`A015`, Android 16) in EAS Preview APK (`com.nightshield.app` v`0.1.0`)
- [x] **EAS Build (`464edb2b-c342-4276-a989-28440711498f`)** installed cleanly via `com.nightshield.app` (`targetSdk=36`, `ap-southeast-2` Cognito + API Gateway baked via `eas.json` `preview.env`).
- [x] **Cognito + `SecureStore` persistence:** Force-stopping (`am force-stop`) and relaunching stayed signed in automatically to **Active** tab (`Auth Mode: COGNITO (SecureStore)`).
- [x] **Account Tab (`PATCH /api/v1/me` & session check):** **Save Profile** returned `Profile saved.`; **Refresh Session** returned `Session verified (...)`.
- [x] **Graceful FCM Fallback without `google-services.json`:** Tapping **Register / Refresh Push Token** rendered `Push registration unavailable: Unable to get Firebase Messaging instance...` with zero crashes in `logcat`.
- [x] **Trusted Contacts CRUD (`POST`/`GET`/`DELETE /api/v1/contacts`):** Added `PENDING` contact via **Add & Send OTP**, confirmed **Journeys** tab gates creation until verified (`Add and verify at least one trusted contact before creating a journey.`), and deleted test contact via **Remove Contact**.
- [x] **Real FCM Registration & AWS SNS Push Delivery (`910b2f33-c8f0-484d-b15f-320bee839bf5`):** Installed APK built with `mobile/google-services.json` (`nightshield-6bcbc`) onto `A015`, signed in with Cognito, granted `POST_NOTIFICATIONS`, and verified `POST /api/v1/me/devices` stored an enabled endpoint in `nightshield-dev-device-tokens` + AWS SNS (`arn:aws:sns:ap-southeast-2:680745851258:endpoint/GCM/nightshield-android-dev/...`), Account screen displayed `Android device registered for remote FCM safety alerts.`, live `aws sns publish` delivered `"NightShield Live FCM Test"` into `A015`'s Android notification shade (`dumpsys notification`), and **Sign Out** automatically invoked `DELETE /api/v1/me/devices/{deviceId}` removing both the DynamoDB item and SNS endpoint (`Count: 0`, `Endpoints: []`).

- [x] **Rebuilt Preview APK (`f07b366b-1950-468a-bf78-a8b4b2e5981e`), Production AAB (`d36abb54-ed37-497e-8cad-774554637bcf`), & Development APK (`ce411421-d1a0-4dc3-ab83-b6cffc442b73` with `expo-dev-client`) against `nightshield-prod`:** Built all three Android artifacts cleanly on EAS (`FINISHED`), and verified `f07b366b` live on `A015` over Wireless ADB (`SecureStore` persistence across `am force-stop`, `Save Profile`, automatic FCM registration into `nightshield-prod-device-tokens` + AWS SNS, live `aws sns publish` delivery `"NightShield Prod FCM"`, and Sign-Out endpoint cleanup).

- [x] **M11 Preview APK (`fe239e34-ead5-41de-a69d-bf54ba9ea158`, `nightshield-prod`) Live App-to-App Contact Push Verification (`A015`):** Installed `fe239e34` onto `A015` over USB ADB, signed in as a contact user (auto-registered FCM `...2baab3f0...` into `nightshield-prod-device-tokens` + SNS), tapped **Accept Invite** in the M11 **Contacts** tab (`VERIFIED` + `app_push_linked: true`), triggered a Traveller SOS, and verified `OutboxDispatcher` (`sns:Publish` `app/GCM/*` + `endpoint/GCM/*`) marked `SENT` (`fcm:1-devices`) and delivered **`NightShield Urgent SOS Alert`** into `A015`'s Android notification shade (`dumpsys notification`), followed by false-alarm cancel push and **Sign Out** cleanup (`0` remaining `DeviceTokens`).

### Pending Verification (Optional)
- [ ] Long-duration screen-lock background GPS (`startLocationUpdatesAsync`) during a multi-minute active `nightshield-prod` journey on hardware, plus optional `--profile production` `.aab` rebuild when publishing M11 to Google Play.
