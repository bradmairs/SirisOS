"""Every tool in SirisOS whose use is counted (12.67), for "not used" and "hardly used" on Home and Sections you use.

A tool counts as used on a day when it's really used: the evening wrap-up is saved, a task is ticked off, a set of tyres
is added. Seeing its card or opening its page isn't enough. Uses are counted here, on the server, from the request that
saves it (`ToolUseMiddleware`), so the web, the iPhone app and SirisAI all count the same. Things SirisOS or an app does
by itself (a sync, a check, a refresh) are never in this list.

- `every`: about how many days apart it's meant to be used, which decides how little is "hardly" (featureuse.rare_at)
  and how long unused is too long. 1 daily, 7 weekly, 30 now and then, 365 once a year.
- `hides`: what leaves the app when it's removed, by the same ids as sections and cards ("/wrapup", "/work#CPD",
  "/health?tab=Habits"; "*#Garden" is that card on every page). With none, the web marks the button or form itself: data-tool="<id>".
- `notifies`: notifications that are only about it (push/smart.py), turned off with it.
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable

logger = logging.getLogger(__name__)
PREFIX = "tool:"
_D = r"\d{4}-\d{2}-\d{2}"
_I = r"[^/]+"


@dataclass(frozen=True)
class Tool:
    id: str
    label: str
    section: str
    page: str
    uses: tuple[str, ...]              # "POST tasks" etc: the method and a pattern for the path after /api/v1/
    every: int = 7
    hides: tuple[str, ...] = ()
    notifies: tuple[str, ...] = ()


TOOLS: tuple[Tool, ...] = (
    # The day, and every review
    Tool("wrapup", "Evening wrap-up", "Reviews", "/wrapup", ("POST wrapup",), 1, ("/wrapup",), ("wrapup",)),
    Tool("work-wrapup", "Work wrap-up", "Work", "/work", ("POST work/wrapup",), 1, ("/work#Work wrap-up",), ("work-wrapup",)),
    Tool("weekly-review", "What matters next week (weekly review)", "Reviews", "/review", ("POST review",), 7, ("/review#What matters next week",), ("review",)),
    Tool("debrief", "Friday debrief", "Reviews", "/", ("POST brain/debrief",), 7, ("*#Friday debrief",)),
    Tool("note-review", "Checking notes (Is this right?)", "Siris", "/brain", ("POST brain/reviewed",), 7, ("*#Is this right?",)),
    Tool("decision-review", "How did it turn out? (decision reviews)", "Home", "/", ("POST decisions/answer",), 365, ("*#How did it turn out?",)),
    Tool("goals-review", "Yearly goals review", "Reviews", "/year", ("POST goals/review", "POST goals/set"), 365),
    Tool("year-review", "Saving the year in review", "Reviews", "/year", (rf"POST year-review/{_I}/save",), 365),
    Tool("ask-your-life", "Ask your life", "Reviews", "/timeline", ("POST ask-your-life",), 7, ("/timeline#Ask your life",)),
    # Tasks and capture
    Tool("tasks", "Adding and ticking off tasks", "Tasks", "/tasks", ("POST tasks", rf"POST tasks/{_I}/done"), 1, ("/tasks", "*#Tasks"), ("stale-tasks", "repeats")),
    Tool("tasks-later", "Putting off a task", "Tasks", "/tasks", (rf"POST tasks/{_I}/snooze",), 7),
    Tool("tasks-many", "Several tasks at once", "Tasks", "/tasks", ("POST tasks/many",), 30),
    Tool("projects", "Project tasks and finishing projects", "Tasks", "/projects", ("POST siris-projects", rf"POST siris-projects/{_I}/(tasks|done)"), 7, ("/projects",)),
    Tool("capture", "Quick capture", "Every page", "/", ("POST capture/route", "POST brain/capture"), 7, ("*#Quick capture",)),
    Tool("talk", "Talking to SirisOS", "Every page", "/", ("POST command", "POST assistant/voice/converse"), 7),
    Tool("search", "Search", "Every page", "/", (), 7),
    Tool("read-later", "Read later", "Home", "/", ("POST read-later", rf"POST read-later/{_I}/read"), 7, ("*#Read later",), ("read-later",)),
    # Goals, health and habits
    Tool("goals", "Adding and updating goals", "Reviews", "/year", ("POST goals", rf"POST goals/{_I}/log", rf"PATCH goals/{_I}"), 30),
    Tool("habits", "Habit tracking", "Health", "/health", (rf"POST mind/habits/{_I}/check",), 1, ("/health?tab=Habits", "*#Habits", "*#Today's habits")),
    Tool("journal", "Journal", "Health", "/health", ("POST mind/journal",), 7, ("/health#Journal",)),
    Tool("mind-tools", "Breathing, grounding and other tools", "Health", "/health", ("POST mind/sessions",), 7, ("/health#Tools",)),
    Tool("clarity", "Clarity", "Health", "/health", ("POST mind/clarity/(check|start|urge)",), 7, ("/health#Clarity",)),
    Tool("health-log", "Logging symptoms, medicines and feelings", "Health", "/health", ("POST health/(log|meal)",), 7, ("/health?tab=Log",)),
    Tool("rested", "How rested you feel", "Health", "/health", ("POST health/rested",), 1, ("*#How rested do you feel?", "/health#How rested you feel")),
    Tool("evening-tags", "Tags for your evenings", "Health", "/health", ("PUT health/tags(/list)?",), 7),
    Tool("gp-report", "Report for your GP", "Health", "/health", ("POST health/gp-report",), 365, ("/health#Report for your GP",)),
    # Training
    Tool("workouts", "Logging a workout in SirisOS", "SETSTRA", "/gym", ("POST gym/sessions",), 7, ("/gym#Today's workout",)),
    Tool("routines", "Making and changing routines", "SETSTRA", "/gym", ("POST gym/routines", rf"PUT gym/routines/{_I}"), 30, ("/gym?tab=Routines",)),
    Tool("programme", "Build me a programme", "SETSTRA", "/gym", ("POST gym/builder",), 30, ("/gym#Build me a programme",)),
    Tool("body", "Body measurements", "SETSTRA", "/gym", ("POST gym/measurements",), 30, ("/gym#Body",)),
    Tool("progress-photos", "Progress photos", "SETSTRA", "/gym", ("POST gym/photos",), 30, ("/gym#Progress photos",)),
    Tool("soreness", "How sore are you", "SETSTRA", "/gym", ("POST gym/soreness",), 7, ("/gym#How sore are you today?",)),
    Tool("niggles", "Niggles", "SETSTRA", "/gym", ("POST gym/niggles",), 365, ("/gym#Niggles",)),
    Tool("lift-goals", "Lift goals", "SETSTRA", "/gym", ("PUT gym/lift-goals",), 30, ("/gym#Lift goals",)),
    Tool("gym-voice", "Logging sets with Siri", "SETSTRA", "/gym", ("POST gym-voice/log",), 7, ("/gym#Log sets with Siri",)),
    Tool("race", "Race plan", "Fitness", "/fitness", ("PUT training/race",), 365, ("/fitness#Race",)),
    Tool("walk-wishlist", "Walks wishlist", "SirisTrail", "/trails", ("POST trails/wishlist",), 30, ("/trails#Wishlist",)),
    # Money, tax and the car
    Tool("budget-table", "Changing the budget", "Finances", "/budget", ("PUT budget",), 30, ("/budget#Budget table",)),
    Tool("transactions", "Importing and sorting spending", "Finances", "/budget", ("POST budget/actuals/import", rf"PUT budget/actuals/{_I}"), 7),
    Tool("balances", "Balances", "Finances", "/budget", ("POST budget/balances",), 30, ("/budget#Balances",)),
    Tool("budget-split", "Split between incomes", "Finances", "/budget", ("PUT budget/split",), 365, ("/budget#Split between incomes",)),
    Tool("apple-pay", "Apple Pay to the budget", "Finances", "/budget", ("POST budget-tap",), 7, ("/budget#Apple Pay to the budget",)),
    Tool("bill-by-hand", "Running cost bills by hand", "Running costs", "/costs", ("POST costs/bills",), 30),
    Tool("tax-claims", "Tax claims", "Tax", "/tax", ("POST tax/claims", rf"PUT tax/claims/{_I}"), 30, ("/tax#Add a claim",)),
    Tool("tax-trips", "Logging work trips", "Tax", "/tax/car", ("POST tax/car/trips", "POST tax/car/odometer/(start|end)"), 30, ("/tax#Log a work trip", "*#Work trip odometer")),
    Tool("car-receipts", "Car receipts", "Tax", "/tax/car", ("POST tax/car/expenses(/read)?",), 30, ("/tax#Car receipts",)),
    Tool("fill-ups", "Fuel fill-ups", "Car", "/car", ("POST car/fills",), 30, ("/car#Fuel",)),
    Tool("car-work", "Servicing and tyres", "Car", "/car", ("POST car/work",), 365, ("/car#Servicing and tyres",)),
    # Home and life
    Tool("meals", "Planning dinners", "Meals", "/meals", (rf"PUT meals/{_D}", "POST meals/suggest/accept"), 7, ("/meals#Dinners this week", "/meals#Suggest the week", "*#Dinner tonight")),
    Tool("shopping", "Shopping for the week", "Meals", "/meals", ("POST meals/shopping",), 7, ("/meals#Shopping for the week",)),
    Tool("shared-lists", "Shared shopping and to-do lists", "Tasks", "/tasks", (rf"POST tasks/lists/{_I}/(done|items)",), 7),
    Tool("own-lists", "Your own lists, like packing", "Tasks", "/tasks", ("POST tasks/lists/own", rf"POST tasks/lists/own/{_I}/(done|items|again|remove)"), 30, ("/tasks#Your lists",)),
    Tool("home-jobs", "Jobs around the house", "Smart Home", "/house", ("POST maintenance/jobs", rf"POST maintenance/jobs/{_I}/done"), 30, ("*#Maintenance", "*#Around the house"), ("homejob",)),
    Tool("appliances", "Appliances and their manuals", "Smart Home", "/house", ("POST maintenance/(appliances|manuals/ask)", rf"PATCH maintenance/appliances/{_I}", rf"POST maintenance/appliances/{_I}/manual"), 365,
         ("*#Appliances",)),
    Tool("letters", "Letters and bills", "Life Admin", "/life", ("POST life/documents", rf"POST life/bills/{_I}/status"), 30, ("/life#Letters and bills",)),
    Tool("receipts", "Receipts", "Life Admin", "/life", ("POST life/receipts",), 30, ("/life#Receipts",)),
    Tool("renewals", "Documents and renewals", "Life Admin", "/life", ("POST renewals", rf"PATCH renewals/{_I}"), 365, ("/life#Documents and renewals",), ("renewal",)),
    Tool("things", "Things you own", "Things & People", "/things", ("POST life/things", rf"PUT life/things/{_I}"), 30, ("/things#Things you own",)),
    Tool("people", "People", "Things & People", "/things", ("POST life/people", rf"PUT life/people/{_I}"), 365, ("/things#People",)),
    Tool("catchups", "Catch-ups", "Around the week", "/week", (rf"POST catchups/{_I}/done",), 30, ("*#Catch-ups",), ("catchup",)),
    Tool("gift-ideas", "Gift ideas", "Gift ideas", "/gifts", ("POST gifts/(ideas|given)",), 30, ("/gifts",), ("gifts",)),
    Tool("trips", "Adding trips", "Trips", "/travel", ("POST travel",), 365, ("/travel#Add a trip",)),
    Tool("garden", "Garden watering", "Around the week", "/week", ("POST garden/watered",), 30, ("*#Garden",), ("garden",)),
    Tool("plant-check", "Plant check-up", "Plants", "/plants", (rf"POST plants/{_I}/check-up",), 30, ("*#Check-up",), ("plant-check",)),
    Tool("shoes", "Shoes and boots", "Health", "/shoes", ("POST shoes", rf"PATCH shoes/{_I}", "PUT shoes/worn"), 30, ("/shoes",), ("shoes",)),
    Tool("plants", "Watering plants", "Plants", "/plants", ("POST plants", "POST plants/(watered|damp)", rf"PATCH plants/{_I}"), 30, ("/plants", "*#Water the plants"), ("plants",)),
    Tool("weekend-routes", "Weekend routes", "Around the week", "/week", ("PUT weekend/routes",), 365, ("/week#Weekend routes",)),
    # Work
    Tool("time-tracker", "Work time tracker", "Work", "/work", ("POST work/tracker/start",), 1, ("/work#Now",)),
    Tool("focus-timer", "Focus timer", "Work", "/work", ("POST work/(tracker/)?focus",), 7),
    Tool("timesheet", "Logging time by hand", "Work", "/work", ("POST work/timesheet", rf"PATCH work/timesheet/{_I}"), 7, ("/work#Today",), ("timesheet",)),
    Tool("note-todos", "To-dos in work notes", "Work", "/work", ("POST work/todo-done",), 7, ("/work#To-dos in work notes",)),
    Tool("cpd", "Logging CPD", "Work", "/work", ("POST work/cpd", "POST career/cpd/import", rf"POST wrapup/cpd/{_I}"), 30, ("/work#CPD",)),
    Tool("application", "Chartership application", "Career", "/career", ("PUT career/application", rf"POST career/claims/{_I}/save"), 30, ("/career?tab=Application",)),
    Tool("site-visit", "Site visits", "Site visit", "/site-visit", ("POST site-visit/(start|save)",), 30, ("/site-visit",)),
    Tool("register", "Work register", "Register", "/register", ("POST register/(import|entries)", rf"PATCH register/entries/{_I}", rf"POST register/drafts/{_I}"), 30, ("/register",)),
    Tool("minutes", "Meeting minutes", "Engineering", "/engineering", ("POST engineering/minutes",), 30, ("/engineering/minutes",)),
    Tool("saved-calcs", "Saving a calculation", "Engineering", "/engineering", ("POST engineering/calculations",), 30),
    # SirisAI, Siris and the server
    Tool("assistant", "Chatting with SirisAI", "SirisAI", "/assistant", ("POST assistant/chat/stream",), 7, ("/assistant",)),
    Tool("protocols", "Protocols", "Smart Home", "/house", (rf"POST assistant/protocols/{_I}/run",), 7, ("*#Protocols",)),
    Tool("note-links", "Linking notes", "Siris", "/brain", ("POST brain/(link|not-related|looks-right|skip-link)",), 30),
    Tool("terminal", "Terminal", "Server", "/terminal", ("POST terminal/(run|unlock)",), 30, ("/terminal",)),
    Tool("handbook-own", "Your own handbook commands", "Server", "/handbook", ("POST handbook", rf"PATCH handbook/{_I}"), 365),
)
BY_ID: dict[str, Tool] = {PREFIX + t.id: t for t in TOOLS}
_HIDDEN = frozenset(h for t in TOOLS for h in t.hides)


def claimed(fid: str) -> bool:
    """Does a tool stand for this section, tab or card? ("*#Garden": that card on every page.)"""
    return fid in _HIDDEN or ("#" in fid and "*#" + fid.split("#", 1)[1] in _HIDDEN)


_USES = [(use.split(" ", 1)[0], re.compile(use.split(" ", 1)[1]), PREFIX + t.id) for t in TOOLS for use in t.uses]


def used_by(method: str, path: str) -> list[str]:
    """The tools this request is a use of."""
    if not path.startswith("/api/v1/"):
        return []
    rest = path[len("/api/v1/"):].rstrip("/")
    return [fid for m, pattern, fid in _USES if m == method and pattern.fullmatch(rest)]


# -- uses already on record, so the ones that keep a history don't start from nothing -------------------------------


def _dated(env: str, name: str, at: Callable[[Any], Any]) -> Callable[[], list[str]]:
    def days() -> list[str]:
        from app.services import json_store

        return sorted({str(d)[:10] for d in at(json_store.read(json_store.data_path(env, name), {}) or {}) if re.match(_D, str(d))})

    return days


HISTORY: dict[str, Callable[[], list[str]]] = {
    "wrapup": _dated("SIRISOS_WRAPUP_PATH", "wrapup.json", lambda d: d),
    "work-wrapup": _dated("SIRISOS_WORK_PATH", "work.json", lambda d: d.get("wrapups") or {}),
    "timesheet": _dated("SIRISOS_TIMESHEET_PATH", "timesheet.json", lambda d: [e.get("date") for e in d.get("entries") or [] if e.get("from") != "tracker"]),
    "tasks": _dated("SIRISOS_TASKS_PATH", "tasks.json", lambda d: [t.get("done_at") for t in d.get("tasks") or []]),
    "journal": _dated("SIRISOS_MIND_PATH", "mind.json", lambda d: [e.get("at") for e in d.get("journal") or []]),
}


def history(fid: str) -> list[str]:
    read = HISTORY.get(fid.removeprefix(PREFIX))
    try:
        return read() if read else []
    except Exception:  # noqa: BLE001 - a head start, never worth failing for
        logger.warning("no history for %s", fid, exc_info=True)
        return []


# -- counting --------------------------------------------------------------------------------------------------------

_sent: set[tuple[str, str]] = set()
_lock = threading.Lock()


def note(ids: list[str], today: date) -> None:
    """Once a day per tool; the rest of the day costs nothing."""
    from app.assist import featureuse

    day = today.isoformat()
    path = str(featureuse._path())
    with _lock:
        fresh = [i for i in ids if (path + day, i) not in _sent]
        if not fresh:
            return
        _sent.difference_update({k for k in _sent if k[0] != path + day})
        _sent.update((path + day, i) for i in fresh)
    featureuse.record([], fresh, today)


class ToolUseMiddleware:
    """Counts a tool as used when a request that uses it works."""

    def __init__(self, app) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        ids = used_by(scope["method"], scope["path"]) if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD", "OPTIONS") else []
        if not ids:
            return await self.app(scope, receive, send)
        status = 500

        async def watch(message) -> None:  # noqa: ANN001
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        await self.app(scope, receive, watch)
        if status < 400:
            try:
                from app.assist.api import _now

                await asyncio.to_thread(note, ids, _now().date())
            except Exception:  # noqa: BLE001 - counting never gets in the way
                logger.warning("couldn't count %s", ids, exc_info=True)
