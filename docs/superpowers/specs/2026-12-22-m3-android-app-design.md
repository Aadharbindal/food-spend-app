# Design: M3 — the Android app

Status: draft for owner approval (2026-12-22). Milestone M3 of sub-project 1 (foundation spec
`2026-12-06-foundation-zomato-parser-design.md`, section 7.2 and 7.8). Backend M2 is merged
(`d67db1a`). Marks: _(owner)_ the owner decided it; _(call)_ the builder's call, open to change.

## 1. Intent and why

Real test users (the 20 heavy users of the validation plan) must be able to install an Android
app, give consent, sign in, upload their Zomato invoices, see what they spend at dish level,
fix mistakes, and export or delete everything. M3 builds that app on top of the M2 backend; M4
puts it on staging and Play internal testing.

The owner's bar: the app must look and feel like the world's best company built it. Visuals
carry the story (food photos, charts, motion); words are few. _(owner)_

## 2. Goals

1. An Expo (React Native, TypeScript strict) Android app in `app/`, run as a development build
   (not Expo Go), that implements every screen of section 5 in the approved visual language.
2. The visual language of mockup **v3, "visuals first, words second"** (approved 2026-12-22) is
   the floor, not the ceiling: every screen and every state is designed to that standard or
   better. _(owner)_
3. All in-app copy is **English**. _(owner)_
4. Sign in with email OTP (6-digit code) and Google Sign-In through Supabase Auth.
5. Upload one or many Zomato invoice PDFs from the in-app picker and from the Android share
   sheet.
6. Home shows the "so far" picture visually: total, fees, a spend chart, top dishes with
   photos, and an order-day heatmap. _(owner, via v3)_
7. Order detail shows where every rupee went, the items with photos, the review state, the
   original PDF (days left), "Something's wrong" and value corrections.
8. Settings: privacy notice, export my data, delete my account (with the recent sign-in check),
   sign out.
9. Loading, empty, error and offline states for every screen, designed, not defaulted.
10. WCAG AA contrast, screen-reader labels, 360 dp width, smooth on a 2–3 GB RAM phone.
11. Tests and a quality gate for the app, joined to `scripts/check` and CI.

## 3. Non-goals

- Staging, hosted API, Play distribution, Maestro end-to-end flows: M4 (foundation 7.2).
- Swiggy and other platforms, dish normalisation, savings simulator, fee X-ray screens,
  budgets, weekly email, Hinglish chat: later sub-projects. M3 shows totals and fees per order;
  it does not simulate or coach.
- iOS builds (the code stays cross-platform where it costs nothing).
- Light theme. The app is dark-only in M3. _(call: v3 is a dark design; a light theme is a
  second full design pass with no tester value now)_
- Third-party analytics or crash SDKs, and first-party analytics events (moved to M4, see 7.9).

## 4. Anti-goals

- Anything that looks templated, cheap or "demo": default system widgets left unstyled, emojis,
  decorative icons, stock spinners, layout jumps, text overflowing a card.
- Any restaurant's own logo or photo, or anything that impersonates Zomato.
- The app writing parsed financial data to the database directly (it reads; the API writes).
- Personal data (email, file names, PDF content, tokens) in logs, analytics or crash output.
- Hand-written types that drift from the database or the API.
- Motion that ignores the phone's "Reduce motion" setting or makes a low-RAM phone stutter.

## 5. Screens

The visual reference is `v3`, committed at `docs/design/m3/v3-visual-first.html` (open it in a
browser; it animates). `docs/design/m3/v2-all-screens.html` has the earlier full set of eight
screens, whose layouts the remaining mockups restyle into v3. In v3 the heatmap is a calendar
month (7 columns, one cell per day, colour by that day's spend, red for heavy days), the spend
chart is a 6-month line with an area fill, and the plate is a dish photo on a turning dark
plate. Tokens: black `#0A0A0B`, graphite `#16181B`, emerald `#2EE59D` for money
kept and actions, signal red `#FF4D5E` for fees, overspend, warnings and delete; Geist for text
and numbers with tabular digits; thin line icons only where they do a job; real dish photos;
GPU-drawn charts, glass and 3D). The Hinglish lines in the v3 mockups become English.

| #   | Screen         | What it shows                                                                                                                                                                                          |
| --- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | Welcome        | 3D plate with a real dish photo, spend chips orbiting it (sample data, labelled), one headline, "Get started".                                                                                         |
| 2   | Consent + 18+  | What we keep, for how long, what we never keep, as a visual table; full notice one tap away; two checks; continue.                                                                                     |
| 3   | Sign in        | Google button (Google's own branding), email field, 6-box OTP entry with resend timer.                                                                                                                 |
| 4   | Invoice guide  | How to get a Zomato invoice PDF, as 3 illustrated steps; also reachable from Home and Settings.                                                                                                        |
| 5   | Home           | Month total, change vs last month, self-drawing 6-month spend line with the user's average as a dashed line, top dishes as photo cards, order-day heatmap, the order list, floating upload button.     |
| 6   | Order detail   | Dish photo header, total, the money bar (food / fees / tax / discount), items with photos, `needs_review` banner, original PDF with days left, "Something's wrong", correct a value, delete the order. |
| 7   | Upload         | Picker or share sheet → a bottom sheet with each file's state (queued, uploading, done, failed with reason and retry) and overall progress.                                                            |
| 8   | Upload done    | The reward moment: orders added, rupees, dishes, fees found.                                                                                                                                           |
| 9   | Settings       | Account, privacy notice, export my data, invoice guide, sign out, delete account (red).                                                                                                                |
| 10  | Privacy notice | The bundled notice text, readable and scrollable.                                                                                                                                                      |

Changes from the foundation spec's screen list _(call)_: "Upload done" (8) is split out of the
upload sheet because v3 made it its own moment; the privacy notice (10) is its own screen.
The budget line in the v3 Home mockup becomes "your average" because budgets are a later
feature.

### 5.1 The rest of the mockups come first _(owner)_

Before any screen's UI code: the screens and states not yet mocked in v3 (consent, sign-in,
guide, upload sheet, settings, privacy notice, and the loading, empty, error and offline states
of every screen) are mocked in the v3 language and approved by the owner. Work that draws no UI
(project setup, data, session, API client, share intake) may go ahead meanwhile.

### 5.2 The realistic look _(owner, approved 2026-12-25)_

After seeing the first components on a phone, the owner rejected the drawn 3D as not realistic
and approved a new look for all ten screens. The reference is the interactive sample built from
`docs/design/m3/render3d/` (`all-screens-sample.html`, built locally, not committed). It replaces
the v3 frames for the look of the ten screens; `v3-screens.html` and `v3-states.html` stay the
reference for content, copy and every state the sample does not show, drawn in the new style.

- **Welcome**: a path-traced copper kadhai that keeps turning by itself, turns by drag, with
  light steam. It replaces the 3D plate and the orbiting chips; three sample numbers sit below.
- **Upload done**: a path-traced emerald tile that lands on rippling water with a reflection.
- **Consent, sign-in, guide, upload**: a lit, bending 3D paper invoice (sample data only). On
  consent it blacks out the name, address and phone; in the guide it comes out of a plain phone;
  during upload one sheet drops per file.
- **Home and Order**: a glowing chart that can be scrubbed, a raised calendar, large dish photos,
  a money bar (since 26 December one slim, satin bar: the owner found the glossy pieces odd).
- Everything is sharp: no soft or blurred renders.

### 5.3 Layout and type standard _(call, owner asked for best-app standards 2026-12-25)_

Binds every screen. Based on Material 3, Android's accessibility guidance and WCAG 2.2 AA. It
overrides the sizes in the v3 mockups; the look of 5.2 stays.

**Type** (size/line height, dp). No text is under 12, and none has a fractional size.

| Role              | Value        | Used for                                                             |
| ----------------- | ------------ | -------------------------------------------------------------------- |
| hero              | 36/40        | the one big number of a screen                                       |
| display           | 30/36        | the Welcome headline                                                 |
| h1                | 26/32        | a screen's title, one per screen                                     |
| h2                | 19/24        | sums, section titles                                                 |
| readingTitle      | 20/26        | headings inside long text                                            |
| h3                | 15/20 bold   | row titles, buttons                                                  |
| body, reading     | 15/22, 16/26 | anything meant to be read; what is typed into fields                 |
| small             | 13/18        | supporting text, labels under numbers, field errors                  |
| caption, overline | 12/16        | dates, chart labels, section labels; never needed to complete a task |

**Placement**

- Screen margin 12 on every screen and sheet; the owner found 20 and 24, and then 16, too empty on
  26 December. In a corner the icon itself sits on the margin, not its larger touch area. The month
  on Home stands right under the status bar, and its chart runs from margin to margin.
- No scroll bars (the owner's wish, 26 December): content that is cut off at the edge shows there is more.
- Spacing comes from the scale and shows grouping: 4 to 8 inside a group, 12 to 16 between
  related groups, 32 between sections. A label sits closer to its own content than to the next.
- One primary action per screen, in the thumb zone, pinned above the navigation bar: it is visible
  without scrolling on every phone, and the content scrolls behind it. Two steps of one flow keep
  it at the same height. Links come above it, not under it, unless they are the way out.
- What a person must see before deciding comes before the control that decides.
- On a short screen the visual gives up height first, never the text or the action.
- Every field has a visible label, not only a placeholder; its error sits directly under it.
- Touch targets at least 48 by 48, with 8 between neighbours.

**Checks for every screen task**: 360 by 640, 360 by 800 and 411 by 891 dp; font scale 1.0, 1.3
and 2.0; no clipped text, no action hidden, contrast 4.5:1 for text and 3:1 for controls.

## 6. Approaches considered (for the UI)

- **A. Own design system on Skia and Reanimated** _(owner, chosen)_: typed design tokens and
  our own components; charts, glass, glow and 3D drawn with React Native Skia on the GPU; all
  motion with Reanimated on the UI thread. Exactly the v3 look and better, no library ceiling;
  more work up front.
- B. A ready UI kit (Tamagui or NativeWind) plus a chart library: faster, but looks generic and
  fights glass, 3D and custom motion.
- C. Plain working screens first, polish later: every screen is built twice, against the
  owner's bar.

## 7. Design

### 7.1 Stack and versions _(call)_

Current at the time of writing (checked on npm 2026-12-22; pinned exactly at build time):

| Need           | Choice                                                                                                                                                             |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| App framework  | Expo SDK 58, React Native 0.89, TypeScript strict, development build via `expo run:android`                                                                        |
| Navigation     | expo-router (file-based, typed routes)                                                                                                                             |
| Server state   | TanStack Query 5 (cache, retries, background refresh)                                                                                                              |
| Auth and reads | `@supabase/supabase-js` 2                                                                                                                                          |
| Google Sign-In | `@react-native-google-signin/google-signin` → `signInWithIdToken`                                                                                                  |
| Motion         | `react-native-reanimated` 4                                                                                                                                        |
| GPU drawing    | `@shopify/react-native-skia` 2 (charts, glass, glow, 3D plate, heatmap)                                                                                            |
| Lists          | `@shopify/flash-list` 2                                                                                                                                            |
| Icons          | one thin line set (`lucide-react-native`), only where they do a job                                                                                                |
| Font           | Geist (SIL Open Font Licence), bundled with `expo-font`                                                                                                            |
| Share sheet    | `expo-share-intent` (meets foundation 7.8 in a development build) or the equivalent native-intent route; settled in the plan after checking SDK 58 support         |
| Device         | `expo-secure-store`, `expo-file-system`, `expo-sensors` (gyroscope), `expo-haptics`, `expo-device`, `expo-sharing`, `expo-document-picker`, `expo-intent-launcher` |
| Validation     | zod at every boundary the app does not control (API responses, share intents, stored state)                                                                        |
| Tests          | Jest (`jest-expo`), React Native Testing Library                                                                                                                   |

### 7.2 Repository and structure _(call)_

`app/` is its own npm project (the root `package.json` keeps the repo tooling). Inside
`app/src`:

- `app/` routes (expo-router): `(onboarding)` welcome, consent, sign-in; `(main)` home, order,
  settings, notice, guide; the share-intent entry.
- `ui/` the design system: `tokens.ts` (colour, type, spacing, radius, motion durations and
  curves, one source), primitives (`Text`, `Money`, `GlassCard`, `Button`, `Chip`, `Sheet`,
  `Icon`), visuals (`SpendChart`, `Heatmap`, `MoneyBar`, `DishCard`, `Kadhai3D`, `SuccessTile`, `InvoicePaper`,
  `Skeleton`), and `motion/` (shared presets, the reduced-motion and low-RAM switch).
- `features/` one folder per area (auth, consent, upload, orders, settings), each with its
  queries, mutations and screen components.
- `lib/` the API client, Supabase client, session storage, error mapping, money and date
  formatting, analytics, dish-photo matching.
- `types/` generated only: database types (`supabase gen types`) and API types (from
  `api/openapi.json`). The gate fails when either is stale.

### 7.3 Data flow

- **Reads** go straight to Supabase with the user's session; RLS limits every row to the user
  (M2). Tables read: `orders`, `order_items`, `order_charges`, `invoices`, `merchants`,
  `profiles`, `parse_feedback`, `order_corrections`.
- **Writes** go through the API only: consent, upload, feedback, corrections, order and invoice
  delete, PDF view, export, account delete.
- **Home numbers** are computed in the app from the user's orders (MVP volumes are hundreds of
  orders). All money is integer paise until it is formatted. _(call)_
- After an upload or a correction, the affected queries are invalidated, never patched by hand.

### 7.4 Session, consent and sign-in

- Session storage follows foundation 7.8 (LargeSecureStore: AES key in `expo-secure-store`,
  encrypted session in AsyncStorage); auto-refresh follows app state;
  `android:allowBackup="false"`.
- Consent is shown before sign-in. The accepted notice version and SHA-256 are kept on the
  device and posted to `POST /v1/consent` right after sign-in. The app bundles the notice; a
  test pins its hash to `docs/legal/privacy-notice-v1.md`, like the API's own pin.
- A `403 consent_required` at any time (new notice version, or an email change) brings the
  consent screen back, then retries.
- Email OTP works on the local stack out of the box. Google Sign-In needs the owner's Google
  Cloud OAuth client (Web client ID, and the Android client with the debug keystore SHA-1);
  until it exists, the Google button is built and tested against a mocked module, and checked
  for real once the owner provides the client. _(call)_
- Account delete needs a recent sign-in (`reauth_required`): the app asks for a fresh OTP or
  Google sign-in, then retries.

### 7.5 Upload

- Picker: the system document picker, many files, no storage permission.
- Share sheet: single or many PDFs (`application/pdf`, and `application/octet-stream` with the
  `%PDF-` magic checked); each file is copied into app cache at once with a pending-upload
  record that survives consent and sign-in, and is deleted after upload or cancel; cold and
  warm starts; `launchMode=singleTask` (foundation 7.8).
- Files upload one at a time _(call: the API parses inline; one at a time keeps progress honest
  and the queue simple)_. The token is refreshed before the queue starts; a 401 refreshes once
  and retries. Every request sends `X-App-Version`; `426 app_update_required` shows an
  "Update the app" screen.
- The queue is stored on the device (file in app storage plus a small record per file) and
  survives app restarts. On `429 rate_limited` it pauses until `Retry-After`, shows when it
  resumes, and resumes on its own while the app is open. _(call)_
- The upload rate limit rises from 30 to 120 per hour _(call: heavy testers bring 100 or more
  invoices on day one; one parse per file is cheap, and the per-user limit still stops abuse)_.
  This is a one-line backend change with its test.
- Every API error code maps to one English message and one action (retry, choose another file,
  sign in again, update the app). `rate_limited` shows when to try again.

### 7.6 Dish photos _(call)_

- A curated library of about 60 dish-category photos (biryani, paneer, pizza, coffee, sweets,
  and so on), bundled as small WebP files, each with its source and licence in a manifest
  (Unsplash licence: free for commercial use). Never a restaurant's own photo or logo.
- An item's category comes from keyword rules on its printed name in M3 (the dish normaliser
  replaces this in SP3). An item with no match gets a designed category-free tile, never a
  wrong photo.
- The builder sources the photos (Unsplash or Pexels, both free for commercial use with no
  attribution required), checks each photo shows the dish its category names, and the owner
  sees the library before it ships.

### 7.7 Motion, 3D and performance

- Motion presets (durations, springs, curves) live in tokens; screens never hand-tune them.
- The kadhai and the tile are rendered offline from real 3D models and played by the app; steam,
  water, paper and the money bar are drawn live with Skia. _(call: a phone cannot path-trace, and
  live drawing alone was the look the owner rejected)_
- The app opens with a film of about a second and a half _(owner, 26 December)_: the plate of the
  splash screen turns, is cut and becomes the logo's S on a dark, mirroring table, while the app
  gets ready under it. Once per run of the app; a touch ends it. With Reduce motion, on a phone low
  on RAM, or when its frames do not load in time, the app opens straight from the splash screen.
- Hero cards follow the gyroscope gently; charts draw themselves; numbers
  count up; sheets spring; key taps give light haptics.
- `Reduce motion` on → every animation is replaced by its end state. A phone with less than
  3 GB RAM → gyroscope, glow and parallax off, the rest kept. _(call)_
- Lists are virtualised; images are cached and sized to their box; the first screen draws in
  under 2 s on a 3 GB phone (measured in M3 on the emulator profile and a real device when
  available).

### 7.8 Original PDF

`GET /v1/invoices/{id}/pdf` → written to app cache → opened by an Android intent through a
content URI; the cached copy is deleted when the app returns to the foreground and on every
start (foundation 7.8). The export (`GET /v1/me/export`) is streamed straight to a file in app
cache (never held whole in memory) and handed to the Android share sheet, from which the user
saves or sends it; the cached file is deleted the same way. _(call)_

**Which invoice the order screen uses** _(call)_: an order's PDF, days left and review state
come from its source invoice (the one its items and charges point at). The `needs_review`
banner shows when the source invoice is `needs_review`; the list chip shows the same. Days left
come from `invoices.pdf_expires_at`; when the invoice is `pinned_for_feedback` the screen says
"Kept for your report" without a count, and the exact date (`held_until` from `PdfOut`) shows
once the PDF is opened. Other invoices of the same order are listed under "Other copies" with
their own state.

### 7.9 Product analytics _(call)_

Foundation 7.9 wants first-party events written by the API, but the privacy notice v1 does not
disclose them, and adding a purpose means a notice change, a new version and re-consent. M3
therefore sends **no** analytics events. M4 adds `POST /v1/events` together with the notice
change it needs (its own purpose, decided then), before testers arrive. The app's code keeps
one `track()` seam that is a no-op in M3. _(call)_

### 7.10 Errors and offline

One error model from the API (`{error: {code, message, request_id}}`) mapped to English copy;
unexpected errors show the request ID and a retry. Offline: cached data stays readable with an
"offline" banner; uploads wait until the connection returns.

### 7.11 Quality and testing

- Unit tests: money and date formatting, error mapping, dish-photo matching, Home aggregation,
  consent hash pin, upload queue and share-intent parsing.
- Component tests: every screen's loading, empty, error and data states render, with
  accessibility labels.
- The gate (`scripts/check` and CI) adds: `tsc --noEmit` strict, ESLint, Prettier, Jest with a
  coverage floor of 85% for `app/src/lib` and `app/src/features`, the generated-types freshness
  check, and an Android release build compile in CI.
- Manual verification on the emulator for every screen at 360 dp and a large phone, with
  "Reduce motion" on and off, before a screen is called done. Screenshots of each go to the
  owner.

## 8. What the owner must provide

1. A Google Cloud OAuth client for Google Sign-In (guided step by step), whenever ready.
2. Approval of the remaining mockups (5.1) and of the dish-photo library.
3. The app's real name (the mockups use "Thaali" as a placeholder) before M4.

## 9. Left to the builder

- Exact versions (pinned at build time against current docs).
- Internal component APIs inside the design system.
- The share-intent library, if it meets 7.5 on SDK 58.
- The keyword rules for dish categories, within 7.6.
