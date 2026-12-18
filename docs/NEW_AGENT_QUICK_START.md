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
   - Preserve existing uncommitted files (`.gitignore`, `backend/.env.example`, `mobile/package.json`, `mobile/package-lock.json`, `install.ps1`, gitignored `infra/samconfig.toml`, `infra/.aws-sam/`).
   - **Never** run `git reset`, `git checkout --`, or force-push.
4. **Verify Current Implementation & AWS State Directly:**
   - Confirm local test suites pass (`backend` `pytest`, `frontend` `vitest`, `mobile` `jest`, `cfn-lint`).
   - Check AWS CLI/SAM state read-only using `--profile nightshield`:
     `aws sts get-caller-identity --profile nightshield` and `aws freetier get-account-plan-state --profile nightshield`.
   - All deployment configs and docs are now aligned to `ap-southeast-2`; check whether the `accountPlanStatus: "NOT_STARTED"` / `OptInRequired` subscription blocker has cleared before running `sam deploy`.
5. **Follow the Milestone Gate Workflow strictly:**
   - **Inspect → Propose (scope, files, dependencies, tests) → Wait for user approval → Implement → Verify with real commands/outputs → User verification → Commit & push on approval.**
6. **Start from the Next Incomplete Task:**
   - M0–M9 and M9.5 code (Expo Go verified) are implemented.
   - Next incomplete work is:
     1. Resolving AWS account Free Plan `NOT_STARTED` / `OptInRequired` + Region alignment (`ap-southeast-2`).
     2. Manual `sam deploy --profile nightshield --region ap-southeast-2` (avoiding GitHub OIDC upgrade cost).
     3. Firebase FCM + AWS SNS Platform App setup + EAS Android Development Build APK physical testing (`M9.5` native verification + `M10` live cloud verification + final release tag).
