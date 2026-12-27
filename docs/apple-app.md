# The iPhone and Apple Watch apps

The native SirisOS apps live in **`bradmairs/SirisOS---Apple`** (private). They're the SirisOS iPhone app and SirisGym on
the Apple Watch. They talk only to this server. They ship separately, through Xcode Cloud and TestFlight, so a phone can
run an older or newer app than the server. This page is how the two stay in step, whichever session changes them.

## Versions

- **The handshake:** the app sends its version when it pairs and each time it signs in (`app_version`). The server
  answers with `server_version` and `app_min_version`.
- **The app's warning:** if this server is older than the app needs, the app says "Update SirisOS on the server". If
  the app is older than `app_min_version`, it says "Update the app from TestFlight".
- **The server's warning:** Security → iPhone and Watch apps shows each device's app version, and flags an old one.
- **Raise `APP_MIN_VERSION`** (`apps/backend/app/devices/service.py`) only when a server change really needs a newer app.

## The contract

`apps/backend/tests/test_apple_contract.py` walks through what the app does. It sends exactly what the app sends and
checks every field the app reads.

**If it fails, the change would break phones that haven't updated.** Don't just edit the test:
- keep the old route or field;
- or add the new one beside it, and drop the old one only once `APP_MIN_VERSION` has moved past every app that used it.

Adding a route or field is always safe.

## Inside the app (12.23)

The iPhone app shows this web app in a web view, so every screen is in the app from the start, and native features
(Apple Health, widgets, Siri, notifications) are added around it.

- **Signing in:** before the page loads, the app writes its device session into `localStorage` (`sirisos.token`,
  `sirisos.user`), where the web app looks for a session.
- **Renewing:** a device session lasts an hour. On a 401, the web app posts `{type: "session"}` to
  `window.webkit.messageHandlers.sirisos`. The app answers `{token, user}` with a fresh session, and the request is
  tried once more. With no new token (the device was unpaired), the web app signs out as usual.
- **The bridge is `apps/web/src/api/nativeApp.ts`.** Keep `nativeSession()` and the `session` message working: phones
  on an older app rely on them.
- **Apple Health (12.24):** the app reads HealthKit and posts Health Auto Export's JSON to
  `POST /api/v1/health/import/app` with its device session (whole days in hours, sleep segments, workouts with heart
  rate, activity rings). It goes the same way as an export, kept as source `sirisos`. Health Auto Export's setup is
  hidden on the web (`SHOW_HEALTH_AUTO_EXPORT` in `apps/web/src/features.ts`), not removed.
- **The tab bar (12.47):** with `window.sirisosApp = {tabs: true}` set by the app, the page draws no tab bar and posts
  `{type: "tabs", tabs, active, hidden}`; the app draws it natively and calls `window.sirisosTab(to)` on a tap. 12.76.0: `path` is the page you're
  on; on exactly `/tasks` the app (0.21) shows its own Tasks screen over the page. Without
  the flag (Safari, older apps, iOS before 26) the web bar stays.

## For the app

A SirisOS change that should also show up in the app goes on this list, in any session (Local, Cloud or the Apple one).
That means a new feature, a changed screen, or a new route the app could use.

The SirisOS-Apple session reads this list, builds what it can, and ticks items off with the app version they shipped in.
A change that's server-only (jobs, integrations, the engineering tools) doesn't need a line here.

- [x] (12.21.0) Pairing: app 0.1.0
- [x] (12.22.0) Version handshake: app 0.1.0
- [x] (12.21.0) SirisGym today's plan, Watch workout, saving a session: app 0.1.0
- [x] (12.23.0) The whole of SirisOS in the app, signed in by the device: app 0.2.0
- [x] (12.24.0) Apple Health and Fitness sent from the app (`POST /api/v1/health/import/app`): app 0.3.0
- [x] (12.25.0) Notifications in the app, collected from `GET /api/v1/push/app/collect`: app 0.4.0
- [x] (12.26.0) The workout in progress, shared (`/api/v1/gym/active`): the Watch and the iPhone log the same session, with live heart rate and calories (`PUT /api/v1/gym/active/vitals`): app 0.5.0
- [ ] (12.28.0) Places you've been is gone (no `/api/v1/places` routes); Home's power card comes only when the week is unusual; no Driving card. The app shows SirisOS in its web view, so nothing to build unless a native screen used these.
- [x] (12.29.0) Clarity and the journal unlock with the app's Face ID (`POST /api/v1/mind/unlock/device`, `{type: "faceid"}` on the bridge); notifications once: app 0.7.0
- [x] (12.30.0) Readiness trend graph in Health (`readiness_history` on `/api/v1/health`); the meditation habit ticks from mindful minutes; ticking an exercise's last set elsewhere moves SirisGym's page on (the Watch: app 0.8.0). The app should send the night's HRV as `hrv_overnight` (SirisAI 4.44): app 0.9.0
- [x] (12.31.0) Walk photos from Apple Photos: `GET /api/v1/trails/apple-photos`, then `POST /api/v1/trails/{id}/photos` with `apple` (the asset's id): app 0.10.0. Gym and work zones are picked in Home → Times of day (`/api/v1/home/where`), in the web view.
- [x] (12.32.0) Instant notifications: send the APNs token as `apns` (hex) and `apns_env` (production or sandbox) with `PUT /api/v1/push/app`; skip collected items marked `pushed`; show `instant` in Settings: app 0.12.0.
- [x] (12.33.0) Tax → Car logbook (`/tax/car`, `/api/v1/tax/car`): shows in the web view already. Worth a native "Log a work trip" (a Siri shortcut or a Home Screen quick action) that posts `POST /api/v1/tax/car/trips` with the start and end odometer, and a photo of a fuel docket to `POST /api/v1/tax/car/expenses` (through `/api/v1/life/documents` for the file).: app 0.13.0 ("Log a work trip" on the Home Screen icon and in Siri)
- [x] (12.34.0) Car receipts read by SirisAI: a photo from the camera, or several from Photos, sent one by one to `POST /api/v1/tax/car/expenses/read` (multipart `file`). The reply has the filled-in expense, what was read and any `same_as` twin. A Share Sheet target ("Car receipt") would suit a fuel docket photographed at the pump.: app 0.13.0 ("Car receipt" on the Home Screen icon, with the camera or Photos; a Shortcuts action that can show in the Share Sheet)
- [ ] (12.35.0) SirisGym: finishing answers within 2 s and may say `ai_pending: false` while the send to SirisAI is still going; `ai_waiting` (`count`, `oldest`, `every_minutes`) on `GET /api/v1/gym`, and `POST /api/v1/gym/sirisai/send` to send now. The web view shows a "Waiting for SirisAI" card; a native gym screen could show the same line.
- [ ] (12.36.0) Yearly goals: each goal has a `category` (health, fitness, career, development, finance, relationships, personal), `GET /api/v1/goals` has `categories` (each with goals, done, behind), and the goals prompt has `ahead: true` in December when it's asking for next year's goals after the review. The Engineering Reviewer is gone from `GET /api/v1/hub/apps`: an app that shows apps by id shouldn't expect `reviewer`.
- [ ] (12.61.0) A workout's effort can come from My SETSTRA (`effort_basis` "setstra" on `GET /api/v1/gym/sessions/{id}/effort`, `method` starting "setstra" on the session): show it as it is, never worked out again in the app.
- [ ] (12.37.0) SirisGym is now SETSTRA, and workouts are logged in Brad's own SETSTRA app (`bradmairs/setstra-siris`), which syncs to `POST /api/v1/gym/setstra/sync`. The SirisOS app can retire its gym logging: its native gym screens, the Watch workout and the gym Live Activity (SETSTRA has its own). Its web view already shows the SETSTRA overview. Keep `/api/v1/gym/sessions` and `/api/v1/gym/active` working for older app builds.
- [ ] (12.39.0) Year goals can come from My SETSTRA: `from_app` "setstra", `by` (YYYY-MM-DD) and `reps` on `GET /api/v1/goals`. Show "by <day> · from SETSTRA" on those goals, and say they're changed in SETSTRA.
- [ ] (12.39.1) `GET /api/v1/goals` has `later`: SETSTRA's lift goals due after the year asked for (year, id, title, by). A native goals screen should list them; the web view already does. Work no longer has the Timesheet notes card or the Friday timesheet notification.
- [ ] (12.39.2) Goals can have `from_app: "gym"` (set in Lift goals on the gym page) as well as `"setstra"`; `later` includes both. Show "from the gym page" on those.
- [ ] (12.40.0) The SirisAI screen has a new animated core (a neural sphere in HUD rings, in the accent colours) and the chat now follows replies to the end. Both are in the web view already; a native SirisAI or Siri screen could use the same look (states idle, listening, thinking, speaking).
- [ ] (12.41.0) Work trip odometer: `GET /api/v1/tax/car/odometer` says what to ask for (`ask.kind` start or end), `POST .../odometer/start` and `.../odometer/end` take `{km}`, `.../odometer/not-driving` skips the day. Notifications already reach the phone (keys `odometer:start:<date>`, `odometer:end:<date>`, url `/`). Natively: a number pad straight from the notification (a notification action with text input), and a "Start trip" / "Finish trip" App Intent for Siri ("Hey Siri, start my work trip at 81,000"). The notification half is in app 0.27.1; the App Intents are still to build.
- [ ] (12.42.0) Editing the car logbook: `PUT /api/v1/tax/car/trips/{id}` (date, start_km, end_km or km, destination, purpose), `PUT /api/v1/tax/car/readings/{id}` (date, km), `PUT /api/v1/tax/car/odometer/start` (km, date). A native trip list could swipe to edit.
- [ ] (12.42.1) SirisAI chat: the orb, the tap-to-talk hint and the learned-today chip stay pinned at the top while the conversation scrolls beneath them. The app's web view gets this already; a native SirisAI screen should keep its orb header fixed the same way.
- [ ] (12.43.0) SETSTRA Recovery: a List/Figure switch with a front and back body figure coloured by recovery (and, on Today, by the last 7 days' sets); tap a muscle for its numbers. The outlines are in `apps/web/src/screens/bodyFigure.ts`, the same as SETSTRA's `BodyFigure.swift`.
- [ ] (12.43.0) The "Protein and gym time" card is gone from SETSTRA's Today: drop it from the app too.
- [ ] (12.43.0) Lists cut short end with "Show N more" / "Show fewer" at the bottom instead of an "All" link at the top of the card; native lists should do the same.
- [ ] (12.43.0) `POST /api/v1/gym/setstra/sync` also takes merges, exercise and routine changes and deletes, measurements, niggles, cues and loading (My SETSTRA uses it; the SirisOS app needn't).
- [ ] (12.43.1) Pull to refresh is the page's own now: drop the web view's `UIRefreshControl` and its bounce, so the top bar and section tabs stay put and the app isn't reloaded.
- [ ] (12.44.0) Health → Sleep: the 8-hour plan card (`sleep_plan` in `GET /api/v1/health`: lights out, wake, last coffee, the week and month, change it with `PUT /api/v1/health/sleep-plan`), a "How rested you feel" card and "What's costing your sleep". Native would suit a Sleep screen.
- [ ] (12.44.0) Home: "How rested do you feel?" 1–5 each morning until noon (`POST /api/v1/health/rested` `{"rating": 4}`), then "Last coffee by …" until the cut-off. A widget or a notification action for the morning tap would make it quicker.
- [x] (12.44.0, app 0.15.0) Read more of Apple Health in `HealthSync.swift`: number of alcoholic beverages, and on iOS 18 sleeping breathing disturbances and State of Mind, for "what's costing your sleep".
- [ ] (12.44.0) Goals: two new measured kinds, `sleep_avg_h` and `rested_avg`, shown as averages (on track while at or above target).
- [ ] (12.45.0) Bedtime nudges arrive as `sirisai-bedtime:` keys with a "Going now" action (the inbox item's token), and each new one should replace the last (same `tag`). A Time Sensitive interruption level would let them through a Sleep Focus. The app marks them Time Sensitive (0.27.1), but iOS ignores that until Time Sensitive Notifications is turned on for the app's identifier at developer.apple.com and the entitlement is added back.
- [ ] (12.45.0) Notification settings: `channels` `{web, app}` in `GET /api/v1/push/smart`, set with `PUT /api/v1/push/smart/channels`. The app's own notification screen could show the "iPhone app" switch.
- [ ] (12.45.0) Habits: a goal (`goal_days`, `to_go`), an "Achieved" action (`PATCH {achieved: true}`) and the collapsed Achieved list (`achieved` in `GET /api/v1/mind/habits`), with "Keep going".
- [ ] (12.46.0) Voice: the Siris screen keeps listening after each answer until the conversation ends or you're quiet for 8 s (`ends_conversation` on the converse stream's final event). It's the web screen, so the app has it already; a native tap to talk (Siri, a widget, the Action button) should do the same. Keep the microphone allowed in the web view.
- [x] (12.47.0) The tab bar drawn by the app in Liquid Glass: the app sets `window.sirisosApp = {tabs: true}` before the page runs; the page then shows no bar and posts `{type: "tabs", tabs: [{to, label, symbol, badge?}], active, hidden}` whenever they change (`hidden` in a workout or while a sheet, dialog or the menu is open), and the app calls `window.sirisosTab(to)` on a tap: app 0.17.0
- [ ] (12.48.0) Goals tracked by a measure (`kind: "measure"`, with `measure`, `entry`, `per`, `total`, `days_gone`, `today_logged` and `source`) and the year's `measures`; `POST /api/v1/goals/suggest` {title} suggests how to track a goal; `POST /api/v1/goals/{id}/log?year=` {day, amount} ticks a day. The web goals screen covers it; a native goal tick or a Watch complication for "days this week" could use it
- [x] (12.49.0) Home Screen and Lock Screen widgets from `GET /api/v1/glance/app` (signed in as the device; `goals` added): app 0.18.0
- [x] (12.50.0) More widgets: `days`, `agenda`, `habit_list`, `gym_week` and `sleep_goal` in `GET /api/v1/glance/app`: app 0.19.0 (Sleep, Activity, Agenda, Habits and SirisGym widgets)
- [ ] (12.51.0) `GET /api/v1/health/rested` (`{date, available, today}`): a quick check for the morning "how rested do you feel?" question, without waiting on the Health overview. Gym recovery items may carry `from: "setstra"` and `outside` (the run or ride My SETSTRA counted). The iPhone app should also send sleep from every source (My SETSTRA counts the union) and resend about 120 days once, so SirisAI can work out past scores again
- [x] (12.52.0) Your year's goals: edit (pencil) and remove, and long goals wrap inside the card. In the web view already, so no app work: app 0.19.1
- [x] (12.53.0) Add a receipt by hand (Receipts and Things): `POST /api/v1/life/receipts`, a photo or PDF; what was bought goes into Things. In the web view already (the file picker offers the camera), so no app work: app 0.19.1
- [x] (12.54.0) Things show their receipt and can be given one (`POST /api/v1/life/things/{id}/receipt`); a 4-week month on weekly and fortnightly pay (`four_weeks` on budget income); the split between pays is exact (`split_lines`). All in the web view already, so no app work: app 0.19.1
- [x] (12.38.0) Work's Now tracker, one timer on the server for every device: `GET /api/v1/work/tracker` (running: what, code, project, started, elapsed_min, focus with ends; paused; recent; codewords), `POST /api/v1/work/tracker/start` `{text}` (also switches), `/pause`, `/resume`, `/stop`, `/keep` ("Still on X?": yes), `/focus` `{minutes|null}`. Wanted in the app: a Lock Screen and Dynamic Island Live Activity for what's running (name, code, a timer from `started`, focus countdown), a Home Screen quick action ("Switch task", with recent and codewords), Siri and Shortcuts ("Switch to pump station", "Stop the timer", "Pause for lunch"), and the Watch showing what's running with Switch, Pause and Stop (through the phone). The Work page posts `{type: "work"}` to the app's `sirisos` message handler after each tracker change, so the Live Activity can follow. The push "Still on X?" opens `/work?still=1`.: app 0.14.0 (the Live Activity with Pause and Stop, Siri's Switch task, Pause, Resume and Stop work, and the "Switch task" quick action; the Watch is still to come)
- [x] (12.55.0) Notifications are the app's: `POST /api/v1/push/app/test` sends this iPhone a test and answers `{sent, instant, detail}`, for a "Send a test" button in Settings. Send the APNs token (`PUT /api/v1/push/app`) on every launch, so one that was dropped comes back. Inbox → Notifications sends `{type: "settings"}` on the bridge to open the app's Settings; reply `true`. Web push no longer competes, so ask to turn notifications on once, after pairing.: app 0.20.0
- [x] (12.55.0) SirisTrails is now SirisTrail, in a new Fitness section with the Fitness tab. `GET /api/v1/home/where` has `person`, `people` and `problem`; picking them is in the web view.: app 0.20.0
- [x] (12.57.0) The SirisAI chat follows the newest message with the keyboard up, Send works with the keyboard up, and archived notes can be deleted (`GET /api/v1/brain/archived`). All in the web view, so no app work: app 0.20.0
- [x] (12.58.0) Server → Cron: the servers' cron jobs, added, changed and removed behind a 2FA code (`/api/v1/cron`). Shows in the web view; nothing to build.
- [ ] (12.59.0) Sleep debt is the hours owed against a target (7.5 h unless changed) over 14 nights, on Health → Sleep with its settings (target, and whether it counts in readiness): `GET`/`PUT /api/v1/health/sleep-debt` {target_h, in_readiness, updated_at}, the newer change wins. The app shows Health in its web view, so nothing to build unless a native screen shows sleep debt. My SETSTRA keeps the same settings in step through this route.
- [x] (12.59.2) The SirisAI message bar sits just above the app's own tab bar (the page is marked `native-tabs`); receipt photos open. In the web view; nothing to build.
- [x] (12.60.0) Delete on every Life Admin row (bills, trips, return windows, letters, receipts). In the web view; nothing to build.
- [ ] (12.62.0) Yesterday's tags with the morning How rested question (`GET`/`PUT /api/v1/health/tags`: each `{key, label, on, source}`, `source` "apple_health" when ticked from Health); "What your mornings say" (`rested_learning` in the health overview); readiness now by the sleep target and any sleep debt (no app change needed beyond showing the new part text).
- [x] (12.63.0) Failed changes say why at the bottom of the screen, buttons and small forms are restyled, two devices saving at once both keep their changes, and impossible dates get a 422. In the web view; the app's routes and fields are unchanged, so nothing to build.
- [ ] (12.64.0) Changes: 30 days of changes to every list, with undo (`GET /api/v1/changes`, `POST /api/v1/changes/{id}/undo`). It works in the app's web view now; a "shake to undo" could use the newest one.
- [ ] (12.65.0) Live updates: `GET /api/v1/live?since=<at>` (Server-Sent Events) says which lists changed: `{"lists": ["tasks"], "by": ["<client>"], "at": "…"}`, `["*"]` for everything. Native screens can hold it open while in front and fetch what they show again; send `X-Sirisos-Client` with writes to leave out your own.
- [x] (12.65.0) Several tasks at once: `POST /api/v1/tasks/many` `{ids, action: done|delete|move|area, until?, area?}` returns `undo`, an id for `POST /api/v1/changes/{id}/undo`. For an Edit mode on the native Tasks list.: app 0.21.0. The Tasks screen was taken out in 0.26.1; the Tasks widget still uses this.
- [x] (12.66.0) Car: `GET /api/v1/car` (what's due, rego, fuel use, costs), `POST /api/v1/car/fills` `{date, litres, amount, km?, full, where?}` and `POST /api/v1/car/work`. A quick "Fill-up" action (or App Intent) at the pump suits the phone best.: app 0.21.0 (a widget, and "Log fuel in SirisOS")
- [ ] (12.66.0) Report for the GP: `GET /api/v1/health/gp-report?start&end` to choose from, `POST` the same path for the PDF, to hand to the share sheet.
- [ ] (12.66.0) Year in review (`GET /api/v1/year-review?year=`) and running costs (`GET /api/v1/costs?year=`). Both work in the web view now.
- [ ] (12.67.0) Use of tools: anything saved through the API is counted by the server already. For native screens, send `POST /api/v1/features/seen` `{present: [], used: [ids]}` when one opens (`/health`, `/health?tab=Sleep`), and leave out whatever is in `removed_ids` from `GET /api/v1/features`.
- [x] (12.67.1) The Recovery card uses My SETSTRA's colours (mint, cyan, orange). In the web view; nothing to build.
- [x] (12.67.2) Pages fit a 320-point iPhone, and a broken card on the SETSTRA page is left out rather than the whole page. In the web view; nothing to build.
- [x] (12.67.3) SETSTRA's workout list, calendar and year answer faster. Same routes and answers; nothing to build.
- [x] (12.67.4) Good sessions, the review and the year answer faster. Same routes and answers; nothing to build.
- [ ] (12.67.5) When something fails to load, say so with Try again rather than showing an empty list, and never save a whole list (budget, routes, bins, times of day) that did not load first. Habits: past days as a tappable calendar. Sleep "need" is now called "target".
- [x] (12.68.0) Lift goals are one list with My SETSTRA (`reps` on `PUT /api/v1/gym/lift-goals`, optional), and workouts have `rating`. In the web view; nothing to build. My SETSTRA has its own side in setstra-siris.
- [x] (12.69.0) Energy is My SETSTRA's charge (`PUT /api/v1/health/charge/app`, sent by My SETSTRA). `energy` can also have `source`, `band` and `workouts`; every field it had is still there. In the web view; nothing to build.
- [x] (12.70.0) The daily brief shows the year's goals (`year_goals` on `GET /api/v1/brief`). In the web view; nothing to build.
- [x] (12.71.0) Photos, a typed weight and body fat, and My SETSTRA's own settings go both ways with My SETSTRA (`id` on `POST /api/v1/gym/photos`, `weight` and `body_fat` on measurements, both optional; `/api/v1/gym/setstra/app` is new). `trend` in `GET /api/v1/gym/body`'s `weight` is null for a typed one. In the web view; nothing to build.
- [x] (12.72.0) Reply to SirisAI on a card, and a switch for each background job. Both are web screens, so the app has them already. A native card or notification could reply with `POST /api/v1/assistant/chat/stream` and `card`: app 0.27.1 (typed in the notification)
- [ ] (12.73.0) The morning tags open and close, change by themselves, and offer one to try (`front`, `auto`, `suggest` and `removed` on `GET /api/v1/health/tags`; `PUT /api/v1/health/tags/list`). In the web view. The native How rested tags, if built, should show only `front` ones first. Nothing new to read from Apple Health.
- [x] (12.75.0) "How rested do you feel?" arrives as a notification with five buttons (`rested:<date>`, actions `rested-5` to `rested-1`), through the usual token and category. The app learns a category from the queue, so know this one from the start (`sirisos.rested-5.rested-4.rested-3.rested-2.rested-1`) or the first morning has no buttons.: app 0.21.0
- [x] (12.76.1) Green is SETSTRA's: #34E09C, from #16C784 to #9BFFD4 as a gradient: app 0.21.1
- [ ] (12.75.0) What's new after an update (`GET /api/v1/updates/new`, `POST /api/v1/updates/new/seen`). On Home in the web view already.
- [x] (12.76.2) Exercise search on the gym page takes any words in any order (web only, no route changed). In the web view already; My SETSTRA gets the same search with SETSTRA 0.89.1.
- [x] (12.93.0) Shoulders and forearms with the body measurements (`shoulders`, `forearm`, `left_forearm`, `right_forearm`; `setstra_sync` 5). In the web view; My SETSTRA sends them.
- [x] (12.77.0) My SETSTRA's left and right measurements, body goals and cm or inches are kept here (`setstra_sync` 4, `goals` on `GET /api/v1/gym/body`). The web view shows them; My SETSTRA sends them.
- [x] (12.78.0) Your week, together: recovery, training, sleep and measurements side by side, and what stands out (`GET /api/v1/health/week`), on Health's Today tab. In the web view; nothing to build.
- [x] (12.79.0) The electric toothbrush goal: goals can be tracked as a share of days or nights (`per: "share"`, `each`). The app sends toothbrushing from Apple Health since 0.22.0.
- [ ] (12.81.0) Plants (`/plants`): scan one, inside or outside, a watering cycle for each and a daily reminder. In the web view, and the reminder comes with "Watered" and "Soil's still damp" (`plants:<date>`, actions `done` and `snooze`). To build: the camera permission text should say it's for plants too (it only mentions receipts); and "Water the plants" could join the widgets (`GET /api/v1/plants`, `POST /api/v1/plants/watered` `{ids}`).
- [x] (12.80.0) What's new has pictures: `pictures` (`{name, alt}`) for each version in `GET /api/v1/updates/new`, from `GET /api/v1/updates/new/pictures/{name}`. On Home in the web view, so nothing to build.
- [x] (12.82.0) App 0.23.0: SirisGym is called SETSTRA wherever Brad sees it: the icon's quick action, the widgets, the Live Activity, Shortcuts and the Watch app. The menu's new Settings opens the app's own (`{type: "settings"}`, app 0.20 or later), so nothing to build for that.
- [x] (12.83.0) Server power on Status (`GET`/`POST /api/v1/server-power`, with a key from `POST /api/v1/cron/unlock`), and adding or removing a cron server (`POST /api/v1/cron/hosts` and `/hosts/remove`). Ask your life is on Timeline, and Weekly Review opens from Wrap Up. In the web view; nothing to build.
- [x] (12.84.0) The UPS on Status (`GET`, `PUT` and `DELETE /api/v1/ups`), and notifications when the power goes out, the battery is nearly out and the power's back (`ups:cut:`, `ups:low:`, `ups:back:`, topic `home`, marked high). In the web view; nothing to build.
- [ ] (12.85.0) Server buttons on Home and Status, and a prompt for SirisAI's PIN or a server's sudo password. In the web view already. A native button that runs a SirisAI card (`POST /api/v1/attention/{id}/act`) can now get a 403 starting `sudo_required` or `sudo_rejected`: show the first line after the mark, ask in a secure field, and send the same body again with `sudo_password` (keep the `pin`). Never store it. From a notification or the Watch, open the card instead.
- [x] (12.86.0) App 0.24.0: Last night's tags beside How rested (`night: true` on a tag, and a `night` line, in `GET /api/v1/health/tags`; SirisAI's next version). In the web view, and the app already sends the sleep stages they're read from, so there's no screen to build. The app sends the last 120 days again, once the server keeps `sleep_wakeups`, for older nights.
- [x] (12.87.0) Six widgets: Tasks, Energy, Plants, Bin night, How rested and Quick actions, from `task_list`, `energy`, `plants` and `bins` in `GET /api/v1/glance/app`. Built in app 0.25.0, with a second look for every widget (Bold black).
- [x] (12.88.0) App 0.26.0: What woke you (`GET /api/v1/health/woke`), shoes and boots (`/shoes`), the hot day plan (`GET /api/v1/hot-day`), plant check-ups with every photo kept, safe shutdown on the UPS card, and a shorter menu. All in the web view. New notifications: `plant-check:`, `shoes:` and `hot-day:` (no buttons). The camera permission text should mention plants. Older nights: once the server is on this version, send every night of sleep Apple Health has, not only the last 120 days. The shorter menu was taken out in 12.88.2.
- [x] (12.64.0) App 0.26.0: Health as its own screen (`GET /api/v1/health`), kept on the iPhone for when there's no connection; shake to undo (`GET /api/v1/changes?by=me`, `POST /changes/{id}/undo`). `/health` is the app's own page and `/health?view=…` stays the web's, as `/tasks` does. The Health screen was taken out in 0.26.1; shake to undo stays.
- [x] (12.88.2) App 0.26.1: Health and Tasks are SirisOS's own pages again (Brad's choice, 2026-12-25). Don't build native ones unless he asks.
- [x] (12.91.2) `/health` opened as a page is the Health screen, not the status check; app 0.28.1 opens a dropped page again. Its own calls to `/health` still get the check.
- [x] (12.91.0) Apple Reminders is the task list: read every list and `POST /api/v1/tasks/reminders/sync`, do the `ops` it answers with, and send again until there are none (`app/tasks/reminders.py` explains it); `POST /api/v1/tasks/reminders/lost` when iOS doesn't allow Reminders; `{type: "tasks"}` on the bridge after a task changes; a silent push with `sync: "reminders"`. Done in app 0.28.0.
- [x] (12.89.3) Sections open on their first tab after a full close, then on the tab last used. Nothing to build: the app's web view starts with an empty sessionStorage each time the app is opened, and a tab bar tap still sends the tab's own address.
- [x] (12.89.0) 24 more notifications, and typed answers. `PUT /api/v1/push/app` takes `replies: true` (the app's buttons can take text) and answers with `categories` (`[{id, actions: [{action, title, input?: {placeholder, button}}]}]`) to register at once; an item then has `category`, `topic` (group by it) and `timely` (Time Sensitive). `POST /api/v1/push/act` takes `text` for a button with `input`, signed in, and answers 422 with why when it won't do. Through Apple, a notification has `key`: send it to `POST /api/v1/push/act/opened` on a tap. Covers the notification parts of 12.41.0, 12.45.0 and 12.72.0 above.: app 0.27.1, except that `timely` waits for the entitlement (12.45.0 above)
- [x] (12.92.0) Alcohol, how rested you feel, symptoms, recent training, the HRV week and broken sleep count in readiness. Nothing to build in the SirisOS app: it shows the server's score and Health is a web page. My SETSTRA reads what's logged from `GET /api/v1/health/readiness/logged` and sends `base` and `drop` with its mornings (`PUT /readiness/app`).
- [ ] (12.93.2, SirisAI 4.92.0) New cards from SirisAI in the inbox: what it looked into for you (source `errands`, with the pages it used as links on their own lines), email nobody has answered (source `waiting`, with "Draft a follow-up"), and next week on Sundays (source `week`). They come through the inbox and notifications already, and "look into ... and get back to me", "who hasn't replied to me?" and "what does my week look like?" work in the chat. A native inbox should keep the line breaks and make the links tappable.
- [ ] (NEXT_VERSION, SirisAI 4.93.0) Sound levels, for the "Noisy evening" sleep tag: read `HKQuantityTypeIdentifier.environmentalAudioExposure` by the hour (`discreteAverage`, in `decibelAWeightedSoundPressureLevel`) and send it with the other metrics as `environmental_audio_exposure`, units `dBASPL`, dated at the start of each hour. Only 9pm to midnight is used. It needs that type added to the Health permission. Until it's sent, the tag is only ticked by tapping. Nine more tags come with it (`GET /api/v1/health/tags`): little REM, running warm, disturbed breathing and barely moved are ticked from what the app already sends; busy mind, sore or in pain, blocked nose, disturbed by someone and sleep aid are tapped. All in the web view.
- [ ] (NEXT_VERSION) Web addresses in an inbox card's text can be tapped. In the web view: they open outside the app, in Safari. A native inbox should link `http` and `https` addresses the same way.
