# Measure a release build

How to measure the app's release build on the owner's phone, against the local stack on the
laptop. The debug app is slower and larger, so its numbers say little about the real one.

The measuring build is the release build with three differences, all behind
`SPENDISH_MEASURE_BUILD=1` in `app/app.config.ts`: its own package (`app.spendish.dev.measure`),
its own name ("Spendish Measure"), and plain http allowed to `127.0.0.1` and `localhost` only. Only the
action `.github/actions/release-apk` sets the flag, for this workflow (`android-measure-apk.yml`) and
the end-to-end one (`e2e.yml`). The APK is signed with the public
debug key of the template and is never released. Never set the flag on your own machine: `app/android`
would keep what it changed. If you did, delete `app/android` before the next local build.

## 1. Build and install

Commands are for Git Bash, from the repo root. `adb` is in `%LOCALAPPDATA%/Android/Sdk/platform-tools`.

1. Push the commit to measure to a `measure/` branch. This runs the pre-push gate first, and CI
   as for any push.
   ```sh
   git push origin HEAD:refs/heads/measure/m3
   ```
2. When the workflow is done, download the APK (kept 7 days) and install it. It goes next to the
   debug app and leaves that one's data alone.
   ```sh
   gh run list --workflow android-measure-apk.yml --limit 1
   gh run download <run id> -n spendish-measure-arm64 -D <an empty folder outside the repo>
   adb install -r <that folder>/app-release.apk
   ```

## 2. Prepare

1. Start the local stack **with** the mail inbox, which the sign-in code needs, but without what
   nobody uses, and then the API. Metro is not needed; close it. A stack that is already up, as
   after the gate, has no inbox and `start` leaves it that way, so stop it first (the data stays).
   ```sh
   npm run db:stop
   npx --no-install supabase start \
     -x realtime,imgproxy,postgres-meta,studio,edge-runtime,logflare,vector,supavisor
   cd api && uv run uvicorn app.api.app:create_app --factory --no-access-log
   ```
   Do not run the gate meanwhile: it resets the database.
2. Lead the phone's ports to the laptop. Repeat this after the cable was out.
   ```sh
   adb reverse tcp:54321 tcp:54321
   adb reverse tcp:8000 tcp:8000
   ```
3. Open "Spendish Measure", sign in with an invented address (the code is at
   `http://127.0.0.1:54324`) and accept the notice.
4. Give that account 200 orders. One hour allows 120 uploads, so the second hundred waits an hour.
   ```sh
   cd api && uv run python tests/dev/seed_dev_orders.py --email <address> --count 100
   # an hour later
   cd api && uv run python tests/dev/seed_dev_orders.py --email <address> --count 100 --first 100
   ```
5. Pull Home down to refresh until it has them all. Stop the debug app, so that it takes no memory
   or processor time: `adb shell am force-stop app.spendish.dev`.

## 3. Measure

Always name the package, so that no number comes from the other app:

```sh
P=app.spendish.dev.measure
```

| What | How | Read |
|---|---|---|
| Cold start (target under 2 s) | `adb shell am force-stop $P; adb shell am start -W -n $P/.MainActivity`, 6 times | Drop the first; the median `TotalTime`. It ends at the first frame, which can still be the splash |
| Until Home shows its total | In runs of their own, record the start (below) and step through the frames | From the tap or launch to the first frame with the month's total. This is the number the target is about |
| Scrolling Home | `adb shell dumpsys gfxinfo $P reset`, scroll the list down and up for 10 s, `adb shell dumpsys gfxinfo $P` | `Janky frames` and the 95th and 99th percentile |
| Memory | `adb shell dumpsys meminfo $P` after the start, and after opening and leaving an order 10 times | `TOTAL PSS` and `Graphics` |
| 3D frames in a release build | Look at Welcome before the sign-in, and at Upload done after adding an invoice | The visuals move. A still picture means the packs did not load |

Recording a start:

```sh
export MSYS_NO_PATHCONV=1   # or Git Bash rewrites /sdcard
adb shell am force-stop $P
adb shell screenrecord --time-limit 8 /sdcard/measure.mp4 &
sleep 2; adb shell am start -n $P/.MainActivity; wait
adb pull /sdcard/measure.mp4 <a folder outside the repo>; adb shell rm /sdcard/measure.mp4
```

The recording shows whatever is on the screen: close other apps and silence notifications first,
and delete the file afterwards. Write the results, with the phone, the commit and the number of
orders, into `docs/PROGRESS.md`.

## 4. Two apps on one phone

- **Links.** Both apps answer to `spendish://`, because the share intake expects that scheme.
  Nothing of ours sends such a link from outside: the sign-in uses a typed code. If another app
  opens one, Android asks which app to use. With `adb`, name the package:
  `adb shell am start -a android.intent.action.VIEW -d spendish://settings -p $P`.
- **Shares.** The share menu lists both, by name, and the one you pick gets the file. The other
  never sees it.
- **Update screen.** Its button opens the Play Store page of the app's own package, which does not
  exist for either app yet. It shows only if the local API asks for a newer version.
- **Data.** Each app has its own session, queue and files. Signed in with the same address they show
  the same orders, and deleting the account in one ends it for both.

## 5. Remove it

```sh
adb uninstall app.spendish.dev.measure      # with all its data
adb reverse --remove tcp:54321            # not if the debug app still needs them
adb reverse --remove tcp:8000
```

Delete the `measure/` branch on GitHub's branches page, and the downloaded APK. The debug app
stays as it was.
