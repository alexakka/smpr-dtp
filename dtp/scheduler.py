"""Планувальник: запускає розрахунок на початку кожної зміни та плановий збір даних."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .service import DispatchService

log = logging.getLogger("dtp.scheduler")


def shift_job(service: DispatchService) -> None:
    try:
        res = service.run_shift_job()
        log.info("Зміна %s: %s", res.plan.label, res.dispatch.reason)
    except Exception:
        log.exception("Не вдалося сформувати план зміни")


def collector_job(service: DispatchService, key: str) -> None:
    ok, msg = service.run_collector(key)
    log.log(logging.INFO if ok else logging.WARNING, "Колектор %s: %s", key, msg)


def build_scheduler(service: DispatchService) -> BlockingScheduler:
    tz = service.cfg.tz
    sched = BlockingScheduler(timezone=tz)
    # Початок зміни: 00:00, 06:00, 12:00, 18:00
    sched.add_job(shift_job, CronTrigger(hour="0,6,12,18", minute=0, timezone=tz), args=[service], id="shift")
    sched.add_job(collector_job, IntervalTrigger(hours=1), args=[service, "weather"], id="weather")
    sched.add_job(collector_job, IntervalTrigger(minutes=30), args=[service, "traffic"], id="traffic")
    sched.add_job(collector_job, CronTrigger(hour=3, minute=0, timezone=tz), args=[service, "accidents"], id="accidents")
    return sched
