# Release runbook: the app for testers

Testers get an APK signed with our own key, over a private link. It is the app `app.spendish`; the
development and measuring builds have packages of their own and can sit next to it.

The API must be up first (`docs/ops/deploy-runbook.md`).

## 1. Setting up, once

### 1.1 The signing key

Android takes an update only when it is signed with the same key. **Whoever loses the key can never
update the app again** (testers would have to uninstall it and install another one), and whoever
steals it can sign a fake update. Only the owner makes it, on the laptop, outside the repository:

```powershell
keytool -genkeypair -alias spendish -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=Spendish" -storetype PKCS12 -keystore $HOME\spendish-release.p12
```

It asks for a password: a long one from the password manager. Then:

- [ ] Two copies of the file off the laptop, in two places. The password is not next to them.
- [ ] The certificate's fingerprint, which is public: `keytool -list -v -alias spendish -keystore
      $HOME\spendish-release.p12`, the line "SHA256".
- [ ] The file as text, for GitHub:

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\spendish-release.p12")) | Set-Clipboard
```

### 1.2 GitHub

- [ ] Settings, Environments: a new environment `release`, with the owner as required reviewer and
      only `main` as deployment branch. In it the secrets `RELEASE_KEYSTORE` (the text from above) and
      `RELEASE_KEYSTORE_PASSWORD`, and the **variable** `RELEASE_CERT_SHA256`. Never make these two
      secrets repository secrets: the build job could then read them.
- [ ] Repository secrets, for the build. They end up inside the APK, so they are not secret; as
      secrets they stay out of the public log:

| Name | Value |
|---|---|
| `EXPO_PUBLIC_SUPABASE_URL` | the main project's address |
| `EXPO_PUBLIC_SUPABASE_ANON_KEY` | the main project's publishable key (`sb_publishable_…`) |
| `EXPO_PUBLIC_API_URL` | the API's address on Render |
| `EXPO_PUBLIC_UPDATE_URL` | the private link of the folder that holds the APK |

- [ ] One more repository secret, `APK_PASSPHRASE`: a new long password (at least 20 characters) from
      the password manager. Everybody can download the artifacts of a public repository, so the
      workflow seals each APK with it.

The folder is one of the owner's, for example in Google Drive, shared as "anyone with the link can
view". The link never goes in the repository.

### 1.3 The public page

The privacy notice and the steps to delete an account, on GitHub Pages. Only once the notice is
final: `scripts/build-site` refuses a draft.

- [ ] Settings, Pages: source "GitHub Actions".
- [ ] Actions, `pages`, "Run workflow". Then read both pages on a phone.

## 2. A release

1. Raise `version` in `app/package.json` (and `npm install --package-lock-only` in `app/`), through a
   pull request, for every release. Nothing refuses the same version twice, but then nobody can tell
   the two apart, `MIN_APP_VERSION` least of all; a lower one Android refuses.
2. Actions, `android-release`, "Run workflow" on `main`. The build takes a while; then GitHub asks for
   approval to sign, within 3 days. It stops at once while the privacy notice is a draft: the app asks
   for consent to that text.
3. Download the artifact `spendish` (kept 7 days), unpack it and open the sealed APK in Git Bash, from
   the repository: `bash scripts/seal-apk open <file>.apk.sealed <file>.apk`. It asks for the
   passphrase. `sha256sum <file>.apk` must show what the log shows.
4. Install it on the owner's phone **over** the version before, not after uninstalling: signed in as
   before, and one invoice goes through.
5. Put it in the folder, and remove the older one.
6. Tell the testers. To make everybody update, raise `MIN_APP_VERSION` of the API to the new version,
   after the APK is in the folder: older apps then show "Time to update" with the folder's link.

## 3. A new tester

1. Add their email address in Supabase (deploy runbook, section 1.5). Nobody else can sign in.
2. Send them the link of the folder and these steps:

> 1. Open the link on your Android phone and download the file.
> 2. Open it. Android asks whether this app may install apps: allow it, just for this once.
> 3. Play Protect may say that it does not know the app. Choose "Install anyway".
> 4. Open Spendish and sign in with this email address.
> 5. Afterwards, turn that permission off again: Settings, Apps, Special app access, Install unknown
>    apps.

A tester who leaves deletes the account in the app (or writes to the grievance contact).

## 4. The end-to-end check

`e2e.yml` goes through the app on an emulator every week: sign in, upload, correct, delete the
account. Look at it before a release; "Run workflow" starts it at once. When it fails, the artifact
`e2e-results` has the screenshots and the logs.
