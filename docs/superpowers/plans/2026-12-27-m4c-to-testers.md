# M4c: To Testers Implementation Plan

> **For agentic workers:** execute with superpowers:executing-plans, inline. Steps use checkboxes.

**Goal:** an APK signed with our own key that testers can install and update, a public page for the privacy notice and account deletion, and four flows that go through the real app on an emulator.

**Architecture:** GitHub Actions builds the APK without any signing secret; a second job, which the owner approves, only signs and checks it. One composite action builds every release-type APK. Jekyll on GitHub Pages renders the notice from the one file the app bundles. Maestro drives the measuring build against a local stack in CI.

**Spec:** `docs/superpowers/specs/2026-12-27-m4-zero-cost-hosting-design.md`, sections 5.6, 5.7 and 8 (step 4).

## Global Constraints

- Nothing costs money. No secret, project key or tester address in the repository or in a log.
- Package `app.spendish` for the released app; development keeps `app.spendish.dev`.
- Actions pinned by commit; downloads checked against a pinned SHA-256.
- Nothing publishes by itself: the release and the pages start by hand, from `main`.

## Review Focus

- An update that Android refuses: a lower or equal `versionCode`, or another key.
- A build without its settings, which would only fail when a tester opens it.
- A release that still allows plain http or carries the measuring package.
- The notice published while it still holds a placeholder.
- A tester on "Time to update" with no Play Store entry to go to.

## Tasks

- [ ] **1. The released app.** `app/app.config.ts`: `SPENDISH_RELEASE_BUILD=1` gives `app.spendish`; both flags together are refused; `versionCodeOf(version)` (`1.2.3` is `1002003`, a part over 999 is refused). `EXPO_PUBLIC_UPDATE_URL` (https) in `config.updateUrl`; "Time to update" opens it, and Google Play when it is not set. Tests: `app.config.test.ts`, `config.test.ts`, `updateRequired.test.tsx`.
- [ ] **2. Building and signing.** `.github/actions/release-apk` (inputs `architectures`, `local`), used by the measuring, release and end-to-end workflows; `scripts/sign-apk`; `.github/workflows/android-release.yml` (jobs `build` and `sign`, the second in the environment `release`). Tests: `api/tests/repo/test_android_release.py` (the script with fake tools, the workflow's text), `test_measure_workflow.py`.
- [ ] **3. The public page.** `site/` and `scripts/build-site <folder>`, which refuses a notice that is not final; `.github/workflows/pages.yml`. Test: `api/tests/repo/test_site.py`.
- [ ] **4. The four flows.** `e2e/` (sign in, upload, correct, delete), `scripts/run-e2e`, `.github/workflows/e2e.yml`. Proven only by a run on GitHub.
- [ ] **5. Documents.** `docs/ops/release-runbook.md` (making the key, a release, an update, telling testers), `CLAUDE.md`, `PROGRESS.md`, `M2-backlog.md`, `app/.env.example`.
- [ ] **6.** Review, `/security-review`, the full gate.
