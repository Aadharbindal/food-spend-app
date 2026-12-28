# Accounts and Home plan

> **For agentic workers:** use superpowers:executing-plans; the owner chose inline work in this session.

**Goal:** version 0.2 of the app as in the approved preview.
**Spec:** `docs/superpowers/specs/2026-12-28-accounts-and-home-design.md` (binding).
**Tech:** Expo SDK 58, Reanimated, Skia, supabase-js 2, Supabase Auth 2.200, pgTAP.

## Constraints

Tokens only, every animation reads `useMotionPolicy`, integer paise, 48 dp touch targets, English
copy, no emojis; tests first; Conventional Commits, signed, no AI attribution; nothing paid.

## Review focus

1. The app is closed between the code and the password: it must open signed in, never stuck.
2. A sign-up with an address that already has an account must not ask for a new password.
3. Sample orders must never be written, exported, or left on after a sign-out or an upload.
4. A budget of exactly 100%, no budget in the first month, and the last day of a month.
5. A second user on the same phone sees neither the first one's name nor budget.

## Tasks

- [x] **1. Limit** `supabase/migrations/20261228120000_account_limit.sql`, `supabase/tests/
      016_account_limit_test.sql`, `supabase/config.jsonc`, `api/tests/api/test_accounts.py`.
- [x] **2. Small things** `ui/BackHeader.tsx` (was `StepHeader`); the Home icon; `preloadFrames`,
      eased sheen, `SuccessTile.onShone`, `SignedIn.onSeen`, gate `greeted`.
- [x] **3. Sign-in functions** `signIn.ts`: `signUpWithCode(email)`, `sendCodeToAccount(email)`,
      `logInWithPassword(email, password)`, `choosePassword(password)`; problems `no_account`,
      `full`, `wrong_password`, `weak_password`, `same_password`. `password.ts`: `passwordRules(
      password, email): { long: boolean; hardToGuess: boolean }`.
- [x] **4. Gate** `SentCode.for`, phase `finishing`, `finish()`, routes `sign-up`, `log-in`,
      `forgot-password`.
- [x] **5. Screens** `SignUpScreen`, `LogInScreen`, `ForgotPasswordScreen`, `FinishStep`,
      `PasswordField`, `PasswordRules`; Welcome; `ConfirmItsYou`; `/password` in Settings.
- [x] **6. On the phone** `lib/phoneStore.ts` (one encrypted value per kind, of one user), used by
      `profileName` and `budget`; the name step only for new accounts.
- [x] **7. Empty plate and samples** `lib/sampleOrders.ts`, `lib/sampleMode.ts`, `ui/visuals/
      LaidTable.tsx`, `NoOrders`, `SampleBanner`, the queries, the Order screen without actions.
- [x] **8. Home** `lib/budget.ts` (`budgetState`), `ui/visuals/BudgetPlate.tsx`, `BudgetCard`,
      `BudgetForm`, `TipCard`, the new order of sections.
- [x] **9. Finish** docs, notice draft, e2e flows, `/security-review`, all checks, the owner's word
      to push.
