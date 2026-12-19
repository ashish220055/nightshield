# NightShield — New Antigravity Agent Quick Start

> **CRITICAL WARNING:** **Do not restart the project, rebuild completed milestones, change the architecture unnecessarily, or overwrite existing work.** Preserving the existing codebase, working tree, documentation, and architectural boundaries is mandatory.

---

## Mandatory Onboarding Sequence

Follow these exact steps **before proposing or editing any code**:

1. **Read the Complete Handoff Document first:**
   - Open and read `docs/ANTIGRAVITY_HANDOFF.md` in full (especially Sections B, E, F, G, H, and I).
2. **Read the Four Original Source-of-Truth Documents & Agent Rules:**
   - `docs/architecture.md`
   - `docs/database_design.md`
   - `docs/implementation.md`
   - `docs/antigravity_instruction.md`
   - Also check `AGENTS.md` (AWS Agent Toolkit rules for the user's "new AWS experience" single-Region project) and `docs/android_setup.md` / `docs/deployment_and_verification.md`.
3. **Inspect Git & Working Tree Before Touching Anything:**
   - Run `git status --short` and `git log -n 10 --oneline` on `main`.
   - Preserve gitignored local files (`infra/samconfig.toml`, `frontend/.env`, `mobile/.env`, `mobile/google-services.json`, `infra/.aws-sam/`).
   - **Never** run `git reset`, `git checkout --`, or force-push.
4. **Verify Current Implementation & AWS State Directly:**
   - Confirm local test suites pass (`backend` `pytest`, `frontend` `vitest`, `mobile` `jest`, `cfn-lint`).
   - Check AWS CLI/SAM state read-only using `--profile nightshield` (`aws sts get-caller-identity --profile nightshield`, `aws cloudformation describe-stacks --stack-name nightshield-dev --region ap-southeast-2 --profile nightshield`, `aws freetier get-account-plan-state --profile nightshield`).
   - Note: `aws login` sessions expire after ~12h (`CreateChangeSet` may say invalid security token / `S3 Access Denied`); if that happens, follow the `signing-in-to-aws` skill to re-run `aws login --profile nightshield` with user confirmation.
   - All deployment configs and `nightshield-dev` live in **`ap-southeast-2`** (`NotificationProvider=mock`, `EnableRealSms=false`, Free Plan `ACTIVE`, user asked to keep `nightshield-dev` running).
5. **Follow the Milestone / Approval Workflow strictly:**
   - **Inspect → Propose (scope, files, dependencies, tests) → Wait for user approval → Implement → Verify with real commands/outputs → User verification → Commit & push on approval.**
6. **Start from the Next Incomplete Task (M10 Public Launch / Production Transition):**
   - M0–M9, M9.5 (`A015` Preview APK + live FCM push via AWS SNS), and live `nightshield-dev` E2E verification are complete.
   - Next requested work is moving from `dev` to public/production readiness:
     1. Publicly deploy the React Web PWA (`frontend/`) on AWS (e.g. AWS Amplify / S3+CloudFront in `ap-southeast-2` or global CloudFront per `AGENTS.md` + AWS skills) and update `AllowedOrigin` / `EXPO_PUBLIC_PUBLIC_WEB_URL` so public `/share/<token>` URLs work outside `localhost:5173`.
     2. Optional live Web↔Android UI + screen-lock background GPS check on `A015` and creating the `v1.0.0` release tag.
     3. Production hardening (`nightshield-prod`: `DevMockContactOtp=""`, `EnablePitr=true`, `LogRetentionDays=30`, keep `NotificationProvider=mock`/`EnableRealSms=false` until real DLT/SES/paid SMS approval, plus EAS `--profile production` `.aab` if publishing).
