"""What to notify about, and the background loop that sends it.

Every minute (while at least one device is subscribed) SirisOS works out
the notifications that apply now, skips any already sent (each has a key,
like the inbox's: "app is down" comes back if it goes down again later),
and pushes the rest to every device subscribed to that topic. A device the
push service says is gone is dropped.
"""

from __future__ import annotations

from contextlib import contextmanager

import re

import asyncio
import logging
import time
import os
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.attention import service as attention
from app.brief.service import zone
from app.career import cpd
from app.career import store as career_store
from app.hub.service import Hub, get_hub, shared_client, test_mode
from app.push import actions, store, webpush

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 60.0


def brief_hour() -> int:
    try:
        return max(0, min(23, int(os.getenv("SIRISOS_PUSH_BRIEF_HOUR", "7"))))
    except ValueError:
        return 7


def message(key: str, topic: str, title: str, body: str = "", url: str = "/", urgency: str = "normal",
            target: str | None = None, actions: list[dict[str, Any]] | None = None, until: datetime | None = None) -> dict[str, Any]:
    """`target` and `actions` put buttons on it (push/actions.py). `until`: held past it (asleep, busy, a roundup), it's dropped."""
    return {"key": key, "topic": topic, "title": title, "body": body, "url": url, "urgency": urgency,
            "target": target, "actions": actions or [], "until": until.isoformat(timespec="seconds") if until else None}


WIND_DOWN = re.compile(r"\bwind(ing)?[ -]down\b", re.I)
BEDTIME = re.compile(r"^(Lights out|Still up\?|Bed now)$")


def _zone():
    from app.brief.service import zone

    return zone()


def inbox_messages(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for item in items:
        if item["severity"] not in ("urgent", "attention") or item.get("source") == "ups":  # a power cut sends its own (app/ups)
            continue
        topic = "apps" if item.get("source") == "hub" else "inbox"
        # 12.45: SirisAI's lights out and its go-to-bed follow-ups (SirisAI 4.50) come at bedtime on purpose, so they're
        # never held as "asleep", and each new one replaces the last on the lock screen.
        if BEDTIME.match(str(item.get("title") or "")) and item.get("source") == "health" and item.get("origin") == "sirisai":
            out.append(message(f"sirisai-bedtime:{item['id']}", "nudges", item["title"], item.get("body") or "", "/health?view=sleep",
                               "normal", f"inbox:{item['id']}", actions.for_inbox(item)))
            continue
        out.append(message(f"inbox:{item['id']}", topic, item["title"], item.get("body") or "", "/inbox",
                           "high" if item["severity"] == "urgent" else "normal", f"inbox:{item['id']}", actions.for_inbox(item)))
    return out


def brief_message(now: datetime) -> list[dict[str, Any]]:
    if now.hour < brief_hour():
        return []
    return [message(f"brief:{now.date().isoformat()}", "brief", "Your daily brief is ready",
                    "Your day, the news and anything that needs a look.", "/brief")]


def career_messages(doc: career_store.CareerDocument, today: date) -> list[dict[str, Any]]:
    out = []
    for goal in doc.goals:
        if goal.status != "active" or not goal.target_date:
            continue
        try:
            due = date.fromisoformat(goal.target_date)
        except ValueError:
            continue
        if today <= due <= today + timedelta(days=7):
            days = (due - today).days
            when = "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"
            out.append(message(f"career:goal:{goal.id}:{goal.target_date}", "career", f"Career goal due {when}",
                               goal.title + (f" · Next: {goal.next_step}" if goal.next_step else ""), "/career"))
    summary = cpd.summary(doc, today)
    if summary["records"] and summary["expiring_90_days"] > 0:
        out.append(message(f"career:expiring:{today.strftime('%Y-%m')}", "career",
                           f"{summary['expiring_90_days']:g} CPD hours drop out of your 3-year window soon",
                           f"You're on {summary['total']:g} of {summary['required']} hours.", "/career"))
    return out


def task_messages(now: datetime) -> list[dict[str, Any]]:
    """A SirisOS task with a time, once, when that time comes (the inbox topic)."""
    from app.tasks import service as tasks

    due = tasks.due_now(now)
    tasks.mark_reminded([t.id for t in due])
    return [message(f"task:{t.id}:{t.due}T{t.time}", "inbox", t.title, "Due now" + (f" · {t.notes}" if t.notes else ""), "/tasks", "high",
                    f"task:sirisos:{t.id}", actions.for_task(t.id))
            for t in due]


GYM_WEEK_HOUR = 18


GYM_MEASURE_HOUR = 9


def gym_measure_message(now: datetime) -> list[dict[str, Any]]:
    """On the 1st of the month (8.8), while nothing's been measured this month: measurements and a photo, at the same
    time of day each month so they compare."""
    if now.day != 1 or now.hour < GYM_MEASURE_HOUR:
        return []
    from app.gym import store as gym_store

    doc = gym_store.load()
    if not doc.sessions or any(m.date.startswith(now.strftime("%Y-%m")) for m in doc.measurements):
        return []
    return [message(f"gym:measure:{now.strftime('%Y-%m')}", "brief", "Measurements and a photo",
                    "Waist, chest and arms, and a front photo: the same spot and time as last month, so they compare.", "/gym?view=progress")]


def gym_week_message(now: datetime) -> list[dict[str, Any]]:
    """Sunday evening (8.7): the gym week in one notification, for a week with a workout in it or a routine to follow."""
    if now.weekday() != 6 or now.hour < GYM_WEEK_HOUR:
        return []
    from app.gym import coach as gym_coach
    from app.gym import store as gym_store

    doc = gym_store.load()
    if not doc.sessions:
        return []
    msg = gym_coach.weekly_message(doc, now.date())
    if not msg:
        return []
    return [message(f"gym:week:{now.date().isoformat()}", "brief", msg["title"], msg["body"], "/gym")]


@contextmanager
def _source(name: str):
    """12.12: each source of notifications reports in, like a background job: a failure shows on the Jobs page with
    its error, and on Home, instead of only going to the log (the fuel reminder could stop without anyone knowing)."""
    from app import jobs

    started = time.monotonic()
    try:
        yield
    except jobs.TurnedOff:  # 12.72: switched off on the Jobs page
        return
    except Exception as exc:  # noqa: BLE001 - one source never stops the others
        logger.info("Push: %s unavailable: %s", name, exc)
        jobs.finished(f"reminder-{name}", False, time.monotonic() - started, f"{type(exc).__name__}: {exc}"[:400])
    else:
        jobs.finished(f"reminder-{name}", True, time.monotonic() - started)


def _on(name: str) -> None:
    """The first line of each source: goes no further when it's been turned off on the Jobs page."""
    from app import jobs

    jobs.check_on(f"reminder-{name}")


async def collect(hub: Hub, now: datetime) -> list[dict[str, Any]]:
    """Every notification that applies right now, sent or not."""
    out: list[dict[str, Any]] = []
    with _source("inbox"):
        _on("inbox")
        items = (await attention.inbox(hub))["items"]
        out += inbox_messages(items)
        # 7.9: SirisAI sends its own wind-down alert; remember it so SirisOS's bedtime nudge doesn't say it again.
        if any(WIND_DOWN.search(str(i.get("title") or "")) for i in items):
            from app.push import store as push_store

            day = now.astimezone(_zone()).date().isoformat()
            if f"nudge:{day}:wind-down" in push_store.sent():  # SirisOS's nudge went first: SirisAI's alert stays in the inbox, unpushed
                wind = {f"inbox:{i['id']}" for i in items if WIND_DOWN.search(str(i.get("title") or ""))}
                out = [m for m in out if m["key"] not in wind]
            else:
                push_store.mark_sent([f"sirisai-wind-down:{day}"])
    out += brief_message(now)
    with _source("jobs"):  # 12.7: a background job keeps failing, or data stopped coming in
        _on("jobs")
        from app import jobs

        out += jobs.push_messages(now)
    with _source("standards"):  # 11.21: a standard in the library has a new version
        _on("standards")
        from app.engineering import standards_updates

        out += standards_updates.push_messages(now)
    from app.brief.service import zone as _local_zone

    with _source("wrapup"):
        _on("wrapup")
        from app.wrapup import service as wrapup

        out += wrapup.push_message(now)
    with _source("review"):
        _on("review")
        from app.review import service as review

        out += review.push_message(now)
    with _source("work"):
        _on("work")
        from app.work import service as work

        out += work.wrapup_push(now)
    with _source("tracker"):
        _on("tracker")
        from app.work import tracker

        out += tracker.push_message(now.astimezone(_local_zone()))  # 12.38: "Still on X?", a focus block done
    with _source("cashflow"):
        _on("cashflow")
        from app.budget import forecast

        out += forecast.push_message(now.astimezone(_local_zone()))  # 10.1: money tight before pay
    with _source("travel"):
        _on("travel")
        from app.travel import service as travel

        out += travel.push_message(now.astimezone(_local_zone()))  # 10.2: out-of-office before a trip
    with _source("odometer"):  # 12.41.0: the km reading at each end of a work trip
        _on("odometer")
        from app.tax import odometer

        out += odometer.push_message(now.astimezone(_local_zone()))
    with _source("goals"):
        _on("goals")
        from app.goals import service as goals

        out += goals.push_message(now)
    # 10.4: weekend, garden, fuel, bins, bedroom, slow internet, catch-ups
    from app.household import bedroom, bins
    from app.outdoors import fuel, garden, weekend
    from app.routines import catchups, lab

    local = now.astimezone(_zone())
    with _source("bins"):
        _on("bins")
        out += bins.push_message(local)
    for name, job in (("weekend", weekend.push_message), ("garden", garden.push_message), ("fuel", fuel.push_message),
                      ("bedroom", bedroom.push_message), ("internet", lab.push_message), ("catchups", catchups.push_message)):
        with _source(name):
            _on(name)
            out += await job(hub, local)
    with _source("plants"):  # each plant that needs water, at the time you chose
        _on("plants")
        from app.plants import service as plants

        out += await plants.push_message(hub, local)
    from app.fitness import shoes
    from app.outdoors import hot_day

    for name, job in (("shoes", shoes.push_message), ("hot-day", hot_day.push_message)):
        with _source(name):
            _on(name)
            out += await job(hub, local)
    # 11.3: a repeating charge's price went up; a goal that's slipping (Monday evening); a pattern worth knowing (weekly)
    with _source("price-rises"):
        _on("price-rises")
        from app.budget import forecast as _forecast

        out += _forecast.price_rise_messages(local)
    from app.assist import goals_steer, patterns

    for name, job in (("goals-steer", goals_steer.push_message), ("patterns", patterns.push_message)):
        with _source(name):
            _on(name)
            out += await job(hub, local)
    with _source("recap"):  # 10.2: last month's recap, filed in Siris on the 1st
        _on("recap")
        from app.recap import service as recap

        out += await recap.push_message(hub, now.astimezone(_zone()))
    with _source("tasks"):
        _on("tasks")
        out += task_messages(now)
    with _source("maintenance"):
        _on("maintenance")
        from app.maintenance import service as maintenance

        out += maintenance.push_messages(now)
    with _source("network"):
        _on("network")
        from app.netwatch import service as netwatch

        out += await netwatch.check(hub)
    with _source("ups"):  # 12.84.0: a power cut, and when it's over
        _on("ups")
        from app.ups import service as ups

        out += ups.push_messages()
    with _source("nudges"):
        _on("nudges")
        from app.nudges import service as nudges

        out += await nudges.messages(hub, now)
    with _source("pay-reminders"):  # 9.5: SirisAI's pay day reminders roll on to the next pay day (it only calls SirisAI when one changes)
        _on("pay-reminders")
        from app.budget import service as budget

        await budget.sync_pay_reminders(hub)
    with _source("renewals"):
        _on("renewals")
        from app.renewals import service as renewals

        out += renewals.push_messages(now.astimezone(_zone()))
    with _source("car"):  # 12.66: a service or tyres coming up
        _on("car")
        from app import car

        out += car.push_messages(now.astimezone(_zone()))
    with _source("year-review"):  # 12.66: last year's review, saved to Siris in January
        _on("year-review")
        from app import yearbook

        out += await yearbook.push_message(hub, now.astimezone(_zone()))
    with _source("rested"):  # 12.75.0: how rested do you feel?, with the answers as buttons
        _on("rested")
        from app.health import morning

        out += await morning.push_message(hub, now.astimezone(_zone()))
    with _source("speed"):  # 12.75.0: a screen slower than the week before
        _on("speed")
        from app import speed

        out += speed.push_messages(now.astimezone(_zone()))
    with _source("mind"):
        _on("mind")
        from app.mind import service as mind

        if nudges_on():
            out += mind.push_message(now)
    with _source("gym"):
        _on("gym")
        out += gym_measure_message(now)
    # 8.9: the gym week is part of the Sunday review's push and page now, so it isn't a push of its own.
    with _source("career"):
        _on("career")
        out += career_messages(career_store.load(), now.date())
    with _source("extras"):  # 12.12: something not right at home, tasks that keep slipping, things that repeat
        _on("extras")
        out += await extras(hub, now)
    from app.push import events  # NEXT_VERSION: sign-ins, habits, bests, trips, tonight's dinner and the rest

    for name, (_, check) in events.SOURCES.items():
        with _source(name):
            _on(name)
            out += await check(hub, local)
    return out


async def extras(hub: Hub, now: datetime) -> list[dict[str, Any]]:
    """12.12's notifications, each its own source."""
    out: list[dict[str, Any]] = []
    local = now.astimezone(_zone())
    from app.everyday import appliances, breach, gifts, readlater, returns
    from app.smart import energy, homewatch, media, repeats, spending, stale, together

    # Getting sick has no notification here: SirisAI sends it (insights.check_sick); SirisOS's Home, day plan and
    # SirisGym act on it.
    for name, job in (("home-watch", homewatch.push_messages), ("stale-tasks", stale.push_messages), ("repeats", repeats.push_messages),
                      ("spending", spending.push_messages), ("together", together.push_messages),   # 12.14
                      ("energy-story", energy.push_messages), ("picks", media.push_messages),
                      # 12.18
                      ("read-later", readlater.push_messages), ("returns", returns.push_messages), ("appliance", appliances.push_messages),
                      ("gifts", gifts.push_messages), ("breach", breach.push_messages)):
        with _source(name):
            _on(name)
            out += await job(hub, local)
    return out


def nudges_on() -> bool:
    from app.nudges import service as nudges

    return nudges.enabled()


def payload_for(msg: dict[str, Any]) -> dict[str, Any]:
    """What the service worker gets. With buttons, a tap opens the /act page
    (iPhone shows no buttons) and each button posts the signed token."""
    from app.push import smart

    payload = {k: msg[k] for k in ("title", "body", "url")} | {"tag": smart.tag(msg), "key": msg["key"]}
    if msg.get("target") and msg.get("actions"):
        token = actions.sign(msg["target"], msg["actions"], msg["title"], msg["body"], msg["url"])
        payload |= {"actions": [actions.shown(a) for a in msg["actions"]], "url": f"/act?t={token}"}
    return payload


def web_targets(app_targets: list[Any]) -> list[Any]:
    """12.55: web push is archived. A browser that had it on is only used while no iPhone has the app's notifications on."""
    return [] if app_targets else list(store.subscriptions())


async def deliver(messages: list[dict[str, Any]]) -> int:
    """Push each message to the subscribed devices; returns how many were sent."""
    if test_mode():
        return 0
    from app.push import appfeed

    from app.push import smart

    app_targets = appfeed.targets()  # 12.25: the iPhone app's queues
    subs: list[Any] = app_targets or web_targets(app_targets)
    sent_keys: list[str] = []
    count = 0
    client = shared_client()
    for msg in messages:
        from app.push import smart

        targets = smart.targets([s for s in subs if msg["topic"] in s.topics or set(msg.get("topics") or ()) & set(s.topics)], msg)
        payload = payload_for(msg)
        for sub in targets:
            if sub.endpoint.startswith(appfeed.PREFIX):
                appfeed.add(sub.device, payload | {"topic": msg["topic"], "timely": smart.kind(msg["key"]) in smart.TIMELY}, msg["urgency"])
                count += 1
                continue
            try:
                await webpush.send(client, sub.model_dump(), payload, urgency=msg["urgency"])
                store.record(sub.endpoint)
                count += 1
            except webpush.Gone:
                store.remove(sub.endpoint)
                logger.info("Push: dropped a gone subscription (%s)", sub.label or "unnamed")
            except Exception as exc:  # noqa: BLE001 - one device never blocks the rest
                store.record(sub.endpoint, describe(exc))
                logger.warning("Push to %s failed: %s", sub.label or "a device", exc)
        sent_keys.append(msg["key"])
    store.mark_sent(sent_keys)
    return count


def describe(exc: Exception) -> str:
    """A push failure in a line: the push service's status, not its long URL."""
    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None):
        code = response.status_code
        why = {401: "the push service turned down SirisOS's signature", 403: "the push service turned down SirisOS's signature",
               413: "the message was too big", 429: "the push service says too many messages"}.get(code, "the push service refused it")
        return f"{why} ({code})"
    return f"{type(exc).__name__}: {str(exc)[:200]}"


QUIET_DAYS = 7


async def check_in(now: datetime) -> int:
    """Once a week, a device nothing has reached for QUIET_DAYS gets a
    'still working' note, so a phone that stopped receiving (a changed key,
    iOS dropping the subscription) shows up as failing instead of silent.
    Web Push on iPhone can't be silent, so it's a real, low-urgency one."""
    from app.push import appfeed

    if appfeed.targets():  # 12.55: the iPhone app has taken over: nothing to check
        return 0
    cutoff = (now.astimezone(timezone.utc) - timedelta(days=QUIET_DAYS)).isoformat(timespec="seconds")
    health = store.health()
    due = [s for s in store.subscriptions()
           if max((health.get(s.endpoint) or {}).get("last_ok") or "", (health.get(s.endpoint) or {}).get("last_error_at") or "", s.created_at or "") < cutoff]
    if not due:
        return 0
    week = now.strftime("%G-W%V")
    msg = message(f"push-check:{week}", "apps", "SirisOS notifications are working", "A weekly check that this device still gets them.", "/inbox", "very-low")
    sent = 0
    for sub in due:
        try:
            await webpush.send(shared_client(), sub.model_dump(), payload_for(msg), urgency="very-low")
            store.record(sub.endpoint)
            sent += 1
        except webpush.Gone:
            store.remove(sub.endpoint)
        except Exception as exc:  # noqa: BLE001
            store.record(sub.endpoint, describe(exc))
    return sent


async def run_once(hub: Hub, now: datetime | None = None) -> int:
    from app.push import appfeed

    if not store.subscriptions() and not appfeed.targets():
        return 0
    now = now or datetime.now(zone())
    already = store.sent()
    fresh = [m for m in await collect(hub, now) if m["key"] not in already]
    from app.push import digest  # 10.2: what can wait goes in the morning or evening roundup
    from app.push import smart  # 10.6: seen, still true, asleep or busy, at home, in the app, one device, the cap

    local = now.astimezone(zone())
    send_now, later, done = await smart.route(hub, fresh, local)
    digest.hold(later, local)
    store.mark_sent([m["key"] for m in later] + done)
    if digest.slot_due(local):
        digest.replace_held(await smart.prune_held(hub, digest.load()["held"], local.date(), local))
    roundup = digest.due(local)
    push, banners = smart.deliver_plan(send_now + ([roundup] if roundup else []), local)
    over_cap = [m for m in push if m.get("hold")]
    push = [m for m in push if not m.get("hold")]
    digest.hold(over_cap, local)
    store.mark_sent([m["key"] for m in banners + over_cap] + [m["key"] for m in send_now if m not in push])
    sent = await deliver(push)
    smart.pushed([m["key"] for m in push], local)
    try:
        await check_in(now)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Push check-in failed: %s", exc)
    return sent


async def loop() -> None:
    while True:
        try:
            from app import jobs

            with jobs.track("push"):  # 12.7
                jobs.check_on("push")
                await run_once(get_hub())
        except Exception as exc:  # noqa: BLE001 - keep the loop alive
            logger.warning("Push loop failed: %s", exc)
        await asyncio.sleep(INTERVAL_SECONDS)


def enabled() -> bool:
    return os.getenv("SIRISOS_PUSH_ENABLED", "1") not in ("0", "false", "no")
