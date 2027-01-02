# SirisOS API

Interactive docs are served at `/docs` (OpenAPI at `/openapi.json`). Every
`/api/v1` route except sign-in needs `Authorization: Bearer <token>` from
`POST /api/v1/auth/login`.

## System

| Route | Purpose |
| --- | --- |
| `GET /` | Name and version |
| `GET /health` | Liveness (used by the container healthcheck) |
| `POST /api/v1/auth/login` | `{username, password}` → `{access_token, expires_in, username}` |
| `GET /api/v1/auth/me` | The signed-in user |

## Engineering module

| Route | Purpose |
| --- | --- |
| `GET /api/v1/engineering/sirishydro/evidence?question=&limit=` | Cited evidence from the standards library, plus an optional Ollama-synthesized answer |
| `GET /api/v1/engineering/sirishydro/history` · `DELETE …/history/{id}` | Past SirisHydro questions |
| `GET /api/v1/engineering/standards?query=&authority=&include_archived=&limit=` | Search documents and page text |
| `POST /api/v1/engineering/standards` (multipart) · `POST …/{id}/replace` | Upload a PDF / a new revision |
| `DELETE /api/v1/engineering/standards/{id}` · `POST …/{id}/restore` | Archive / restore |
| `GET /api/v1/engineering/standards/{id}/pages/{page}` · `GET …/{id}/file` | Indexed page text / the PDF |
| `GET, POST /api/v1/engineering/calculations` · `GET, DELETE …/{id}` | Saved calculator results |
| `GET, POST /api/v1/projects` · `GET, PATCH …/{id}` · `GET, PUT …/current` | Engineering projects and the current project |
| `GET, POST /api/v1/projects/{id}/relationships` · `DELETE …/{rid}` · `GET …/{id}/graph` | Links to calculations and standards |

Project links to knowledge notes made before ADR 106 are still listed;
new ones are refused (notes live in Siris).

## Hub (ADR 106)

All routes require the SirisOS bearer token.

| Route | Purpose |
| --- | --- |
| `GET /api/v1/hub/apps?widgets=&fresh=` | Every app tile: `id`, `name`, `category`, `icon`, `launch_url`, `configured`, `status {state, detail, latency_ms, version, checked_at}`, optional `widget` |
| `GET /api/v1/hub/apps/{id}` | One app with its widget |
| `GET /api/v1/hub/widgets` | Widgets for every reachable app: `{title, metrics[{label,value,tone}], items[{title,subtitle,url,tone}], empty, updated_at}`, or `{error}` |
| `POST /api/v1/assistant/chat/stream` | SirisAI `/siris/chat/stream`, relayed as Server-Sent Events |
| `POST /api/v1/assistant/chat/confirm/stream` | SirisAI tool confirmation, streamed |
| `GET /api/v1/assistant/conversations[/{id}]` | SirisAI conversation history |
| `GET /api/v1/assistant/hud` | SirisAI HUD summary |
| `GET /api/v1/brain/search?q=` · `GET /api/v1/brain/today` · `GET /api/v1/brain/insights?days=30` · `POST /api/v1/brain/capture` | Siris via SirisAI (insights: growth, topics, deadlines, overdue tasks, idle projects, links to make) |
| `POST /api/v1/brain/link` · `POST /api/v1/brain/not-related` · `POST /api/v1/brain/unlink` (`{a, b}`) | Link two notes, dismiss a suggestion, or disconnect two notes (never auto-linked again) |
| `POST /api/v1/brain/autolink` | Link the pairs the brain is confident about now, rather than at the nightly tidy |
| `GET /api/v1/brain/note?title=` | A note's links and backlinks |
| `POST /api/v1/brain/delete` (`{title, permanent?}`) · `POST /api/v1/brain/restore` · `POST /api/v1/brain/purge` (`{title}`) · `GET /api/v1/brain/deleted` | Delete a note (it leaves search, links and the map; links to it are removed; restorable unless `permanent`), put one back with its connections, remove a deleted one for good, or list deleted notes with `restorable` |
| `GET /api/v1/memories?query=&limit=` · `DELETE /api/v1/memories/{id}` | SirisAI's own memories (`id`, `content`, `created_at`, `recall_count`), and deleting one (no undo) |
| `GET /api/v1/brief?fresh=` | The daily brief (ADR 108): `greeting`, `headline[]`, `weather {now, today}`, `schedule[]`, `tasks[]`, `todo[]`, `email {unread, important[]}`, `health[]`, `home[]`, `apps_attention[]`, `year_goals {year, through_year, behind, on_track, done, total, more, goals[{title, value, target, unit, percent, state, step}]}` (null in guest mode or with no goals), `brain`, `news {topics[{topic, stories[{title, url, source, published, matches}]}], interests_from}`, `unavailable[]`, `status`. Cached 10 minutes |
| `GET /api/v1/brief/status` · `POST /api/v1/brief/dismiss` | `{date, show, dismissed_today, from, until}`: whether the brief should open itself now; dismiss it for today (all devices) |
| `GET /api/v1/search?q=` | Search everything (ADR 109): `{query, groups[{id, label, icon, best, hits[{title, subtitle, url, external, kind, app_id, score}]}], failed[], took_ms}`. Two characters minimum; each source has a 4 s timeout |
| `GET /api/v1/career` · `GET /api/v1/career/overview` | Career (ADR 111): `{document, overview}`. The document holds profile, pathways and steps, Stage 2 elements, evidence, goals and CPD records. The overview has CPD totals over the rolling 3 years, pathway progress, competency counts and gaps, goals and `next_steps` |
| `PUT /api/v1/career` | Save the profile, pathways, evidence and goals (never CPD) |
| `POST /api/v1/career/cpd/import` (multipart `file`) · `PUT /api/v1/career/cpd/{id}/category` | Import Engineers Australia's CPD export (CSV or .xlsx; re-importing never duplicates). Correct a guessed category (`null` restores the guess) |

`state` is `ok`, `degraded` (reachable, but wrong credentials or a missing
dependency such as an LLM), `down` (unreachable or timed out) or
`unconfigured`. Statuses and widgets are cached for 20 seconds; pass
`fresh=true` to bypass the cache.

## Every route

<!-- routes:start -->

Every route, generated from the app by `apps/backend/scripts/api_docs.py` (don't edit by hand).

### `/api/v1/access`

| Route | What it does |
| --- | --- |
| `GET /api/v1/access` |  |
| `GET /api/v1/access/stream` |  |

### `/api/v1/appliances`

| Route | What it does |
| --- | --- |
| `GET /api/v1/appliances` |  |

### `/api/v1/ask`

| Route | What it does |
| --- | --- |
| `POST /api/v1/ask` | Ask Siris from a Shortcut (11.16), with the Ask key in X-SirisOS-Key. Never approves anything. |
| `DELETE /api/v1/ask/key` |  |
| `GET /api/v1/ask/key` |  |
| `POST /api/v1/ask/key` | A new Ask key (11.16), shown once; the old one stops working. |

### `/api/v1/ask-your-life`

| Route | What it does |
| --- | --- |
| `POST /api/v1/ask-your-life` |  |

### `/api/v1/assistant`

| Route | What it does |
| --- | --- |
| `POST /api/v1/assistant/ask-later` | A question asked offline: SirisAI answers it in the background and the answer comes as a notification. |
| `GET /api/v1/assistant/asked` |  |
| `GET /api/v1/assistant/cameras/{camera}/latest.jpg` | The camera's latest frame, through SirisAI (which proxies Frigate), so neither Frigate nor the SirisAI key is exposed to the browser. |
| `POST /api/v1/assistant/cameras/{camera}/look` | SirisAI's vision model describes the camera's latest frame. |
| `POST /api/v1/assistant/chat/confirm/stream` |  |
| `POST /api/v1/assistant/chat/stream` | SirisAI's POST /siris/chat/stream, relayed as-is (Server-Sent Events). |
| `GET /api/v1/assistant/controls` |  |
| `POST /api/v1/assistant/controls/{entity_id}` | Garage doors and unlocking need {"confirmed": true}; SirisAI refuses otherwise. |
| `GET /api/v1/assistant/conversations` |  |
| `GET /api/v1/assistant/conversations/search` | Past conversations by words and dates, each with its title and summary (SirisAI 4.6). |
| `GET /api/v1/assistant/conversations/{conversation_id}` |  |
| `POST /api/v1/assistant/feedback` | "Not right" on SirisAI's last answer (10.01, SirisAI 7.17): SirisAI learns from it. |
| `GET /api/v1/assistant/hud` |  |
| `GET /api/v1/assistant/info` | Who SirisAI thinks is asking, whether guest mode is on, and which of its integrations are configured -- what the PWA shows and hides by. |
| `GET /api/v1/assistant/network` | UniFi's gateway, switches, access points and clients with live traffic (SirisAI 2.76), for the house view. |
| `GET /api/v1/assistant/planned` | What SirisAI has been asked to do: once at a time, once when something happens, or every time (12.94.0). |
| `DELETE /api/v1/assistant/planned/{plan_id}` |  |
| `PUT /api/v1/assistant/planned/{plan_id}` | Pause something that happens every time, or start it again. Answers with the whole list. |
| `GET /api/v1/assistant/protocols` | Every protocol with its steps, and what a step can do: the editor (SirisAI 2.91). |
| `POST /api/v1/assistant/protocols/undo` |  |
| `DELETE /api/v1/assistant/protocols/{name}` | Delete yours; a built-in you'd changed comes back. |
| `GET /api/v1/assistant/protocols/{name}` | What running the protocol would do right now, step by step. |
| `PUT /api/v1/assistant/protocols/{name}` | Make or change a protocol. SirisAI checks every step (only lights, switches, covers, locks, media, climate, scenes, notifications and guest mode can be set from here). |
| `POST /api/v1/assistant/protocols/{name}/run` | Runs only with {"confirmed": true}: protocols change locks, covers and modes. |
| `PUT /api/v1/assistant/protocols/{name}/switches` | 7.9: turn a protocol on or off (off: it never runs or gets offered), and its notifications (SirisAI 5.11). |
| `POST /api/v1/assistant/scenes/{scene_id}/run` |  |
| `GET /api/v1/assistant/tracking` | 8.4: what SirisAI watches (Docker's containers, tracked or not) and what it's been told to stop tracking (SirisAI 5.51). |
| `PUT /api/v1/assistant/tracking` | Stop tracking something removed on purpose (no more "it's down" alerts), or track it again. |
| `GET /api/v1/assistant/voice` | Whether SirisAI can hear (speech-to-text) and speak (text-to-speech). |
| `POST /api/v1/assistant/voice/converse` | SirisAI's POST /siris/voice/converse (one spoken turn), relayed as-is: newline-delimited JSON with the transcript, then each reply sentence with its audio, then a final event. It's the same conversation store as chat, so spoken turns feed Siris' nightly dream too. |
| `POST /api/v1/assistant/voice/speak` | Text read aloud in SirisAI's voice (9.53: the briefing card's "Read it to me"). 501 when SirisAI has no text-to-speech set up, so the phone can use its own voice. |
| `POST /api/v1/assistant/voice/transcribe` | Speech to text through SirisAI (for voice memos in quick capture). |
| `GET /api/v1/assistant/widgets` | Car, parcels, power, protocols (and the last run, for undo), cameras and what SirisAI did on its own today. |

### `/api/v1/attention`

| Route | What it does |
| --- | --- |
| `GET /api/v1/attention` |  |
| `GET /api/v1/attention/selftest` | This morning's self-test (7.0): what it found, for the Status page. |
| `GET /api/v1/attention/stream` | A snapshot of the whole inbox, then every change: SirisAI's feed is relayed live (its upserts and removals, ids prefixed), and SirisOS's own items are re-checked every minute (a new snapshot when they change). If SirisAI's stream drops, the relay reconnects after a pause. `max_events` (default 0 = forever) ends the stream after that many events. |
| `POST /api/v1/attention/{item_id}/act` |  |
| `POST /api/v1/attention/{item_id}/dismiss` |  |
| `POST /api/v1/attention/{item_id}/snooze` | Hide an inbox item until a time; it comes back by itself. |

### `/api/v1/auth`

| Route | What it does |
| --- | --- |
| `POST /api/v1/auth/login` |  |
| `GET /api/v1/auth/me` |  |
| `GET /api/v1/auth/passkeys` |  |
| `POST /api/v1/auth/passkeys/login` |  |
| `POST /api/v1/auth/passkeys/login/options` |  |
| `POST /api/v1/auth/passkeys/register` |  |
| `POST /api/v1/auth/passkeys/register/options` |  |
| `DELETE /api/v1/auth/passkeys/{cred_id}` |  |

### `/api/v1/away`

| Route | What it does |
| --- | --- |
| `GET /api/v1/away` |  |
| `POST /api/v1/away/done` |  |
| `POST /api/v1/away/touch` | The app is open (no summary showing): the clock starts again. |

### `/api/v1/backups`

| Route | What it does |
| --- | --- |
| `GET /api/v1/backups` |  |
| `POST /api/v1/backups` |  |
| `POST /api/v1/backups/check` | Check the newest backup would restore (8.9); weekly by itself. |
| `GET /api/v1/backups/{name}` |  |
| `POST /api/v1/backups/{name}/restore` |  |

### `/api/v1/batch`

| Route | What it does |
| --- | --- |
| `POST /api/v1/batch` | Several GETs at once: {"paths": [...]}. Each answer is a line, {"i", "status", "body"}, as it's ready. |

### `/api/v1/bedroom`

| Route | What it does |
| --- | --- |
| `GET /api/v1/bedroom` |  |
| `PUT /api/v1/bedroom` |  |

### `/api/v1/bins`

| Route | What it does |
| --- | --- |
| `GET /api/v1/bins` |  |
| `PUT /api/v1/bins` |  |

### `/api/v1/brain`

| Route | What it does |
| --- | --- |
| `GET /api/v1/brain/archived` | Every archived note, newest first, to look through and delete (12.57; SirisAI 4.57). |
| `POST /api/v1/brain/autolink` | Link the pairs the brain is confident about now, instead of at the nightly tidy. |
| `POST /api/v1/brain/capture` |  |
| `GET /api/v1/brain/debrief` | This week's Friday debrief: whether it's open, the GVW projects to pick from, and the CPEng question. |
| `POST /api/v1/brain/debrief` | File the debrief: on the project, the decision in the Decision Log, the lesson in Lessons Learned. |
| `POST /api/v1/brain/debrief/dismiss` | 10.33: nothing to add this week; the card stays away until next Friday (SirisAI 7.29). |
| `POST /api/v1/brain/delete` | Delete a note: it leaves search, links and the map. Restorable unless `permanent`. |
| `GET /api/v1/brain/deleted` | Deleted notes, newest first, and whether each can be restored. |
| `POST /api/v1/brain/done` | Tick an overdue task in its note, or (no task) mark a project finished. |
| `POST /api/v1/brain/edit` | Edit a note's text (7.2, SirisAI 4.4, engine 1.98). Refused if it changed since `version` was read. |
| `GET /api/v1/brain/inbox/count` | How many notes wait in the brain's inbox: all the tab bar's dot needs, without working out the insights. |
| `GET /api/v1/brain/insights` | How Siris is growing and what needs attention, worked out by the vault's engine. |
| `POST /api/v1/brain/link` | Accept a "could be linked" suggestion: the two notes are linked both ways. |
| `POST /api/v1/brain/looks-right` | Keep a link Siris made itself; it leaves the review list for good (11.5). |
| `GET /api/v1/brain/map.html` | Siris' living mind map, drawn fresh from the vault by SirisAI. The PWA renders it in a sandboxed iframe, so it never sees the SirisAI key. |
| `POST /api/v1/brain/not-related` | Dismiss a "could be linked" suggestion so it isn't suggested again. |
| `GET /api/v1/brain/note` | One note with its links and backlinks, to review or unlink its connections. |
| `GET /api/v1/brain/note/history` |  |
| `POST /api/v1/brain/note/restore` |  |
| `GET /api/v1/brain/picture` | 12.109.0: a picture in a note (`![[photo.jpg]]`), by the name or path the note gives it. Needs SirisAI 4.140.0. |
| `POST /api/v1/brain/purge` | Permanently remove a note that's already deleted. |
| `GET /api/v1/brain/recent` | The most recently updated Siris notes (titles), for Get ready for offline. |
| `POST /api/v1/brain/restore` | Undo a delete: the note returns where it was, with its connections. |
| `GET /api/v1/brain/review` | This week's notes to check (11.6.1): five picked each Sunday, the most connected unchecked notes Siris wrote, each with its card. Ones checked or put off leave it, and nothing new comes until next Sunday. |
| `POST /api/v1/brain/review/later` | "Not now" on the Is this right? card: off this week's card (it can come up another week). |
| `POST /api/v1/brain/reviewed` | Brad checked this note and it's right: it leaves the queue and Siris trusts it a little more. |
| `GET /api/v1/brain/search` |  |
| `POST /api/v1/brain/skip-link` | Skip a "could be linked" suggestion: off this week's list and not suggested again (11.5). |
| `GET /api/v1/brain/today` |  |
| `POST /api/v1/brain/unlink` | Disconnect two notes both ways; nothing automatic links them again. |

### `/api/v1/breach-watch`

| Route | What it does |
| --- | --- |
| `GET /api/v1/breach-watch` |  |
| `POST /api/v1/breach-watch/check` |  |
| `POST /api/v1/breach-watch/emails` |  |
| `POST /api/v1/breach-watch/emails/remove` |  |

### `/api/v1/brief`

| Route | What it does |
| --- | --- |
| `GET /api/v1/brief` |  |
| `POST /api/v1/brief/dismiss` |  |
| `GET /api/v1/brief/history` | Every kept brief (60 days), newest first: date, weekday and headline. |
| `GET /api/v1/brief/history/{day}` |  |
| `POST /api/v1/brief/news/forget` |  |
| `GET /api/v1/brief/news/learned` | 12.15: the interests the brief has learned from the stories you open (each opened twice or more). |
| `POST /api/v1/brief/news/opened` | 12.12: a story opened from the brief, so similar ones rank higher. |
| `GET /api/v1/brief/status` |  |

### `/api/v1/budget`

| Route | What it does |
| --- | --- |
| `GET /api/v1/budget` |  |
| `PUT /api/v1/budget` |  |
| `DELETE /api/v1/budget/accounts/{account_id}` |  |
| `PATCH /api/v1/budget/accounts/{account_id}` |  |
| `GET /api/v1/budget/actuals` |  |
| `POST /api/v1/budget/actuals/import` |  |
| `GET /api/v1/budget/actuals/imports` |  |
| `DELETE /api/v1/budget/actuals/imports/{import_id}` |  |
| `PUT /api/v1/budget/actuals/{tx_id}` |  |
| `GET /api/v1/budget/balances` |  |
| `POST /api/v1/budget/balances` |  |
| `GET /api/v1/budget/cashflow` |  |
| `GET /api/v1/budget/from-bills` | Each subscription or bill SirisAI found in email, as an expense line (renewals are taken as monthly unless the email says yearly). |
| `GET /api/v1/budget/pay-days` |  |
| `GET /api/v1/budget/recurring` |  |
| `PUT /api/v1/budget/recurring/{rec_id}` |  |
| `GET /api/v1/budget/split` | The saved split between incomes, checked against today's budget (11.12). |
| `PUT /api/v1/budget/split` | Keep a split: worked out now, and checked against the budget from then on (11.12). |
| `POST /api/v1/budget/split/preview` | What a split would be, without keeping it (11.12). |
| `GET /api/v1/budget/suggestions` |  |
| `DELETE /api/v1/budget/tap-key` |  |
| `GET /api/v1/budget/tap-key` | Whether the Apple Pay Shortcut has a key, and how it's going this month. |
| `POST /api/v1/budget/tap-key` | A new key for the Apple Pay Shortcut, shown once (the old one stops). |

### `/api/v1/budget-tap`

| Route | What it does |
| --- | --- |
| `POST /api/v1/budget-tap` | From the Apple Pay Shortcut (11.17): no sign-in, its own key, and it can only add a spend. |

### `/api/v1/calendar`

| Route | What it does |
| --- | --- |
| `GET /api/v1/calendar` |  |

### `/api/v1/capture`

| Route | What it does |
| --- | --- |
| `POST /api/v1/capture/route` |  |
| `POST /api/v1/capture/undo` |  |

### `/api/v1/car`

| Route | What it does |
| --- | --- |
| `GET /api/v1/car` |  |
| `POST /api/v1/car/fills` |  |
| `DELETE /api/v1/car/fills/{fill_id}` |  |
| `PUT /api/v1/car/fills/{fill_id}` |  |
| `PUT /api/v1/car/settings` |  |
| `POST /api/v1/car/work` |  |
| `DELETE /api/v1/car/work/{work_id}` |  |

### `/api/v1/career`

| Route | What it does |
| --- | --- |
| `GET /api/v1/career` |  |
| `PUT /api/v1/career` |  |
| `GET /api/v1/career/application` | The three forms, your answers so far and what's left. |
| `PUT /api/v1/career/application` |  |
| `GET /api/v1/career/application/draft/cpd/{question_id}` | A starting answer from your CPD records for one questionnaire question. |
| `GET /api/v1/career/application/draft/element/{element_id}` | A Part 3 comment started from your latest evidence for the element. |
| `DELETE /api/v1/career/application/{doc_id}/file` |  |
| `GET /api/v1/career/application/{doc_id}/file` |  |
| `POST /api/v1/career/application/{doc_id}/file` | Your filled-in copy of a form (PDF or Word), kept with the career file. |
| `GET /api/v1/career/claims` | Each Stage 2 element with the evidence tagged to it, for drafting claims. |
| `GET /api/v1/career/claims/{element_id}` | The structured draft, plus first-person prose from the local model when asked for and available. |
| `POST /api/v1/career/claims/{element_id}/save` | Into Siris (through SirisAI), titled per element so saving again adds to the same note instead of making another. |
| `POST /api/v1/career/cpd/import` |  |
| `GET /api/v1/career/cpd/plan` | CPD pacing for the next 12 months, with what to look for where you're behind, and matching SirisLearn courses when SirisLearn is connected. |
| `GET /api/v1/career/cpd/suggestions` | Calendar events from the last and next 30 days that look like CPD and aren't logged in Engineers Australia yet. |
| `POST /api/v1/career/cpd/suggestions/{key}` | Logged in Engineers Australia, or not CPD: either way, stop suggesting it. |
| `PUT /api/v1/career/cpd/{record_id}/category` | Correct a guessed category (null puts the guess back). Survives re-imports. |
| `GET /api/v1/career/overview` |  |

### `/api/v1/catchups`

| Route | What it does |
| --- | --- |
| `GET /api/v1/catchups` |  |
| `PUT /api/v1/catchups/{person_id}` |  |
| `POST /api/v1/catchups/{person_id}/done` |  |

### `/api/v1/changes`

| Route | What it does |
| --- | --- |
| `GET /api/v1/changes` |  |
| `POST /api/v1/changes/{change_id}/undo` |  |

### `/api/v1/command`

| Route | What it does |
| --- | --- |
| `POST /api/v1/command` |  |

### `/api/v1/costs`

| Route | What it does |
| --- | --- |
| `GET /api/v1/costs` |  |
| `POST /api/v1/costs/bills` |  |
| `DELETE /api/v1/costs/bills/{bill_id}` |  |
| `PUT /api/v1/costs/bills/{bill_id}` |  |
| `PUT /api/v1/costs/company` |  |

### `/api/v1/cron`

| Route | What it does |
| --- | --- |
| `GET /api/v1/cron` |  |
| `POST /api/v1/cron/edit` |  |
| `POST /api/v1/cron/hosts` |  |
| `POST /api/v1/cron/hosts/remove` |  |
| `POST /api/v1/cron/preview` |  |
| `POST /api/v1/cron/unlock` |  |

### `/api/v1/decisions`

| Route | What it does |
| --- | --- |
| `POST /api/v1/decisions/answer` |  |
| `GET /api/v1/decisions/follow-ups` |  |
| `POST /api/v1/decisions/later` |  |

### `/api/v1/devices`

| Route | What it does |
| --- | --- |
| `GET /api/v1/devices` |  |
| `POST /api/v1/devices/claim` |  |
| `DELETE /api/v1/devices/pair` |  |
| `POST /api/v1/devices/pair` |  |
| `POST /api/v1/devices/session` |  |
| `DELETE /api/v1/devices/{device_id}` |  |

### `/api/v1/done-for-you`

| Route | What it does |
| --- | --- |
| `GET /api/v1/done-for-you` |  |
| `POST /api/v1/done-for-you/undo` |  |

### `/api/v1/energy`

| Route | What it does |
| --- | --- |
| `GET /api/v1/energy/story` |  |

### `/api/v1/engineering`

| Route | What it does |
| --- | --- |
| `GET /api/v1/engineering/calculations` |  |
| `POST /api/v1/engineering/calculations` |  |
| `DELETE /api/v1/engineering/calculations/{calculation_id}` |  |
| `GET /api/v1/engineering/calculations/{calculation_id}` |  |
| `POST /api/v1/engineering/calculations/{calculation_id}/check` | 11.19: mark a calculation as checked (by whom, today), or clear it with an empty name. |
| `GET /api/v1/engineering/calculations/{calculation_id}/pdf` |  |
| `GET /api/v1/engineering/calculators` |  |
| `POST /api/v1/engineering/calculators/{calculator_id}/run` |  |
| `GET /api/v1/engineering/minutes` |  |
| `POST /api/v1/engineering/minutes` |  |
| `DELETE /api/v1/engineering/minutes/{mid}` |  |
| `GET /api/v1/engineering/minutes/{mid}` |  |
| `PATCH /api/v1/engineering/minutes/{mid}` |  |
| `GET /api/v1/engineering/minutes/{mid}/docx` |  |
| `POST /api/v1/engineering/minutes/{mid}/learn` |  |
| `GET /api/v1/engineering/minutes/{mid}/link` |  |
| `POST /api/v1/engineering/minutes/{mid}/redo` |  |
| `GET /api/v1/engineering/sirishydro/evidence` |  |
| `GET /api/v1/engineering/sirishydro/history` |  |
| `DELETE /api/v1/engineering/sirishydro/history/{record_id}` |  |
| `GET /api/v1/engineering/standards` |  |
| `POST /api/v1/engineering/standards` |  |
| `GET /api/v1/engineering/standards/file-link` |  |
| `GET /api/v1/engineering/standards/updates` | 11.21: when the library was last checked for new versions, what changed, and what couldn't be checked. |
| `POST /api/v1/engineering/standards/updates/check` |  |
| `DELETE /api/v1/engineering/standards/{document_id}` |  |
| `PATCH /api/v1/engineering/standards/{document_id}` |  |
| `GET /api/v1/engineering/standards/{document_id}/file` |  |
| `GET /api/v1/engineering/standards/{document_id}/pages/{page}` |  |
| `POST /api/v1/engineering/standards/{document_id}/replace` |  |
| `POST /api/v1/engineering/standards/{document_id}/restore` |  |

### `/api/v1/facts`

| Route | What it does |
| --- | --- |
| `GET /api/v1/facts` |  |

### `/api/v1/features`

| Route | What it does |
| --- | --- |
| `GET /api/v1/features` |  |
| `POST /api/v1/features/decide` |  |
| `GET /api/v1/features/parts` |  |
| `POST /api/v1/features/seen` |  |

### `/api/v1/fitness`

| Route | What it does |
| --- | --- |
| `GET /api/v1/fitness` |  |
| `PUT /api/v1/fitness/goal` |  |

### `/api/v1/fuel`

| Route | What it does |
| --- | --- |
| `GET /api/v1/fuel` |  |
| `PUT /api/v1/fuel/settings` |  |

### `/api/v1/garden`

| Route | What it does |
| --- | --- |
| `GET /api/v1/garden` |  |
| `PUT /api/v1/garden` |  |
| `POST /api/v1/garden/watered` |  |

### `/api/v1/gifts`

| Route | What it does |
| --- | --- |
| `GET /api/v1/gifts` |  |
| `POST /api/v1/gifts/birthday` |  |
| `POST /api/v1/gifts/given` |  |
| `POST /api/v1/gifts/ideas` |  |
| `POST /api/v1/gifts/remove` |  |

### `/api/v1/glance`

| Route | What it does |
| --- | --- |
| `GET /api/v1/glance` |  |
| `GET /api/v1/glance/app` | 12.49: the iPhone app's Home Screen and Lock Screen widgets. No widget key: the app signs in as its device. |
| `DELETE /api/v1/glance/key` |  |
| `GET /api/v1/glance/key` |  |
| `POST /api/v1/glance/key` |  |

### `/api/v1/goals`

| Route | What it does |
| --- | --- |
| `GET /api/v1/goals` |  |
| `POST /api/v1/goals` |  |
| `GET /api/v1/goals/categories` |  |
| `GET /api/v1/goals/prompt` |  |
| `POST /api/v1/goals/review` |  |
| `POST /api/v1/goals/set` |  |
| `PUT /api/v1/goals/setstra` | 12.39: My SETSTRA's lift goals, all of them each time; the yearly goals are made to match. |
| `GET /api/v1/goals/steer` |  |
| `POST /api/v1/goals/suggest` | 12.48: how a goal could be tracked, its target and its category. |
| `DELETE /api/v1/goals/{goal_id}` |  |
| `PATCH /api/v1/goals/{goal_id}` |  |
| `POST /api/v1/goals/{goal_id}/log` |  |

### `/api/v1/gym`

| Route | What it does |
| --- | --- |
| `GET /api/v1/gym` |  |
| `DELETE /api/v1/gym/active` |  |
| `GET /api/v1/gym/active` | The workout in progress, if any (12.26): the same one on the phone, the PC and the Watch. |
| `PUT /api/v1/gym/active` |  |
| `PUT /api/v1/gym/active/vitals` | Live heart rate and calories from the Watch, sent on by the iPhone every few seconds. Kept in memory only. |
| `GET /api/v1/gym/anatomy` | The main muscle and helpers an exercise's name says (9.44), to fill the new-exercise form. |
| `GET /api/v1/gym/backups` |  |
| `POST /api/v1/gym/backups/restore` |  |
| `GET /api/v1/gym/body` |  |
| `POST /api/v1/gym/builder` | A routine drafted from a goal, to edit and save (it isn't saved here). |
| `POST /api/v1/gym/cleanup` | Take out exercises with nothing logged (6.95): empty entries in workouts, and your own exercises with no data that no routine uses. Workouts themselves are kept; a copy of gym.json is saved first. |
| `GET /api/v1/gym/coach` | The week's one or two changes, from SirisAI (training, sleep, recovery, protein). Nothing when it isn't connected. |
| `POST /api/v1/gym/deload` | Start (or end) a deload week: half the sets, 10% lighter, no records. |
| `GET /api/v1/gym/duplicates` |  |
| `POST /api/v1/gym/duplicates/dismiss` | These two aren't the same (8.6): they won't be suggested as a pair again. |
| `POST /api/v1/gym/effort/refresh` |  |
| `GET /api/v1/gym/exercise-fixes` |  |
| `POST /api/v1/gym/exercise-fixes` | Apply the suggested tidy-up to these exercises (a copy of the file first), or say they're right as they are. |
| `POST /api/v1/gym/exercises` |  |
| `DELETE /api/v1/gym/exercises/{exercise_id}` |  |
| `GET /api/v1/gym/exercises/{exercise_id}` |  |
| `PUT /api/v1/gym/exercises/{exercise_id}` | Change one of your own exercises (8.7). Its sets stay as they are. |
| `PUT /api/v1/gym/exercises/{exercise_id}/cues` | Your form cues for an exercise (8.8); empty puts back the built-in ones, if it has any. |
| `GET /api/v1/gym/exercises/{exercise_id}/image` | 9.7: the exercise's picture: your photo, or the library's start (frame 0) or end (frame 1) of the movement. |
| `PUT /api/v1/gym/exercises/{exercise_id}/image` | 9.7: a different library picture, no picture, or (neither) back to the automatic one. |
| `PUT /api/v1/gym/exercises/{exercise_id}/loading` | 9.6: say an exercise is assisted (the weight is help: less is harder) or done one side at a time (volume counts both sides). Works for built-in exercises too; it's worked out from the name until you do. |
| `POST /api/v1/gym/exercises/{exercise_id}/photo` | 9.7: your own picture for an exercise (the machine at your gym, say). Kept on your server, and in My SETSTRA (12.71). |
| `GET /api/v1/gym/export.csv` | Every set ever logged, one row each, in kg, km and seconds (7.1). |
| `GET /api/v1/gym/export.json` |  |
| `GET /api/v1/gym/good-sessions` | 9.6: what goes with your best and worst sessions: sleep, resting heart rate, time of day, caffeine. |
| `POST /api/v1/gym/gyms/{gym_id}/swaps` | Remember that this gym needs `into` instead of `source` (8.8), or forget it. |
| `GET /api/v1/gym/heatmap` |  |
| `GET /api/v1/gym/image-search` | 9.7: pictures in the library to choose from. |
| `POST /api/v1/gym/import` |  |
| `GET /api/v1/gym/last` | What you lifted last time for each exercise (9.0): its working sets and the day. For an empty workout, an exercise added mid-workout or a swap, which have no plan to bring last time with them. `exclude` leaves out the workout being edited. |
| `PUT /api/v1/gym/lift-goals` |  |
| `GET /api/v1/gym/links` |  |
| `POST /api/v1/gym/links` | Point the routine's exercise at the one your history is under (8.7), or say it's different. |
| `POST /api/v1/gym/measurements` |  |
| `DELETE /api/v1/gym/measurements/{measurement_id}` |  |
| `POST /api/v1/gym/merge` | Merge one of your exercises into another; a copy of the file is kept first. |
| `GET /api/v1/gym/merges` |  |
| `POST /api/v1/gym/merges/{merge_id}/undo` | Unmerge (8.6): the exercise and its sets come back. A copy of the file is kept first. |
| `POST /api/v1/gym/missed` |  |
| `GET /api/v1/gym/morning` | The morning card: today's workout and readiness, and what it takes to start it. |
| `GET /api/v1/gym/muscle-trends` |  |
| `GET /api/v1/gym/next-block` |  |
| `POST /api/v1/gym/next-block` | Make the accepted changes and start the next block today. A copy of the file is kept first. |
| `GET /api/v1/gym/niggles` |  |
| `POST /api/v1/gym/niggles` |  |
| `POST /api/v1/gym/niggles/{niggle_id}/healed` |  |
| `POST /api/v1/gym/note-actions/{action_id}` | Do what a session note suggested, or leave it (11.14). |
| `POST /api/v1/gym/photos` | 12.71: `id` is My SETSTRA's own for the photo, so sending one again never doubles it. |
| `DELETE /api/v1/gym/photos/{photo_id}` |  |
| `GET /api/v1/gym/photos/{photo_id}` |  |
| `GET /api/v1/gym/plan` |  |
| `POST /api/v1/gym/plateaus/{exercise_id}` |  |
| `GET /api/v1/gym/plates` |  |
| `GET /api/v1/gym/protein` | Today's protein against a target from your bodyweight (Apple Health, via SirisAI) and whether you trained. |
| `DELETE /api/v1/gym/rest` |  |
| `POST /api/v1/gym/rest` | A push when the rest is over (6.9), so the phone can be locked between sets. A new rest replaces the last. |
| `POST /api/v1/gym/routines` |  |
| `DELETE /api/v1/gym/routines/{routine_id}` |  |
| `PUT /api/v1/gym/routines/{routine_id}` |  |
| `POST /api/v1/gym/running/move` |  |
| `POST /api/v1/gym/schedule` | A gym slot in the calendar (6.93): the first free gap that day (early, lunch, after work, then any time), shown first (dry_run) and added on a second tap, through SirisAI's calendar. |
| `GET /api/v1/gym/sessions` |  |
| `POST /api/v1/gym/sessions` |  |
| `DELETE /api/v1/gym/sessions/{session_id}` |  |
| `GET /api/v1/gym/sessions/{session_id}` | One workout in full. `watch=false` skips finding its Watch workout (SirisAI asks that way: it has the heart rate itself, and the lookup would call back into it). |
| `GET /api/v1/gym/sessions/{session_id}/effort` | The Watch's heart rate lined up with each set, and the effort per exercise, from SirisAI (6.96, SirisAI 4.28). |
| `POST /api/v1/gym/sessions/{session_id}/feel` |  |
| `PUT /api/v1/gym/sessions/{session_id}/note` | A note on a finished workout (11.14), read at once for what it asks; the local model reads it too, after. |
| `POST /api/v1/gym/sessions/{session_id}/review` | Your call on an imported day too big to be one workout. It's never deleted: "real" counts it, "wrong" keeps it out. |
| `PUT /api/v1/gym/sessions/{session_id}/sets` | Correct one exercise's working sets in a saved workout (8.7), in order, e.g. a 210 kg squat that was 21 or 70. Warm-ups and the rest of the workout stay as they were. |
| `GET /api/v1/gym/setstra/app` | 12.71: how My SETSTRA looks and works on the iPhone, as it last sent it. Empty until it has. |
| `PUT /api/v1/gym/setstra/app` | 12.71: change some of them here; My SETSTRA takes them when it next comes forward. |
| `PUT /api/v1/gym/setstra/recovery` | 12.51: My SETSTRA's recovery for each muscle, so the SETSTRA page shows the same as the app. |
| `POST /api/v1/gym/setstra/sync` | 12.37: SETSTRA's workouts and your exercises, saved by id (app/gym/setstra.py), then sent to SirisAI. |
| `PUT /api/v1/gym/settings` |  |
| `GET /api/v1/gym/sirisai` |  |
| `POST /api/v1/gym/sirisai/send` | 12.35: send the waiting workouts now, rather than at the next five-minute try. |
| `GET /api/v1/gym/smart` | Plateaus, weak spots, lift goals, the week with running, a missed workout and yesterday's soreness. |
| `POST /api/v1/gym/soreness` |  |
| `GET /api/v1/gym/strength` |  |
| `GET /api/v1/gym/swap` |  |
| `GET /api/v1/gym/templates` |  |
| `GET /api/v1/gym/videos` |  |
| `POST /api/v1/gym/videos` |  |
| `DELETE /api/v1/gym/videos/{video_id}` |  |
| `GET /api/v1/gym/videos/{video_id}` |  |
| `DELETE /api/v1/gym/voice-key` |  |
| `POST /api/v1/gym/voice-key` | A new key for the Siri Shortcut (8.8), shown this once. Any old one stops working. |
| `GET /api/v1/gym/voice-log` |  |
| `POST /api/v1/gym/voice-log/ack` |  |
| `GET /api/v1/gym/warmups` |  |
| `GET /api/v1/gym/year` |  |

### `/api/v1/gym-voice`

| Route | What it does |
| --- | --- |
| `POST /api/v1/gym-voice/log` |  |

### `/api/v1/handbook`

| Route | What it does |
| --- | --- |
| `GET /api/v1/handbook` | Your own handbook commands. |
| `POST /api/v1/handbook` | Add a command of your own to the handbook. |
| `DELETE /api/v1/handbook/{entry_id}` | Take one of your commands out of the handbook. |
| `PATCH /api/v1/handbook/{entry_id}` | Change one of your handbook commands. |

### `/api/v1/health`

| Route | What it does |
| --- | --- |
| `GET /api/v1/health` |  |
| `POST /api/v1/health/apple-export` |  |
| `PUT /api/v1/health/charge/app` | 12.69: My SETSTRA's charge today: where it started, when you woke and what each workout took. SirisAI counts Energy down from it by the app's own rule, so the two show the same number. |
| `DELETE /api/v1/health/data` |  |
| `GET /api/v1/health/export.csv` |  |
| `GET /api/v1/health/goals` |  |
| `POST /api/v1/health/goals` |  |
| `DELETE /api/v1/health/goals/{goal_id}` |  |
| `GET /api/v1/health/gp-report` |  |
| `POST /api/v1/health/gp-report` |  |
| `POST /api/v1/health/import` | Health Auto Export's JSON goes to SirisAI as it is (5.8): SirisAI 3.51 reads it and keeps everything (every metric, sleep, workouts) for the Health section, chat and voice. Anything else (a Shortcut's simple {date, metrics}) is passed on too. Every attempt is logged, with the reason when it fails, for the Training page. |
| `POST /api/v1/health/import/app` | 12.24: the SirisOS iPhone app reads HealthKit itself and sends it here with its device session, in Health Auto Export's JSON (hours of whole days, sleep segments, workouts with heart rate), so it goes the same way as an export: walks to SirisTrail, the rest to SirisAI. Kept as source "sirisos", after Health Auto Export in SirisAI's SIRISAI_HEALTH_SOURCE_PRIORITY, so turning that app off is what makes the iPhone app the source. |
| `POST /api/v1/health/import/key` |  |
| `GET /api/v1/health/import/status` |  |
| `POST /api/v1/health/import/test` | Test the sync (6.93): a small Health Auto Export-shaped sample for this hour goes the same way a phone's export would, to SirisAI as a dry run (nothing is kept), and comes back with what it read. |
| `POST /api/v1/health/log` |  |
| `POST /api/v1/health/meal` |  |
| `DELETE /api/v1/health/notes/{note_id}` | 12.92.0: take back a symptom or another health note logged by mistake. |
| `PUT /api/v1/health/readiness/app` | 12.62: My SETSTRA's kept readiness mornings. SirisAI uses them as they are, so SirisOS shows the very score the app does (they differed by a few points when each worked it out from its own copy of Apple Health). |
| `GET /api/v1/health/readiness/logged` | 12.92.0: what you logged that counts in readiness, by morning: drinks the evening before, how rested you felt, and how far a symptom holds the score (never its words). My SETSTRA puts it on its own mornings, so the two agree. |
| `GET /api/v1/health/report` |  |
| `GET /api/v1/health/rested` | 12.51: today's "how rested?" rating, or null: what Home's morning question goes on. It used to wait for the whole Health overview, the slowest thing SirisOS asks SirisAI for, and when that was slow or came back without the sleep plan the question never showed. This is one day of the daily records: a quick read. |
| `POST /api/v1/health/rested` | This morning's "how rested do you feel?" (1-5, 20% a step). |
| `GET /api/v1/health/rested/year` | 12.109.0: How rested you feel, averaged from 1 January to today: the same figure the year's rested goal goes by. |
| `GET /api/v1/health/sleep-debt` | 12.59: the sleep debt settings, kept by SirisAI: target_h (the hours a night it's counted against, 7.5 unless changed), in_readiness (whether it counts against readiness) and updated_at. My SETSTRA reads them to stay in step. |
| `PUT /api/v1/health/sleep-debt` | 12.59: change the sleep debt settings, from Settings here or from My SETSTRA (which sends when it changed them, `updated_at`): the newer change wins, and SirisAI scores every kept readiness morning again. |
| `PUT /api/v1/health/sleep-plan` | Turn the 8-hour plan on or off, or change its target or wake-up time (SirisAI keeps it). |
| `GET /api/v1/health/sources` | The data inspector (6.93): each metric that day, every source's value and which one counts (from SirisAI 4.17). |
| `GET /api/v1/health/tags` | 12.62: an evening's tags, yesterday's by default: each {key, label, on, source}, where source is "you", "apple_health" (ticked from what the iPhone sent) or null. 12.73: `front` tags show before you open the rest, `suggest` is one to try and `removed` the ones that went. |
| `PUT /api/v1/health/tags` | 12.62: set an evening's tags. SirisAI weighs them against the next night's sleep, readiness and How rested. |
| `GET /api/v1/health/tags/history` | 12.101.0: earlier evenings, newest first, each with its tags, the hours slept, readiness and how rested you felt. `first` is the earliest one that can be looked at and changed. |
| `PUT /api/v1/health/tags/list` | 12.73: add a tag to the ones you're asked about, or turn a suggested one down so it's never offered again. |
| `GET /api/v1/health/today` |  |
| `GET /api/v1/health/week` | 12.78.0: your week, together (app/health/week.py). `ask` says SirisAI can be asked about it. |
| `GET /api/v1/health/woke` | 12.88.0: the times you woke against the bedroom's temperature, noise and movement: `causes` with how often each was there when you woke and when you didn't, the last nights' wake-ups, and the sensors chosen and to choose from. |
| `PUT /api/v1/health/woke/sensors` | 12.88.0: which Home Assistant sensors are the bedroom's. |

### `/api/v1/history`

| Route | What it does |
| --- | --- |
| `GET /api/v1/history` |  |
| `POST /api/v1/history/{change_id}/undo` |  |

### `/api/v1/home`

| Route | What it does |
| --- | --- |
| `GET /api/v1/home/context` | What part of the day it is (and whether anyone's home), so Home can put the right things first: morning, work, evening, night or weekend. |
| `GET /api/v1/home/layout` |  |
| `PUT /api/v1/home/layout` |  |
| `GET /api/v1/home/schedule` |  |
| `PUT /api/v1/home/schedule` |  |
| `GET /api/v1/home/usage` |  |
| `POST /api/v1/home/usage` |  |
| `PUT /api/v1/home/usage` |  |
| `PUT /api/v1/home/usage/menu` | 11.11: the sections the side menu leaves out (Home can't be). |
| `GET /api/v1/home/watch` |  |
| `POST /api/v1/home/watch/normal` |  |
| `GET /api/v1/home/where` | 12.31: Home Assistant's zones (from SirisAI 4.45's whereabouts), the ones you picked as the gym and work, and where you are now. |
| `PUT /api/v1/home/where` |  |

### `/api/v1/homelab`

| Route | What it does |
| --- | --- |
| `GET /api/v1/homelab` |  |
| `POST /api/v1/homelab` |  |
| `DELETE /api/v1/homelab/{node_id:path}` |  |
| `PATCH /api/v1/homelab/{node_id:path}` |  |

### `/api/v1/hot-day`

| Route | What it does |
| --- | --- |
| `GET /api/v1/hot-day` |  |
| `PUT /api/v1/hot-day` |  |

### `/api/v1/house`

| Route | What it does |
| --- | --- |
| `PUT /api/v1/house/address` |  |
| `GET /api/v1/house/placements` |  |
| `PUT /api/v1/house/placements` |  |

### `/api/v1/hub`

| Route | What it does |
| --- | --- |
| `GET /api/v1/hub/apps` |  |
| `GET /api/v1/hub/apps/{app_id}` |  |
| `GET /api/v1/hub/status` | Every configured app's health now and over the last 24 hours and 7 days. |
| `GET /api/v1/hub/upkeep` | Backups, a waiting SirisAI update and certificate expiry, for System status (3.6). |
| `POST /api/v1/hub/upkeep/check` | Ask SirisAI to look for a new release now. |
| `POST /api/v1/hub/upkeep/update` | Update both apps now (6.4): asks SirisAI's updater (deploy/updater.sh) for the latest release; it rebuilds and restarts SirisAI and SirisOS, and rolls back on its own if they don't come back healthy. |
| `GET /api/v1/hub/widgets` |  |

### `/api/v1/jobs`

| Route | What it does |
| --- | --- |
| `GET /api/v1/jobs` |  |
| `GET /api/v1/jobs/feeds` |  |
| `PUT /api/v1/jobs/{job_id}` | Turn a background job off, or back on. It stays that way through restarts and updates. |

### `/api/v1/lab`

| Route | What it does |
| --- | --- |
| `GET /api/v1/lab/containers` |  |
| `POST /api/v1/lab/containers/check` |  |
| `GET /api/v1/lab/containers/history` | 11.19 (SirisAI 4.32): every update, roll-back and failure, with what each was on before, and the ones held back. |
| `POST /api/v1/lab/containers/update` |  |
| `POST /api/v1/lab/containers/{name}/{action}` | `roll-back`: back to the version before its last update, held there; `update`: update it now (and release it). |
| `GET /api/v1/lab/internet` |  |
| `PUT /api/v1/lab/internet/plan` |  |

### `/api/v1/life`

| Route | What it does |
| --- | --- |
| `GET /api/v1/life/bills` |  |
| `POST /api/v1/life/bills/scan` |  |
| `DELETE /api/v1/life/bills/{bill_id}` | 12.60 (SirisAI 4.61): deleted, and kept as removed so checking email again doesn't add it back. |
| `POST /api/v1/life/bills/{bill_id}/status` |  |
| `GET /api/v1/life/documents` |  |
| `POST /api/v1/life/documents` |  |
| `DELETE /api/v1/life/documents/{doc_id}` |  |
| `GET /api/v1/life/documents/{doc_id}` |  |
| `GET /api/v1/life/documents/{doc_id}/download` | 11.8.0: one receipt to save, named by date and who it's from (an email as a page that can't run anything). |
| `GET /api/v1/life/documents/{doc_id}/files/{name}` | A kept receipt's original (SirisAI 5.31). It came from an email, so the browser is told nothing in it may run. |
| `GET /api/v1/life/email` |  |
| `GET /api/v1/life/news` |  |
| `GET /api/v1/life/people` |  |
| `POST /api/v1/life/people` |  |
| `DELETE /api/v1/life/people/{person_id}` |  |
| `PUT /api/v1/life/people/{person_id}` |  |
| `GET /api/v1/life/people/{person_id}/gifts` |  |
| `POST /api/v1/life/receipts` | 12.53: a receipt added by hand (a photo or PDF). SirisAI keeps it and adds what was bought to Things. |
| `GET /api/v1/life/receipts/download` | 11.8.0: receipts as a zip (a search, a date range or chosen ids), each file named by date and who it's from, with receipts.csv listing them. |
| `GET /api/v1/life/reliability` |  |
| `GET /api/v1/life/speed` |  |
| `GET /api/v1/life/things` |  |
| `POST /api/v1/life/things` |  |
| `POST /api/v1/life/things/from-email` | Receipts in email are kept, and what was bought goes in Things (SirisAI 5.31). The local model reads up to 25 emails, so it can take a few minutes. |
| `DELETE /api/v1/life/things/{thing_id}` |  |
| `PUT /api/v1/life/things/{thing_id}` |  |
| `POST /api/v1/life/things/{thing_id}/receipt` | 12.54: a photo or PDF kept as this thing's receipt (SirisAI 4.55). One already kept is linked by PUT with document_id. |
| `GET /api/v1/life/travel` |  |
| `POST /api/v1/life/travel/away` |  |
| `POST /api/v1/life/travel/hide` | 12.60 (SirisAI 4.61): a trip from the calendar taken out of Life Admin. The calendar event isn't touched. |
| `GET /api/v1/life/trial` |  |
| `POST /api/v1/life/trial` |  |

### `/api/v1/links`

| Route | What it does |
| --- | --- |
| `GET /api/v1/links` |  |
| `PUT /api/v1/links` |  |
| `GET /api/v1/links/status` | {link id: {up, status, ms}} for every link. LAN apps often use self-signed certificates, so certificates aren't verified here. |

### `/api/v1/live`

| Route | What it does |
| --- | --- |
| `GET /api/v1/live` |  |

### `/api/v1/livecheck`

| Route | What it does |
| --- | --- |
| `GET /api/v1/livecheck` |  |
| `POST /api/v1/livecheck/run` |  |
| `POST /api/v1/livecheck/{check_id}` |  |

### `/api/v1/machine`

| Route | What it does |
| --- | --- |
| `GET /api/v1/machine` |  |

### `/api/v1/maintenance`

| Route | What it does |
| --- | --- |
| `GET /api/v1/maintenance` |  |
| `POST /api/v1/maintenance/appliances` |  |
| `DELETE /api/v1/maintenance/appliances/{appliance_id}` |  |
| `PATCH /api/v1/maintenance/appliances/{appliance_id}` |  |
| `GET /api/v1/maintenance/appliances/{appliance_id}/manual` |  |
| `POST /api/v1/maintenance/appliances/{appliance_id}/manual` |  |
| `POST /api/v1/maintenance/jobs` |  |
| `DELETE /api/v1/maintenance/jobs/{job_id}` |  |
| `PATCH /api/v1/maintenance/jobs/{job_id}` |  |
| `POST /api/v1/maintenance/jobs/{job_id}/done` |  |
| `POST /api/v1/maintenance/jobs/{job_id}/snooze` |  |
| `POST /api/v1/maintenance/manuals/ask` | Ask the uploaded manuals (6.4): {answer, sources: [{appliance, page, snippet}], note?}. |

### `/api/v1/meals`

| Route | What it does |
| --- | --- |
| `GET /api/v1/meals` |  |
| `GET /api/v1/meals/recipes` |  |
| `GET /api/v1/meals/shopping` |  |
| `POST /api/v1/meals/shopping` |  |
| `PUT /api/v1/meals/staples` |  |
| `GET /api/v1/meals/suggest` |  |
| `POST /api/v1/meals/suggest/accept` |  |
| `GET /api/v1/meals/tonight` | Tonight's dinner: Mealie's plan when it's set up (so one planned in Mealie shows too), else what was planned here. |
| `DELETE /api/v1/meals/{on}` |  |
| `PUT /api/v1/meals/{on}` |  |

### `/api/v1/memories`

| Route | What it does |
| --- | --- |
| `GET /api/v1/memories` | SirisAI's own memories (what `remember` saved), newest or best-matching first. |
| `GET /api/v1/memories/year-ago` |  |
| `DELETE /api/v1/memories/{memory_id}` | Delete one of SirisAI's memories. There's no undo. |
| `PUT /api/v1/memories/{memory_id}` | Correct one of SirisAI's memories (7.2, SirisAI 4.4). |

### `/api/v1/mind`

| Route | What it does |
| --- | --- |
| `GET /api/v1/mind` |  |
| `GET /api/v1/mind/clarity` |  |
| `POST /api/v1/mind/clarity/check` |  |
| `PUT /api/v1/mind/clarity/nudge` |  |
| `PUT /api/v1/mind/clarity/plan` |  |
| `POST /api/v1/mind/clarity/start` |  |
| `POST /api/v1/mind/clarity/urge` |  |
| `GET /api/v1/mind/habits` |  |
| `POST /api/v1/mind/habits` |  |
| `PATCH /api/v1/mind/habits/{habit_id}` |  |
| `POST /api/v1/mind/habits/{habit_id}/check` |  |
| `GET /api/v1/mind/journal` |  |
| `POST /api/v1/mind/journal` |  |
| `DELETE /api/v1/mind/journal/{entry_id}` |  |
| `POST /api/v1/mind/lock` |  |
| `POST /api/v1/mind/sessions` |  |
| `POST /api/v1/mind/unlock` |  |
| `POST /api/v1/mind/unlock/device` | 12.29: the iPhone app can't use a passkey inside its web view (that needs the server's domain tied to the app), so it checks Face ID itself and asks here. Only a paired device's own session can: a person's sign-in still needs the passkey, and unpairing the iPhone stops it at once. |
| `POST /api/v1/mind/unlock/options` |  |

### `/api/v1/netwatch`

| Route | What it does |
| --- | --- |
| `GET /api/v1/netwatch` |  |
| `PATCH /api/v1/netwatch/{node_id}` | Name it (in UniFi too, 12.98.1), say whose it is and what it is (6.2); its room comes from the 3D house. |
| `POST /api/v1/netwatch/{node_id}/block` |  |
| `POST /api/v1/netwatch/{node_id}/important` |  |
| `POST /api/v1/netwatch/{node_id}/trust` |  |

### `/api/v1/patterns`

| Route | What it does |
| --- | --- |
| `GET /api/v1/patterns` |  |

### `/api/v1/photo-receipts`

| Route | What it does |
| --- | --- |
| `GET /api/v1/photo-receipts` | What came from photos lately: where each was filed, and the ones left in Photos with why. |
| `POST /api/v1/photo-receipts` | One photo that reads like a receipt, to be read and filed in the next few minutes. |
| `POST /api/v1/photo-receipts/gone` | These are no longer in Apple Photos. |
| `GET /api/v1/photo-receipts/phone` | For the app: the photos SirisOS has had already, and those that may now be deleted, each checked as you ask. |
| `POST /api/v1/photo-receipts/{item_id}/leave` | Keep the photo in Apple Photos: the receipt stays filed, and the photo isn't offered for deletion again. |

### `/api/v1/picks`

| Route | What it does |
| --- | --- |
| `GET /api/v1/picks` |  |

### `/api/v1/plan`

| Route | What it does |
| --- | --- |
| `GET /api/v1/plan/today` |  |

### `/api/v1/plants`

| Route | What it does |
| --- | --- |
| `GET /api/v1/plants` |  |
| `POST /api/v1/plants` |  |
| `POST /api/v1/plants/damp` |  |
| `GET /api/v1/plants/lookup` |  |
| `GET /api/v1/plants/photos/{photo}` |  |
| `POST /api/v1/plants/scan` |  |
| `PUT /api/v1/plants/settings` |  |
| `POST /api/v1/plants/watered` |  |
| `DELETE /api/v1/plants/{plant_id}` |  |
| `PATCH /api/v1/plants/{plant_id}` |  |
| `DELETE /api/v1/plants/{plant_id}/check-up` |  |
| `POST /api/v1/plants/{plant_id}/check-up` |  |
| `POST /api/v1/plants/{plant_id}/photo` |  |
| `DELETE /api/v1/plants/{plant_id}/photos/{photo}` |  |

### `/api/v1/power`

| Route | What it does |
| --- | --- |
| `GET /api/v1/power` |  |

### `/api/v1/presence`

| Route | What it does |
| --- | --- |
| `GET /api/v1/presence` | Home or away, and the phones that count as someone home (7.2, SirisAI 4.4). |
| `GET /api/v1/presence/away` | 8.5: what SirisAI does when everyone's out: off, ask or auto (SirisAI 5.63). |
| `PUT /api/v1/presence/away` |  |
| `PUT /api/v1/presence/phones` | The phones added here that count as home: away only once all of them have left. |

### `/api/v1/projects`

| Route | What it does |
| --- | --- |
| `GET /api/v1/projects` |  |
| `POST /api/v1/projects` |  |
| `GET /api/v1/projects/current` |  |
| `PUT /api/v1/projects/current` |  |
| `GET /api/v1/projects/{project_id}` |  |
| `PATCH /api/v1/projects/{project_id}` |  |
| `GET /api/v1/projects/{project_id}/graph` |  |
| `GET /api/v1/projects/{project_id}/relationships` |  |
| `POST /api/v1/projects/{project_id}/relationships` |  |
| `DELETE /api/v1/projects/{project_id}/relationships/{relationship_id}` |  |

### `/api/v1/push`

| Route | What it does |
| --- | --- |
| `GET /api/v1/push/act` |  |
| `POST /api/v1/push/act` |  |
| `POST /api/v1/push/act/opened` | A notification was tapped (from the service worker, no sign-in): only counts keys SirisOS actually pushed. |
| `POST /api/v1/push/active` | The app is open on this device (every minute while it's on screen); returns the in-app banners waiting. |
| `DELETE /api/v1/push/app` |  |
| `GET /api/v1/push/app` |  |
| `PUT /api/v1/push/app` |  |
| `GET /api/v1/push/app/collect` |  |
| `POST /api/v1/push/app/test` | 12.55: the app's own "Send a test": a real notification to this iPhone. |
| `GET /api/v1/push/digest` |  |
| `PUT /api/v1/push/digest` |  |
| `GET /api/v1/push/key` |  |
| `GET /api/v1/push/log` | 12.12: the notification log: each notification of the last week and what happened to it, with why. |
| `GET /api/v1/push/phones` |  |
| `PUT /api/v1/push/phones/key` | Apple's push key, added in SirisOS. Write-only: no route gives it back. |
| `POST /api/v1/push/phones/{device}/test` |  |
| `POST /api/v1/push/seen` | Cards on screen: their notifications won't be sent (and any waiting are dropped). |
| `GET /api/v1/push/smart` |  |
| `PUT /api/v1/push/smart` |  |
| `PUT /api/v1/push/smart/kinds/{kind}` |  |
| `POST /api/v1/push/subscribe` |  |
| `GET /api/v1/push/subscriptions` |  |
| `POST /api/v1/push/test` |  |
| `POST /api/v1/push/unsubscribe` |  |

### `/api/v1/read-later`

| Route | What it does |
| --- | --- |
| `GET /api/v1/read-later` |  |
| `POST /api/v1/read-later` |  |
| `DELETE /api/v1/read-later/{item_id}` |  |
| `POST /api/v1/read-later/{item_id}/read` |  |

### `/api/v1/recap`

| Route | What it does |
| --- | --- |
| `GET /api/v1/recap` |  |
| `POST /api/v1/recap/{month}/seen` |  |

### `/api/v1/register`

| Route | What it does |
| --- | --- |
| `GET /api/v1/register` |  |
| `GET /api/v1/register/drafts` |  |
| `POST /api/v1/register/entries` |  |
| `DELETE /api/v1/register/entries/{entry_id}` |  |
| `PATCH /api/v1/register/entries/{entry_id}` |  |
| `POST /api/v1/register/entries/{entry_id}/pictures` |  |
| `POST /api/v1/register/import` |  |
| `GET /api/v1/register/notes` |  |
| `DELETE /api/v1/register/pictures/{picture_id}` |  |
| `GET /api/v1/register/pictures/{picture_id}` |  |
| `PUT /api/v1/register/pictures/{picture_id}` |  |
| `POST /api/v1/register/rows/{row_id}` |  |

### `/api/v1/renewals`

| Route | What it does |
| --- | --- |
| `GET /api/v1/renewals` |  |
| `POST /api/v1/renewals` |  |
| `DELETE /api/v1/renewals/{item_id}` |  |
| `PATCH /api/v1/renewals/{item_id}` |  |

### `/api/v1/resurface`

| Route | What it does |
| --- | --- |
| `GET /api/v1/resurface` |  |
| `POST /api/v1/resurface/respond` |  |

### `/api/v1/returns`

| Route | What it does |
| --- | --- |
| `GET /api/v1/returns` |  |
| `POST /api/v1/returns/{receipt_id}` |  |

### `/api/v1/review`

| Route | What it does |
| --- | --- |
| `GET /api/v1/review` |  |
| `POST /api/v1/review` |  |

### `/api/v1/search`

| Route | What it does |
| --- | --- |
| `GET /api/v1/search` |  |

### `/api/v1/security`

| Route | What it does |
| --- | --- |
| `GET /api/v1/security` |  |
| `PUT /api/v1/security/password-signin` | Passkey only (7.2): turn password sign-in off once there's a passkey, or back on. |

### `/api/v1/server-power`

| Route | What it does |
| --- | --- |
| `GET /api/v1/server-power` |  |
| `POST /api/v1/server-power` |  |
| `GET /api/v1/server-power/{server}/controls` | Empty when SirisAI is too old for it, or the server doesn't answer: the other buttons still work. |

### `/api/v1/setup`

| Route | What it does |
| --- | --- |
| `GET /api/v1/setup` |  |

### `/api/v1/share`

| Route | What it does |
| --- | --- |
| `POST /api/v1/share` |  |
| `DELETE /api/v1/share/key` |  |
| `GET /api/v1/share/key` |  |
| `POST /api/v1/share/key` |  |

### `/api/v1/shoes`

| Route | What it does |
| --- | --- |
| `GET /api/v1/shoes` |  |
| `POST /api/v1/shoes` |  |
| `PUT /api/v1/shoes/worn` |  |
| `DELETE /api/v1/shoes/{shoe_id}` |  |
| `PATCH /api/v1/shoes/{shoe_id}` |  |

### `/api/v1/siris-projects`

| Route | What it does |
| --- | --- |
| `GET /api/v1/siris-projects` |  |
| `POST /api/v1/siris-projects` |  |
| `DELETE /api/v1/siris-projects/{title}` | The project's note goes to Siris' deleted notes, from where it can come back (never permanently from here). |
| `GET /api/v1/siris-projects/{title}` |  |
| `POST /api/v1/siris-projects/{title}/done` |  |
| `POST /api/v1/siris-projects/{title}/restore` |  |
| `POST /api/v1/siris-projects/{title}/tasks` | Plain words like the Tasks screen ("send levels friday"); it's put in the project here, in SirisOS only (12.91.0; its name used to go in the notes, which Reminders would show). |

### `/api/v1/site-visit`

| Route | What it does |
| --- | --- |
| `DELETE /api/v1/site-visit` |  |
| `GET /api/v1/site-visit` |  |
| `POST /api/v1/site-visit/finish` |  |
| `POST /api/v1/site-visit/memo` |  |
| `POST /api/v1/site-visit/note` |  |
| `POST /api/v1/site-visit/photo` |  |
| `POST /api/v1/site-visit/save` |  |
| `POST /api/v1/site-visit/start` |  |

### `/api/v1/site-visits`

| Route | What it does |
| --- | --- |
| `GET /api/v1/site-visits` |  |
| `GET /api/v1/site-visits/{visit_id}/photos/{photo_id}` |  |

### `/api/v1/smart`

| Route | What it does |
| --- | --- |
| `GET /api/v1/smart/home` |  |

### `/api/v1/speed`

| Route | What it does |
| --- | --- |
| `GET /api/v1/speed` |  |
| `POST /api/v1/speed/report` |  |

### `/api/v1/spending`

| Route | What it does |
| --- | --- |
| `GET /api/v1/spending/checks` |  |
| `POST /api/v1/spending/checks/{finding_id}/cancel` |  |
| `POST /api/v1/spending/checks/{finding_id}/fine` |  |

### `/api/v1/standby`

| Route | What it does |
| --- | --- |
| `GET /api/v1/standby` |  |
| `PUT /api/v1/standby` |  |

### `/api/v1/tasks`

| Route | What it does |
| --- | --- |
| `GET /api/v1/tasks` | At the weekend, work tasks are left out unless ?all=true (9.51). In your time off they stay on this page. |
| `POST /api/v1/tasks` |  |
| `GET /api/v1/tasks/lists` | Home Assistant's to-do lists (a shopping list, chores), through SirisAI. |
| `POST /api/v1/tasks/lists/own` | Start a list of your own. A packing list with nothing given starts with what the next trip needs. |
| `POST /api/v1/tasks/lists/own/restore` | Bring back the one deleted last. |
| `DELETE /api/v1/tasks/lists/own/{list_id}` |  |
| `POST /api/v1/tasks/lists/own/{list_id}/again` | Untick everything, to use it another time. |
| `POST /api/v1/tasks/lists/own/{list_id}/done` | Tick an item, or untick it with `done` false. |
| `POST /api/v1/tasks/lists/own/{list_id}/items` |  |
| `POST /api/v1/tasks/lists/own/{list_id}/remove` |  |
| `POST /api/v1/tasks/lists/{entity_id}/done` |  |
| `POST /api/v1/tasks/lists/{entity_id}/items` |  |
| `POST /api/v1/tasks/many` | 12.65: several at once: {ids, action: done \| delete \| move \| area \| project, until?, area?, project?}. One save, so Undo takes it all back. |
| `GET /api/v1/tasks/reminders` |  |
| `POST /api/v1/tasks/reminders/checked` |  |
| `POST /api/v1/tasks/reminders/held` |  |
| `POST /api/v1/tasks/reminders/lost` |  |
| `POST /api/v1/tasks/reminders/sync` | The app sends everything in Reminders, does each of `ops`, and sends it all again until there are none. |
| `POST /api/v1/tasks/reminders/undo` |  |
| `GET /api/v1/tasks/repeats` |  |
| `DELETE /api/v1/tasks/repeats/{sid}` |  |
| `POST /api/v1/tasks/repeats/{sid}` |  |
| `GET /api/v1/tasks/slipping` |  |
| `DELETE /api/v1/tasks/{task_id}` |  |
| `PATCH /api/v1/tasks/{task_id}` |  |
| `POST /api/v1/tasks/{task_id}/done` |  |
| `POST /api/v1/tasks/{task_id}/snooze` |  |
| `POST /api/v1/tasks/{task_id}/triage` |  |

### `/api/v1/tax`

| Route | What it does |
| --- | --- |
| `GET /api/v1/tax` |  |
| `GET /api/v1/tax/car` |  |
| `POST /api/v1/tax/car/expenses` |  |
| `POST /api/v1/tax/car/expenses/read` | 12.34.0: one receipt, a photo or PDF. SirisAI reads it and keeps it with your documents; the expense is added filled in from it, marked to check. Several at once: the page sends them one after another. |
| `DELETE /api/v1/tax/car/expenses/{expense_id}` |  |
| `PUT /api/v1/tax/car/expenses/{expense_id}` |  |
| `GET /api/v1/tax/car/export` |  |
| `POST /api/v1/tax/car/from-email` | Bring in car receipts that have come by email since. The Car page asks as it opens, as this one does by itself. |
| `GET /api/v1/tax/car/odometer` |  |
| `PUT /api/v1/tax/car/odometer/days` |  |
| `POST /api/v1/tax/car/odometer/end` |  |
| `POST /api/v1/tax/car/odometer/not-driving` |  |
| `DELETE /api/v1/tax/car/odometer/start` |  |
| `POST /api/v1/tax/car/odometer/start` |  |
| `PUT /api/v1/tax/car/odometer/start` |  |
| `PUT /api/v1/tax/car/opening/{fy}` |  |
| `PUT /api/v1/tax/car/rate` |  |
| `POST /api/v1/tax/car/readings` |  |
| `DELETE /api/v1/tax/car/readings/{reading_id}` |  |
| `PUT /api/v1/tax/car/readings/{reading_id}` |  |
| `POST /api/v1/tax/car/regular` |  |
| `DELETE /api/v1/tax/car/regular/{regular_id}` |  |
| `PUT /api/v1/tax/car/regular/{regular_id}` |  |
| `POST /api/v1/tax/car/trips` |  |
| `POST /api/v1/tax/car/trips/import` |  |
| `DELETE /api/v1/tax/car/trips/{trip_id}` |  |
| `PUT /api/v1/tax/car/trips/{trip_id}` |  |
| `POST /api/v1/tax/claims` | A claim. Fuel from an emailed receipt goes in the car log instead (12.103.0), and so does another running cost when `car` says which; `car: false` keeps it here (fuel for a hire car). |
| `DELETE /api/v1/tax/claims/{claim_id}` |  |
| `PUT /api/v1/tax/claims/{claim_id}` |  |
| `POST /api/v1/tax/claims/{claim_id}/to-car` |  |
| `GET /api/v1/tax/export` |  |
| `POST /api/v1/tax/not-tax/{doc_id}` |  |
| `POST /api/v1/tax/twice` |  |
| `PUT /api/v1/tax/years/{fy}` |  |

### `/api/v1/terminal`

| Route | What it does |
| --- | --- |
| `GET /api/v1/terminal` |  |
| `POST /api/v1/terminal/2fa/confirm` |  |
| `POST /api/v1/terminal/2fa/off` |  |
| `POST /api/v1/terminal/2fa/setup` |  |
| `GET /api/v1/terminal/commands` |  |
| `POST /api/v1/terminal/commands` |  |
| `DELETE /api/v1/terminal/commands/{command_id}` |  |
| `POST /api/v1/terminal/run` | Run a shortcut on the host its ticket was unlocked for (the ticket works once). |
| `POST /api/v1/terminal/unlock` |  |

### `/api/v1/timeline`

| Route | What it does |
| --- | --- |
| `GET /api/v1/timeline` |  |
| `GET /api/v1/timeline/search` |  |
| `GET /api/v1/timeline/sources` |  |

### `/api/v1/together`

| Route | What it does |
| --- | --- |
| `GET /api/v1/together` |  |
| `DELETE /api/v1/together/{rule_id:path}` |  |
| `POST /api/v1/together/{rule_id:path}/task` |  |

### `/api/v1/trails`

| Route | What it does |
| --- | --- |
| `GET /api/v1/trails` |  |
| `POST /api/v1/trails/apple-export` |  |
| `GET /api/v1/trails/apple-photos` |  |
| `GET /api/v1/trails/home` |  |
| `GET /api/v1/trails/import` |  |
| `GET /api/v1/trails/streets` |  |
| `GET /api/v1/trails/streets/{slug}` |  |
| `GET /api/v1/trails/wishlist` |  |
| `POST /api/v1/trails/wishlist` |  |
| `GET /api/v1/trails/wishlist/preview` |  |
| `GET /api/v1/trails/wishlist/search` |  |
| `DELETE /api/v1/trails/wishlist/{wish_id}` |  |
| `DELETE /api/v1/trails/{walk_id}` |  |
| `GET /api/v1/trails/{walk_id}` |  |
| `PATCH /api/v1/trails/{walk_id}` |  |
| `GET /api/v1/trails/{walk_id}/gpx` |  |
| `DELETE /api/v1/trails/{walk_id}/join` |  |
| `POST /api/v1/trails/{walk_id}/join` |  |
| `POST /api/v1/trails/{walk_id}/photos` |  |
| `DELETE /api/v1/trails/{walk_id}/photos/{photo_id}` |  |
| `GET /api/v1/trails/{walk_id}/photos/{photo_id}` |  |
| `DELETE /api/v1/trails/{walk_id}/trim` |  |
| `POST /api/v1/trails/{walk_id}/trim` |  |

### `/api/v1/training`

| Route | What it does |
| --- | --- |
| `GET /api/v1/training` |  |
| `GET /api/v1/training/calendar.ics` |  |
| `GET /api/v1/training/feed` |  |
| `POST /api/v1/training/feed/new` |  |
| `DELETE /api/v1/training/race` |  |
| `PUT /api/v1/training/race` |  |

### `/api/v1/travel`

| Route | What it does |
| --- | --- |
| `GET /api/v1/travel` |  |
| `POST /api/v1/travel` |  |
| `GET /api/v1/travel/current` |  |
| `GET /api/v1/travel/recap` |  |
| `DELETE /api/v1/travel/{trip_id}` |  |
| `PATCH /api/v1/travel/{trip_id}` |  |

### `/api/v1/trends`

| Route | What it does |
| --- | --- |
| `GET /api/v1/trends` |  |

### `/api/v1/updates`

| Route | What it does |
| --- | --- |
| `GET /api/v1/updates` | The running version against main's on GitHub, and the last update's log. |
| `GET /api/v1/updates/new` | What arrived since you last pressed "Got it": each version's headline, points and pictures (Home's What's new card). |
| `GET /api/v1/updates/new/pictures/{name}` | A picture from a release note, by its name in What's new. |
| `POST /api/v1/updates/new/seen` | Got it: the card goes, on every device, until the next update. |

### `/api/v1/ups`

| Route | What it does |
| --- | --- |
| `DELETE /api/v1/ups` |  |
| `GET /api/v1/ups` |  |
| `PUT /api/v1/ups` |  |
| `GET /api/v1/ups/shutdown` |  |
| `POST /api/v1/ups/shutdown` |  |

### `/api/v1/wall`

| Route | What it does |
| --- | --- |
| `GET /api/v1/wall` |  |
| `DELETE /api/v1/wall/key` |  |
| `GET /api/v1/wall/key` |  |
| `POST /api/v1/wall/key` |  |

### `/api/v1/watch`

| Route | What it does |
| --- | --- |
| `GET /api/v1/watch` |  |
| `POST /api/v1/watch/ask` |  |
| `GET /api/v1/watch/ask/{ask_id}` |  |
| `POST /api/v1/watch/ask/{ask_id}/answer` |  |
| `POST /api/v1/watch/log` |  |
| `GET /api/v1/watch/tonight` |  |

### `/api/v1/week`

| Route | What it does |
| --- | --- |
| `GET /api/v1/week` |  |

### `/api/v1/weekend`

| Route | What it does |
| --- | --- |
| `GET /api/v1/weekend` |  |
| `PUT /api/v1/weekend/routes` |  |

### `/api/v1/work`

| Route | What it does |
| --- | --- |
| `GET /api/v1/work` |  |
| `GET /api/v1/work/codewords` |  |
| `DELETE /api/v1/work/codewords/{word}` |  |
| `PUT /api/v1/work/codewords/{word}` |  |
| `POST /api/v1/work/cpd` |  |
| `GET /api/v1/work/day` |  |
| `POST /api/v1/work/focus` |  |
| `PUT /api/v1/work/settings` |  |
| `GET /api/v1/work/timesheet` |  |
| `POST /api/v1/work/timesheet` |  |
| `DELETE /api/v1/work/timesheet/{entry_id}` |  |
| `PATCH /api/v1/work/timesheet/{entry_id}` |  |
| `POST /api/v1/work/todo-done` |  |
| `GET /api/v1/work/tracker` |  |
| `POST /api/v1/work/tracker/focus` |  |
| `POST /api/v1/work/tracker/keep` |  |
| `POST /api/v1/work/tracker/pause` |  |
| `POST /api/v1/work/tracker/resume` |  |
| `POST /api/v1/work/tracker/start` |  |
| `POST /api/v1/work/tracker/stop` |  |
| `POST /api/v1/work/wrapup` |  |

### `/api/v1/wrapup`

| Route | What it does |
| --- | --- |
| `GET /api/v1/wrapup` |  |
| `POST /api/v1/wrapup` |  |
| `POST /api/v1/wrapup/cpd/{key}` |  |

### `/api/v1/year-review`

| Route | What it does |
| --- | --- |
| `GET /api/v1/year-review` |  |
| `POST /api/v1/year-review/{year}/save` |  |

### `Other`

| Route | What it does |
| --- | --- |
| `GET /` |  |
| `GET /health` |  |

<!-- routes:end -->
