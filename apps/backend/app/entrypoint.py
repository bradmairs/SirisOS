import asyncio
import logging
import os
from contextlib import asynccontextmanager

from app import quiet
from app.main import app
from app.services.json_store import ReadScopeMiddleware

from app.api.engineering_calculations import router as engineering_calculations_router
from app.api.engineering_calculators import router as engineering_calculators_router
from app.api.engineering_standards import router as engineering_standards_router
from app.api.project_relationships import router as project_relationships_router
from app.api.projects import router as projects_router
from app.api.sirishydro import router as sirishydro_router
from app.access.api import router as access_router
from app.attention.api import router as attention_router
from app.backup import service as backups
from app.backup.api import router as backup_router
from app.brief.api import router as brief_router
from app.calendar.api import router as calendar_router
from app.command.api import router as command_router
from app.career.api import router as career_router
from app.home.api import router as home_router
from app.hub.api import router as hub_router
from app.links.api import router as links_router
from app.hub import history as status_history
from app.hub.service import get_hub
from app.push import notifier as push_notifier
from app.push.api import act_router as push_act_router
from app.push.api import router as push_router
from app.search.api import router as search_router
from app.siris_projects.api import router as siris_projects_router
from app.security.api import router as security_router
from app.devices.api import router as devices_router
from app.tasks.api import router as tasks_router
from app.wrapup.api import router as wrapup_router
from app.review.api import router as review_router
from app.fitness.api import router as fitness_router
from app.terminal.api import router as terminal_router
from app.trends.api import router as trends_router
from app.goals.api import router as goals_router
from app.house.api import router as house_router
from app.resurface.api import router as resurface_router
from app.maintenance.api import router as maintenance_router
from app.netwatch.api import router as netwatch_router
from app.plants.api import router as plants_router
from app.fitness.shoes_api import router as shoes_router
from app.register.api import router as register_router
from app.power.api import router as power_router
from app.standby.api import router as standby_router
from app.gym.api import router as gym_router, voice_router as gym_voice_router
from app.machine.api import router as machine_router
from app.share.api import router as share_router
from app.ask.api import router as ask_router
from app.handbook.api import router as handbook_router
from app.updates.api import router as updates_router
from app.wall.api import router as wall_router
from app.work.api import router as work_router
from app.homelab.api import router as homelab_router
from app.mind.api import router as mind_router
from app.renewals.api import router as renewals_router
from app.glance.api import router as glance_router
from app.wrist.api import router as wrist_router
from app.training.api import public_router as training_public_router
from app.training.api import router as training_router
from app.setup.api import router as setup_router
from app.health.api import router as health_router
from app.life.api import router as life_router
from app.photo_receipts.api import router as photo_receipts_router
from app.budget.api import router as budget_router, tap_router as budget_tap_router
from app.tax.api import router as tax_router
from app.cron.api import router as cron_router
from app.serverpower.api import router as server_power_router
from app.jobs_api import router as jobs_router
from app.ups.api import router as ups_router
from app.engineering.minutes_api import router as minutes_router
from app.timeline_api import router as timeline_router
from app.trails.api import router as trails_router
from app.trails.explore_api import router as trails_explore_router
from app.meals.api import router as meals_router
from app.travel.api import router as travel_router
from app.recap.api import router as recap_router
from app.routines.api import router as routines_router
from app.assist.api import router as assist_router
from app.week.api import router as week_router
from app.smart.api import router as smart_router
from app.smart.api2 import router as smart2_router
from app.everyday.api import router as everyday_router
from app.life_pages_api import router as life_pages_router
from app.live import router as live_router
from app.batch import router as batch_router
from app.upkeep_api import router as upkeep_router

# app.main owns health and sign-in. Every feature router is mounted here so
# production startup has one explicit registry, and CI can guard against
# shipping an unregistered API module (ADR 106: hub + engineering module; ADR 108: daily brief; ADR 109: search; ADR 111: career).
for router in (
    smart_router,
    smart2_router,
    everyday_router,
    hub_router,
    home_router,
    brief_router,
    calendar_router,
    attention_router,
    search_router,
    security_router,
    devices_router,
    tasks_router,
    command_router,
    siris_projects_router,
    wrapup_router,
    review_router,
    fitness_router,
    backup_router,
    access_router,
    terminal_router,
    week_router,
    trends_router,
    goals_router,
    house_router,
    resurface_router,
    maintenance_router,
    plants_router,
    shoes_router,
    netwatch_router,
    power_router,
    standby_router,
    gym_router,
    gym_voice_router,
    machine_router,
    share_router,
    ask_router,
    handbook_router,
    updates_router,
    wall_router,
    work_router,
    register_router,
    homelab_router,
    mind_router,
    renewals_router,
    glance_router,
    wrist_router,
    training_router,
    training_public_router,
    setup_router,
    health_router,
    life_router,
    photo_receipts_router,  # 12.97.0
    budget_router,
    budget_tap_router,
    tax_router,
    jobs_router,  # 12.7
    cron_router,  # 12.58
    server_power_router,  # 12.83.0
    ups_router,  # 12.84.0
    batch_router,  # 12.74.0
    upkeep_router,  # 12.64
    live_router,  # 12.65
    life_pages_router,  # 12.66
    minutes_router,  # 12.17
    timeline_router,  # 12.9
    trails_explore_router,  # 12.6: before /{walk_id}
    trails_router,
    meals_router,
    travel_router,
    recap_router,
    routines_router,
    assist_router,
    career_router,
    links_router,
    push_router,
    push_act_router,
    engineering_calculations_router,
    engineering_calculators_router,
    engineering_standards_router,
    sirishydro_router,
    projects_router,
    project_relationships_router,
):
    app.include_router(router)

app.add_middleware(ReadScopeMiddleware)  # 12.63: two changes at once both keep


def status_history_enabled() -> bool:
    return os.getenv("SIRISOS_STATUS_SAMPLER", "1") not in ("0", "false", "no")


_default_lifespan = app.router.lifespan_context


@asynccontextmanager
async def lifespan(application):
    """Starts the phone-notification loop (push/notifier.py) and the nightly
    backup (backup/service.py) beside the default lifespan, and stops them on shutdown."""
    async with _default_lifespan(application) as state:
        from app.photo_receipts import service as photo_receipts

        try:  # 12.110.1: before anything reads the car log
            await asyncio.to_thread(photo_receipts.undo_parking)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger(__name__).warning("Couldn't take 12.110.0's parking out of the car log: %s", exc)
        tasks = [asyncio.create_task(push_notifier.loop())] if push_notifier.enabled() else []
        if status_history_enabled():
            tasks.append(asyncio.create_task(status_history.sampler(get_hub)))
        if backups.enabled():
            tasks.append(asyncio.create_task(backups.loop()))
        from app import speed

        tasks.append(asyncio.create_task(speed.loop()))  # 12.64

        from app.power import service as power

        if power.enabled():
            tasks.append(asyncio.create_task(power.loop(get_hub)))
        from app.ups import service as ups

        tasks.append(asyncio.create_task(ups.loop()))  # 12.84.0: does nothing until there's a UPS to ask
        from app import selftest
        from app.hub import watch

        if watch.enabled():
            from app.gym import api as gym_api

            tasks.append(asyncio.create_task(watch.loop(get_hub)))
            tasks.append(asyncio.create_task(gym_api.resend_loop(get_hub)))  # workouts SirisAI missed (8.6)
        if selftest.enabled():
            tasks.append(asyncio.create_task(selftest.loop()))
        if os.getenv("SIRISOS_STANDARDS_UPDATES", "on").lower() not in ("off", "0", "false"):
            from app.engineering import standards_updates

            tasks.append(asyncio.create_task(standards_updates.loop()))  # 11.21: new versions of standards, weekly
        try:  # 12.17: minutes that were being written when SirisOS stopped
            from app.engineering import minutes as meeting_minutes

            meeting_minutes.resume_unfinished()
        except Exception:  # noqa: BLE001
            quiet.note()
            pass
        from app.trails import places as trail_places

        if trail_places.enabled():
            tasks.append(asyncio.create_task(trail_places.loop()))  # 12.1: walks named from where they went
        if photo_receipts.enabled():
            tasks.append(asyncio.create_task(photo_receipts.loop()))  # 12.97.0: receipts from Apple Photos
        try:
            yield state
        finally:
            for task in tasks:
                task.cancel()
            from app import speed
            from app.services import row_store

            await asyncio.to_thread(speed.flush)
            await asyncio.to_thread(row_store.settle_all)  # 12.65: the JSON copies up to date


app.router.lifespan_context = lifespan


__all__ = ["app"]
