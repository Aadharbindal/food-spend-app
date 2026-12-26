# M3 Android App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Expo Android app of spec section 5 to the approved v3 standard. Users can consent, sign in, upload Zomato invoices (from the picker or the share sheet), see their spend as visuals, fix mistakes, and export or delete everything.

**Architecture:**
- **Its own project.** `app/` is a separate npm project: Expo SDK 58, expo-router, TypeScript strict.
- **Reads and writes are split.** Reads go to Supabase under RLS. Every write goes through the M2 API.
- **One design system.** `app/src/ui` holds the tokens and the components. Charts, glass and 3D are drawn with React Native Skia, and all motion runs on Reanimated.
- **Plain logic is separate.** Aggregation, formatting, error mapping, dish matching and the upload queue are plain TypeScript in `app/src/lib`, with their own unit tests.
- **Screens come last.** They compose these pieces, and are built only after the owner approves the mockups (Task 1).

**Tech Stack:**
- Expo SDK 58, React Native 0.89, TypeScript strict, expo-router.
- TanStack Query 5 and `@supabase/supabase-js` 2.
- `react-native-reanimated` 4, `@shopify/react-native-skia` 2, `@shopify/flash-list` 2, `lucide-react-native`.
- Geist (OFL) and zod.
- Jest (`jest-expo`) with React Native Testing Library.
- Pin every version exactly with `npx expo install`, after checking its current docs.

**Spec:** docs/superpowers/specs/2026-12-22-m3-android-app-design.md. Also read:
- the foundation spec `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`, section 7.8;
- the approved visual reference `docs/design/m3/v3-visual-first.html` (open it in a browser: it animates);
- `api/openapi.json`.

## Global Constraints

- **Git.**
  - Branch `feat/m3-android-app`.
  - Signed Conventional Commits with no AI attribution line.
  - Run `bash scripts/check` before every commit and expect `All checks passed.` It takes about 25 minutes; run it in the background.
  - Push only when the owner asks.
- **Copy.** All in-app copy is English. No emojis anywhere. Icons come only from `lucide-react-native`, thin stroke (1.75), and only where they do a job.
- **Tokens.** Every colour, size, radius and motion value comes from `app/src/ui/tokens.ts`. A literal colour or duration in a screen is a defect.
  - Colours: black `#0A0A0B`, graphite `#16181B`, emerald `#2EE59D`, signal red `#FF4D5E`, bone `#F4F4F2`, muted `#8B8F96`, dim `#5E636B`.
  - Fonts: Geist for all text, with `fontVariant: ['tabular-nums']` on every money value.
- **What a colour means.** Emerald means money kept or an action. Red means fees, overspend, warnings or delete. Neither is ever decoration.
- **Money.** It is integer paise from the database and the API until it is formatted. Never use float arithmetic on money.
  - Format as `₹` with Indian grouping (`₹1,24,500`).
  - Show paise only when they are not zero (`₹486.50`).
  - Negative values use a minus sign (`−₹40`).
- **Theme.** Dark only (spec 3).
- **Motion.**
  - Every animation reads `useMotionPolicy()` (Task 3). With "Reduce motion" on, it renders its end state.
  - On a phone with under 3 GB of RAM, it turns off the gyroscope, glow and parallax.
- **Types.** Database and API types are generated, never hand-written:
  - `app/src/types/database.ts` from `npx supabase gen types typescript --local`;
  - `app/src/types/api.ts` from `api/openapi.json` with `openapi-typescript`.
  
  The gate fails when either is stale.
- **Data boundaries.**
  - Reads go to Supabase only: `orders`, `order_items`, `order_charges`, `invoices`, `merchants`, `profiles`.
  - Writes go to the API only.
  - Every API response and every share intent is parsed with zod before use.
- **Headers.** Every API request sends `Authorization: Bearer <access token>` and `X-App-Version: <app version>`.
- **Privacy.** Never log or show in an error: emails, tokens, file names, PDF bytes, item or merchant text. Unexpected errors show only the `request_id`.
- **Android.** `android:allowBackup="false"` and `launchMode="singleTask"`. Use the system document picker only, with no storage permissions.
- **No analytics.** M3 sends no analytics events. `track(name, props)` in `app/src/lib/analytics.ts` is a no-op seam (spec 7.9).
- **Coverage floor.** Jest enforces 85% (statements and branches) for `app/src/lib/**` and `app/src/features/**`.
- **Screens need the mockups first.** No screen UI code before the owner approves the mockups (Task 1). Tasks 2–8 draw no screens.
- **Done means seen.** A screen task is done only after it has been seen on the Android emulator:
  - at 360 dp width and on a large phone;
  - with "Reduce motion" off and on;
  - with no overflowing text and no console errors.
  
  Screenshots are saved to `docs/design/m3/screens/<task>-<screen>.png` for the owner.
- **Samples.** Never open, copy or show anything under `samples/`.
- **Zero duplicated code.** Move shared code; never copy it.

## Review Focus

1. **A file shared as a PDF that is not one** (`application/octet-stream`, or a renamed image). Expected: it is refused on the phone with "This file isn't a PDF", nothing is uploaded, and its cache copy is deleted. Test: Task 10 `rejects a shared file without the %PDF- magic and deletes its cache copy`.
2. **The access token expires halfway through a 40-file queue.** Expected: one refresh, then the queue continues. A second 401 sends the user to sign-in with the queue kept on the device. Test: Task 10 `refreshes once on 401 and keeps the queue when the refresh fails`.
3. **A user with zero orders, or one order only.** Expected: Home shows the designed empty state or a one-point chart. Never `NaN`, `Infinity` or a division by zero in the average or the change vs last month. Test: Task 5 `summarises zero and one order without NaN`.
4. **Paise that do not round to rupees, and large totals.** Expected: `48650` → `₹486.50`, `12450000` → `₹1,24,500`, `-4000` → `−₹40`. Test: Task 3 `formats paise with Indian grouping`.
5. **A 100-character restaurant or dish name, or one in Devanagari.** Expected: it truncates with an ellipsis inside its card at 360 dp and never pushes a number out. Test: Task 8 `DishCard and OrderRow truncate long names to one line`.

---

## File Structure

| File | Responsibility |
|---|---|
| `api/src/app/db/rate_limit.py` | upload limit 30 → 120 per hour (Task 2) |
| `app/` (new npm project) | `package.json`, `app.config.ts`, `tsconfig.json`, `eslint.config.js`, `.prettierrc`, `jest.config.js`, `.env.example`, `assets/fonts/Geist-*.ttf`, `assets/dishes/*.webp` + `manifest.json` |
| `app/src/app/` | expo-router routes: `_layout.tsx`, `(onboarding)/welcome.tsx`, `consent.tsx`, `sign-in.tsx`; `(main)/index.tsx` (Home), `order/[id].tsx`, `settings.tsx`, `notice.tsx`, `guide.tsx`, `upload-done.tsx`; `update-required.tsx` |
| `app/src/ui/tokens.ts` | the one source of colour, type, spacing, radius, motion |
| `app/src/ui/primitives/` | `Text`, `Money`, `GlassCard`, `Button`, `Chip`, `Icon`, `Sheet`, `Skeleton`, `Banner` |
| `app/src/ui/visuals/` | `SpendChart`, `Heatmap`, `MoneyBar`, `DishCard`, `Kadhai3D`, `SuccessTile`, `InvoicePaper` (Task 13) |
| `app/src/ui/motion/` | `useMotionPolicy`, presets |
| `app/src/lib/` | `format.ts`, `config.ts`, `supabase.ts`, `sessionStore.ts`, `api.ts`, `errors.ts`, `summary.ts`, `dishes.ts`, `uploadQueue.ts`, `shareIntake.ts`, `pdfCache.ts`, `analytics.ts`, `notice.ts` |
| `app/src/features/` | `auth/`, `consent/`, `orders/`, `upload/`, `settings/` hooks (queries, mutations) |
| `app/src/types/` | generated `database.ts`, `api.ts` |
| `app/scripts/` | `gen-types` and `check-types-fresh` |
| `scripts/check`, `.github/workflows/ci.yml` | the app section of the gate and the CI job |
| `docs/design/m3/` | mockups (Task 1) and screen screenshots |

---

### Task 1: Mockups for every remaining screen and state

**Files:**
- Create: `docs/design/m3/v3-screens.html`, plus `docs/design/m3/v3-states.html` if one page gets too long.

**Interfaces:**
- Produces: the approved layout of every screen of spec 5 and every state, which Tasks 8–12 build.

- [ ] **Step 1:** In the language of `v3-visual-first.html` (same CSS approach, real Geist and real dish photos from Unsplash or Pexels), mock in English:
  - Consent + 18+, Sign in, Invoice guide, Upload sheet, Upload done, Settings, Privacy notice, Update required.
  - Welcome, Home and Order detail with English copy.
  - For each screen, its loading state (skeletons, never a stock spinner), empty state, error state (with retry, and the `request_id` for unexpected errors) and offline banner.
  - Order detail: the `needs_review` banner, "Kept for your report", "Other copies", and the correction and "Something's wrong" sheets.
  - The delete-account confirmation, with the re-sign-in step.
- [ ] **Step 2:** Check it in the browser pane at a 360 px phone frame:
  - nothing overflows;
  - each photo shows the dish its label names;
  - every text and background pair meets WCAG AA (4.5:1 for body text, 3:1 for large text and icons). Write the checked pairs into the page footer.
- [ ] **Step 3:** Commit `docs(design): mock the remaining M3 screens and states`.
- [ ] **Step 4:** The controller shows the page to the owner. Work on Tasks 2–7 may continue. Tasks 8–12 start only after approval, and the owner's changes go into a new `v3-screens-v2.html`.

### Task 2: Upload limit for heavy first uploads

**Files:**
- Modify: `api/src/app/db/rate_limit.py`, `api/tests/db/test_rate_limit.py`, `docs/security/threat-model.md` (rate-limit row).

- [ ] **Step 1: Failing test.** In `test_rate_limit.py`, `test_upload_bucket_allows_120_per_hour`: `assert BUCKETS["upload"] == RateLimit(120, timedelta(hours=1))`.
- [ ] **Step 2:** Run `cd api && uv run pytest tests/db/test_rate_limit.py -q`. Expect FAIL.
- [ ] **Step 3:** Change the `upload` bucket to `RateLimit(120, HOUR)`. Update any test that counts to the old 30. Update the threat-model row with the reason: heavy testers' first upload.
- [ ] **Step 4:** Run `bash scripts/check`. Expect `All checks passed.`
- [ ] **Step 5:** Commit `feat(api): raise the upload limit to 120 per hour for first uploads`.

### Task 3: The app project, the gate, tokens, motion policy and formatting

**Files:**
- Create: `app/` (via `npx create-expo-app@latest app --template blank-typescript`, then pruned), `app/app.config.ts`, `app/.env.example`, `app/src/ui/tokens.ts`, `app/src/ui/motion/useMotionPolicy.ts`, `app/src/lib/format.ts`, `app/src/lib/config.ts`, `app/scripts/gen-types.sh`, `app/scripts/check-types-fresh.sh`, `app/src/types/database.ts`, `app/src/types/api.ts`.
- Modify: `scripts/check` (a new app section after the API sections), `.github/workflows/ci.yml` (Node setup and `npm ci` in `app/`, plus a separate `android-build` job running `npx expo prebuild --platform android --no-install && cd android && ./gradlew assembleRelease -x lint`), `.gitignore` (`app/android`, `app/ios`, `app/.expo`), `CLAUDE.md` (the app commands and structure).
- Test: `app/src/lib/format.test.ts`, `app/src/ui/tokens.test.ts`, `app/src/ui/motion/useMotionPolicy.test.ts`.

**Interfaces:**
- Produces:
  - `tokens` with the keys `color`, `font`, `size`, `space`, `radius`, `motion`. Its `color` keys are `ink`, `graphite`, `emerald`, `red`, `bone`, `muted`, `dim`, `glassFrom`, `glassTo`, `glassBorder`.
  - `formatMoney(paise: number): string`
  - `formatDate(iso: string, precision: 'date' | 'minute'): string`
  - `formatPercent(ratio: number): string`
  - `useMotionPolicy(): { reduced: boolean; lowRam: boolean; gyro: boolean }`
  - `config: { supabaseUrl: string; supabaseAnonKey: string; apiUrl: string; appVersion: string }`, validated with zod from `EXPO_PUBLIC_*`.

- [ ] **Step 1: Project setup.**
  - Create the project and add the libraries of spec 7.1 with `npx expo install`.
  - Turn TypeScript strict on, plus `noUncheckedIndexedAccess`.
  - ESLint uses `eslint-config-expo` plus `@typescript-eslint/no-explicit-any: error` and a `no-restricted-syntax` rule that bans hex colour literals outside `src/ui/tokens.ts`. Prettier is on.
  - `app.config.ts` sets:
    - `android.allowBackup: false`;
    - `android.package: "app.thaali.dev"`;
    - `scheme: "thaali"`;
    - `runtimeVersion: { policy: "fingerprint" }`;
    - `android:launchMode` `singleTask` through `expo-build-properties` or a config plugin.
  - Bundle Geist (400/500/600/700/800) with `expo-font`.
- [ ] **Step 2: Failing tests.** Write `format.test.ts`:
  - `formats paise with Indian grouping`:
    - `formatMoney(48650) === '₹486.50'`
    - `formatMoney(12450000) === '₹1,24,500'`
    - `formatMoney(-4000) === '−₹40'`
    - `formatMoney(0) === '₹0'`
  - `formatDate('2026-12-18T15:42:00Z','minute') === '18 Dec · 9:12 PM'`, in Asia/Kolkata.
  - `formatPercent(0.111) === '11%'`

  Also write:
  - `tokens.test.ts`: every colour pair used for text (`bone`/`ink`, `muted`/`ink`, `emerald`/`ink`, `red`/`ink`, `bone`/`graphite`, `muted`/`graphite`) has contrast ≥ 4.5.
  - `useMotionPolicy.test.ts`:
    - "Reduce motion" on gives `reduced: true`;
    - `Device.totalMemory` below 3 GiB gives `lowRam: true` and `gyro: false`.
- [ ] **Step 3: Implement** `tokens.ts` (values from Global Constraints and v3), `format.ts` (integer arithmetic on paise only), `useMotionPolicy.ts` (Reanimated `useReducedMotion` + `expo-device`) and `config.ts`.
- [ ] **Step 4: Generated types.**
  - `gen-types.sh` writes `database.ts` (`npx supabase gen types typescript --local --schema public`) and `api.ts` (`npx openapi-typescript ../api/openapi.json`).
  - `check-types-fresh.sh` regenerates both into a temp dir and diffs them.
- [ ] **Step 5: Gate.** Add the app section to `scripts/check`:
  - `cd app && npm ci`
  - `npx tsc --noEmit`
  - `npx eslint . --max-warnings 0`
  - `npx prettier --check .`
  - `bash scripts/check-types-fresh.sh` (after the db section, because it needs the local stack)
  - `npx jest --coverage --ci`

  `jest.config.js` carries the 85% `coverageThreshold` for `./src/lib/` and `./src/features/`.
- [ ] **Step 6: Run** `bash scripts/check`. Expect `All checks passed.` Also run `cd app && npx expo run:android` once on the emulator and confirm the blank app opens with Geist loaded.
- [ ] **Step 7: Commit** `feat(app): add the Expo app, its gate, design tokens and formatting`.

### Task 4: Session, Supabase client, API client and error mapping

**Files:**
- Create: `app/src/lib/sessionStore.ts`, `supabase.ts`, `api.ts`, `errors.ts`, `analytics.ts`.
- Test: `sessionStore.test.ts`, `api.test.ts`, `errors.test.ts`.

**Interfaces:**
- Consumes: `config`, the generated `api.ts` types.
- Produces:
  - `supabase` (a typed `SupabaseClient<Database>` with `LargeSecureStore` storage and auto-refresh tied to `AppState`).
  - `apiFetch<T>(path: string, init: RequestInit & { schema: z.ZodType<T> }): Promise<T>`, which throws `ApiError`.
  - `class ApiError extends Error { code: ApiErrorCode | 'network' | 'unexpected'; status: number; requestId?: string; retryAfterSeconds?: number }`
  - `errorCopy(e: ApiError): { title: string; body: string; action: 'retry' | 'choose_another' | 'sign_in' | 'update' | 'wait' | 'none' }`
  - `track(name: string, props?: Record<string, string | number | boolean>): void` (a no-op)

- [ ] **Step 1: Failing tests.**
  - `api.test.ts`, with `fetch` mocked:
    - `sends Authorization and X-App-Version on every request`;
    - `refreshes once on 401 then retries`;
    - `throws ApiError with code and request_id from the error body`;
    - `reads Retry-After into retryAfterSeconds on 429`;
    - `rejects a response that fails its zod schema as 'unexpected'`.
  - `errors.test.ts`: `maps every ApiErrorCode in api.ts to copy`. It iterates the generated enum, so a new backend code fails the test.
  - `sessionStore.test.ts`: `stores the session encrypted and the key in SecureStore`, and `the stored blob is not the plain JSON`.
- [ ] **Step 2:** Run `cd app && npx jest src/lib`. Expect FAIL.
- [ ] **Step 3: Implement.** `LargeSecureStore` follows the Supabase Expo guide: an AES-256 key in `expo-secure-store`, the ciphertext in AsyncStorage, using `aes-js` with a random IV per write. The copy for every code is in English and plain (for example `rate_limited` → "Too many uploads for now", body "You can upload again at {time}.", action `wait`).
- [ ] **Step 4:** Run the tests. Expect PASS. Then `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add the session store, Supabase and API clients, and error copy`.

### Task 5: Data queries and the Home summary

**Files:**
- Create: `app/src/features/orders/queries.ts`, `app/src/lib/summary.ts`.
- Test: `summary.test.ts`, `queries.test.ts`.

**Interfaces:**
- Consumes: `supabase`, `Database` types.
- Produces:
  - `useOrders()` → the list rows: id, merchant name, `ordered_at`, precision, `grand_total`, `fee_total`, `discount_total`, and the source invoice's `status`, `pdf_expires_at`, `pinned_for_feedback`.
  - `useOrder(id)` → the order, its items, charges and invoices.
  - `summarise(orders: OrderRow[], items: ItemRow[], now: Date): Summary`, where:

    ```
    Summary = {
      monthTotal; lastMonthTotal; changeRatio: number | null;
      months: { month: string; total: number }[] /* last 6, oldest first, zero-filled */;
      average: number | null;
      feeTotal; orderCount;
      topDishes: { name: string; total: number; count: number }[] /* top 5 by total */;
      heat: { day: number; total: number }[] /* every day of the current month */;
    }
    ```

    Money is in paise. Dish names are grouped by the case-folded, whitespace-collapsed `raw_name` (normalisation is SP3).
  - `sourceInvoice(order, invoices)`: the invoice the items' `source_invoice_id` points at (spec 7.8).
- [ ] **Step 1: Failing tests** in `summary.test.ts`:
  - `summarises zero and one order without NaN`: with 0 orders, `changeRatio === null`, `average === null`, `months` has 6 zeros and `heat` has the month's day count; with 1 order there are no `NaN` values anywhere (`JSON.stringify` holds no `null` outside the two nullable fields).
  - `changeRatio is null when last month is 0`.
  - `groups 'Chicken Dum Biryani' and 'chicken  dum biryani' as one dish`.
  - `counts an order on its Asia/Kolkata day for the heatmap` (an order at 20:00Z on the 18th counts on the 19th).

  In `queries.test.ts`, `sourceInvoice picks the items' source invoice, not the newest`.
- [ ] **Step 2:** Run the tests. Expect FAIL.
- [ ] **Step 3: Implement** with TanStack Query keys `['orders']` and `['order', id]`. Every Supabase select names its columns; never `*`.
- [ ] **Step 4:** Run the tests. Expect PASS. Then `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add order queries and the Home summary`.

### Task 6: Dish photo library and matching

**Files:**
- Create: `app/assets/dishes/*.webp` (about 60, each at most 40 KB and 480 px on its long side), `app/assets/dishes/manifest.json` (`{ category, file, source_url, licence, photographer }`), `app/src/lib/dishes.ts`, `docs/design/m3/dish-library.html` (a contact sheet for the owner).
- Test: `dishes.test.ts`.

**Interfaces:**
- Produces: `dishCategory(rawName: string): DishCategory | null` and `dishImage(category: DishCategory): ImageSourcePropType`.

- [ ] **Step 1: Failing tests:**
  - `'Chicken Dum Biryani (Half)' → 'biryani'`
  - `'Paneer Butter Masala' → 'paneer_curry'`
  - `'Cold Coffee' → 'coffee_cold'`
  - `'Packaging charges' → null`
  - `'Gulab Jamun [2 pieces]' → 'gulab_jamun'`
  - `an unknown name returns null, never a guess`
  - `every manifest category has a file and every category in the rules has a manifest entry`
- [ ] **Step 2: Implement** ordered keyword rules: the first match wins, and longer phrases come before shorter ones (`'chicken biryani'` before `'chicken'`).
- [ ] **Step 3: Source the photos** from Unsplash or Pexels only, and record each in the manifest. Look at every photo and check it shows its category. Convert to WebP. Build the contact sheet, then commit.
- [ ] **Step 4:** Run `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add the dish photo library and category matching`. The controller shows `dish-library.html` to the owner with the Task 1 mockups.

### Task 7: The design-system components

**Files:**
- Create: `app/src/ui/primitives/*.tsx` and `app/src/ui/visuals/*.tsx` (the list in File Structure), plus `app/src/ui/visuals/geometry.ts` (the pure maths).
- Test: `geometry.test.ts` and `primitives.test.tsx`.

**Interfaces:**
- Consumes: `tokens`, `useMotionPolicy`, `formatMoney`, `dishImage`.
- Produces these props:
  - `Money { paise; size: 'hero'|'lg'|'md'|'sm'; tone?: 'default'|'fee'|'saving' }`
  - `SpendChart { months; average }`
  - `Heatmap { heat; heavyAbove: number }`
  - `MoneyBar { food; fees; tax; discount }`
  - `DishCard { name; totalPaise; rank; category }`
  - `Plate3D { image }`
  - `RewardBurst { images }`
  - `OrbitChips { chips }`
  - `Skeleton { width; height; radius }`
  - `Sheet { open; onClose; children }`
  - `Button { label; onPress; kind: 'primary'|'secondary'|'danger'; loading? }`

- [ ] **Step 1: Failing tests:**
  - `geometry.test.ts`:
    - `chart path spans the full width and maps the max to the top padding`;
    - `a single month draws a point, not a path`;
    - `money bar segments sum to 100% and discount is shown as a separate hatched segment`;
    - `heat colour is red above heavyAbove and emerald below, alpha grows with spend`.
  - `primitives.test.tsx`:
    - `Money uses tabular digits and the fee tone colour`;
    - `Button exposes its label to screen readers and is disabled while loading`;
    - `every visual renders its end state when reduced motion is on`.
- [ ] **Step 2: Implement** the visuals with Skia (Canvas, Path, LinearGradient, BackdropBlur for glass) and Reanimated (shared values, `withTiming` and `withSpring` presets from `tokens.motion`). `Plate3D` and the hero card tilt from `expo-sensors` Gyroscope, clamped to ±8°, only when `gyro`. Match `v3-visual-first.html` side by side.
- [ ] **Step 3: Gallery.** Add a temporary route `src/app/__gallery.tsx`, compiled only when `__DEV__`, that renders every component with sample data. Check it on the emulator at 360 dp with "Reduce motion" off and on, and save the screenshots.
- [ ] **Step 4:** Run `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add the design-system primitives and visuals`.

### Task 13: The realistic visuals (runs after Task 7, before Task 8)

Added 2026-12-25 after the owner approved the realistic look (spec 5.2). Reference: the sample
built from `docs/design/m3/render3d/`; port its shaders and motion, do not redesign them.

**Files:**
- Create: `app/assets/visuals/` (packed WebP frame sequences for the kadhai and the tile, and a still of each), `app/src/ui/visuals/Kadhai3D.tsx`, `SuccessTile.tsx`, `InvoicePaper.tsx`, `paperMesh.ts` (pure maths), `shaders.ts` (steam, water, money bar).
- Modify: `SpendChart.tsx`, `MoneyBar.tsx`, `Heatmap.tsx`, `DishCard.tsx`, `geometry.ts`, `tokens.ts`, `Gallery.tsx`.
- Delete: `Plate3D.tsx`, `RewardBurst.tsx`, `OrbitChips.tsx` and what only they use.
- Test: `paperMesh.test.ts`, `geometry.test.ts`, a visuals component test.

**Interfaces:**
- `Kadhai3D {}`: turns by itself, turns by horizontal drag, resumes when released.
- `SuccessTile { images; playKey }`: lands, ripples, then the dish photos pop in; a new `playKey` replays it.
- `InvoicePaper { scene: 'redact' | 'stack' | 'guide' | 'drop'; step?; progress? }`, sample data only.
- `SpendChart { months; average; onScrub?(monthIndex | null) }`.
- `MoneyBar { food; fees; tax; discount; selected?; onSelect? }`.

**Rules:**
- Media budget: at most 8 MB for all of `app/assets/visuals/`. Never hold more than a few decoded frames in memory.
- Every visual stops when its screen is not focused or the app is in the background.
- `reduced` shows a still end state; `lowRam` drops steam and water highlights.
- Text on any visual is real text or has an accessibility label; the chart and the money bar work with a screen reader.
- On the owner's phone, on the gallery: at least 55 fps on average and no growing memory over one minute of the kadhai turning.

**Steps:** failing tests for the pure maths, the end states and the interactions; implement; check on the phone with a frame-rate and memory measurement; screenshots to `docs/design/m3/screens/`; `bash scripts/check`; commit `feat(app): add the realistic visuals`.

### Task 8: Welcome, consent, sign-in, privacy notice and update-required

**Requires:** the Task 1 mockups approved.

**Files:**
- Create: `src/app/_layout.tsx` (fonts, the query client, the auth gate), `(onboarding)/welcome.tsx`, `consent.tsx`, `sign-in.tsx`, `(main)/notice.tsx`, `update-required.tsx`, `src/features/consent/*`, `src/features/auth/*`, `src/lib/notice.ts` (the bundled notice text with its version and SHA-256), `app/scripts/sync-notice.sh` (copies the notice from `docs/legal/privacy-notice-v1.md`).
- Test: `notice.test.ts`, `consent.test.ts`, `auth.test.ts`, and screen tests.

**Interfaces:**
- Produces:
  - `usePendingConsent()`: the accepted `{ version, sha256 }` stored on the device until it is posted.
  - `useAuthGate()`: routes to onboarding, consent or main from session, profile and consent state.
  - `signInWithEmailOtp(email)` and `verifyOtp(email, code)`.
  - `signInWithGoogle()`, which wraps `@react-native-google-signin/google-signin` and `supabase.auth.signInWithIdToken({ provider: 'google', token, nonce })`.

- [ ] **Step 1: Failing tests:**
  - `notice.test.ts`: `the bundled notice hash equals CONSENT_NOTICE_SHA256 in api/.env.example and the SHA-256 of docs/legal/privacy-notice-v1.md`.
  - `consent.test.ts`:
    - `posts the pending consent once after sign-in, then clears it`;
    - `a 403 consent_required from any request routes to consent and retries the request after`.
  - `auth.test.ts`, with the Google module mocked: `Google sign-in passes the id token and the raw nonce to signInWithIdToken`.
  - Screen tests: `sign-in disables Verify until 6 digits`, and `resend unlocks after 60 seconds`.
- [ ] **Step 2: Implement** the screens exactly as in the approved mockups, in English. The OTP entry is 6 boxes with paste support and the SMS/email autofill hints. Welcome uses `Kadhai3D` with three sample numbers labelled as samples; consent and sign-in use `InvoicePaper` (spec 5.2).
- [ ] **Step 3: Verify on the emulator.** Use email OTP against the local stack (the code arrives in Mailpit, `http://127.0.0.1:54324`): sign up, consent, land on the empty Home. Check 360 dp and a large phone, with reduced motion off and on. Save the screenshots.
- [ ] **Step 4:** Run `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add onboarding, consent and sign-in`.

### Task 9: Home and Order detail

**Requires:** the Task 1 mockups approved.

**Files:**
- Create: `(main)/index.tsx`, `(main)/order/[id].tsx`, `src/features/orders/mutations.ts` (corrections `PATCH /v1/orders/{id}`, feedback `POST /v1/feedback`, delete order `DELETE /v1/orders/{id}`, delete invoice `DELETE /v1/invoices/{id}`), `src/lib/pdfCache.ts`.
- Test: `pdfCache.test.ts`, `mutations.test.ts`, and screen tests.

**Interfaces:**
- Consumes: `useOrders`, `useOrder`, `summarise`, `sourceInvoice`, `dishCategory`, `dishImage`, and the visuals.
- Produces: `openOriginalPdf(invoiceId): Promise<{ heldUntil: string }>` and `clearPdfCache(): Promise<void>`. `clearPdfCache` is called on app start and on every return to the foreground.

- [ ] **Step 1: Failing tests:**
  - `pdfCache.test.ts`:
    - `writes the PDF to cache, opens it through a content URI, and clearPdfCache deletes it`;
    - `never names the cached file after the original file name`.
  - `mutations.test.ts`: `a correction invalidates ['order', id] and ['orders']`.
  - Screen tests:
    - `Home shows the empty state with the upload call to action for zero orders`;
    - `Order shows 'Kept for your report' without a day count when pinned_for_feedback`;
    - `Order lists other invoices under 'Other copies'`;
    - `DishCard and OrderRow truncate long names to one line`.
- [ ] **Step 2: Implement** to the mockups: Home uses `SpendChart` (average dashed), `DishCard` (rail), `Heatmap` and a FlashList of orders; Order uses the photo header, `MoneyBar`, and the item photo cards. Correction and feedback are bottom sheets. Deleting asks for confirmation with red `danger` buttons.
- [ ] **Step 3: Seed dev orders.** Add `api/tests/dev/seed_dev_orders.py`, a dev-only script run as `cd api && uv run python tests/dev/seed_dev_orders.py --email <test user> --count 40` (it lives under `tests/` because it uses the test-only synth generator). It builds varied synthetic invoices with the generator in `api/tests/fixtures/synth` (never `samples/`), spread over 6 months, and uploads them through the local API as that user. Give it a unit test, and refuse anything but a localhost API URL.
- [ ] **Step 4: Verify on the emulator** with those orders. Check: the chart, the heatmap and photos, a correction round trip, feedback, opening the PDF, and a delete. Save the screenshots.
- [ ] **Step 5:** Run `bash scripts/check`.
- [ ] **Step 6: Commit** `feat(app): add Home and Order detail`.

### Task 10: Upload — picker, share sheet, queue and the reward screen

**Requires:** the Task 1 mockups approved.

**Files:**
- Create: `src/lib/uploadQueue.ts`, `src/lib/shareIntake.ts`, `src/features/upload/*`, `(main)/upload-done.tsx`, the upload `Sheet`, and the share-intent route (`expo-share-intent` on SDK 58. If it does not support SDK 58, use a config plugin for the intent filters plus expo-router's `+native-intent.tsx`).
- Test: `uploadQueue.test.ts`, `shareIntake.test.ts`.

**Interfaces:**
- Produces:
  - `enqueue(files: { uri: string; name?: string }[]): Promise<void>`. It copies each file into app storage at once and persists the queue to a JSON record in app storage.
  - `useUploadQueue(): { items: QueueItem[]; pausedUntil: Date | null; start(): void; cancel(id): void }`
  - `QueueItem = { id; state: 'queued'|'uploading'|'done'|'failed'; error?: ApiError; orderId?: string }`

- [ ] **Step 1: Failing tests.**
  - `shareIntake.test.ts`:
    - `accepts application/pdf and octet-stream with %PDF- magic`;
    - `rejects a shared file without the %PDF- magic and deletes its cache copy`;
    - `accepts several files in one share`.
  - `uploadQueue.test.ts`:
    - `uploads one at a time in order`;
    - `survives a restart: a queue reloaded from storage resumes from the first unfinished item`;
    - `pauses on 429 until Retry-After and resumes`;
    - `refreshes once on 401 and keeps the queue when the refresh fails`;
    - `a duplicate (200 with the stored result) counts as done`;
    - `a failed item keeps its error copy and can be retried`;
    - `deletes each file's copy after done or cancel`.
- [ ] **Step 2: Implement.** The upload is `POST /v1/invoices` as multipart with a file field. Check the field name in `api/openapi.json`. The sheet shows each item's state and the overall progress. When the queue finishes with at least one new order, it routes to Upload done (`SuccessTile`, with the counts of orders, rupees, dishes and fees added), with a light haptic.
- [ ] **Step 3: Verify on the emulator.** Share 3 synthetic PDFs from the Files app, plus one non-PDF. Kill the app mid-queue and reopen it. Run with the API stopped, then restart it. Save the screenshots.
- [ ] **Step 4:** Run `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add the upload queue, share-sheet intake and upload-done screen`.

### Task 11: Settings, export, account delete, guide and offline

**Requires:** the Task 1 mockups approved.

**Files:**
- Create: `(main)/settings.tsx`, `(main)/guide.tsx`, `src/features/settings/*`, an offline `Banner` wired through `@react-native-community/netinfo` and TanStack Query's `onlineManager`.
- Test: `settings.test.ts` and screen tests.

- [ ] **Step 1: Failing tests:**
  - `export streams GET /v1/me/export to a cache file and opens the share sheet, then deletes the file`;
  - `account delete on reauth_required asks for a fresh sign-in, then retries DELETE /v1/me once`;
  - `after account delete the session, the queue, the pending consent and the caches are wiped and the app shows Welcome`;
  - `the offline banner shows when the connection drops and cached orders stay visible`.
- [ ] **Step 2: Implement** to the mockups. The export download uses `expo-file-system` `downloadAsync` with the auth headers, never `fetch` into memory. Sign out also clears the PDF cache and the upload queue.
- [ ] **Step 3: Verify on the emulator.** Export and look at the share sheet. Delete an account end to end (with re-sign-in). Use airplane mode. Save the screenshots.
- [ ] **Step 4:** Run `bash scripts/check`.
- [ ] **Step 5: Commit** `feat(app): add settings, export, account delete, the guide and offline`.

### Task 12: Polish pass, performance and close-out

**Files:**
- Modify: whatever the pass finds, plus `docs/PROGRESS.md`, `docs/M2-backlog.md` (M3 hand-offs for M4: analytics with the notice change, the Google OAuth client, Maestro flows, the real app name), `docs/security/threat-model.md` (an app section: the session at rest, the PDF cache, share intake, no logs) and `CLAUDE.md` (status and app commands).
- Delete: `src/app/__gallery.tsx` if Task 7 left it.

- [ ] **Step 1: Walk every screen and state** on the emulator, beside the approved mockups. Fix:
  - spacing;
  - motion timing;
  - jank: use the Perf Monitor and keep 60 fps on Home scroll;
  - text overflow at 360 dp;
  - `accessibilityLabel` and `accessibilityRole` on every touchable;
  - TalkBack reading order on Home and Order.
- [ ] **Step 2: Low-RAM profile.** Run an emulator with 2 GB RAM, cold start to Home with 200 orders. It must be under 2 s to the first drawn Home (measured with `adb shell am start -W`). Record the number in `docs/PROGRESS.md`.
- [ ] **Step 3: Docs.** Write the close-out updates listed in Files.
- [ ] **Step 4:** Run `bash scripts/check`. Expect `All checks passed.`
- [ ] **Step 5: Commit** `docs: close out M3`.
