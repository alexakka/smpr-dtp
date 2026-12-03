"""Сервіс сповіщення: формує повідомлення для обраних комірок і пише їх у журнал.

Повторне сповіщення про той самий план не надсилається. Канали
відокремлені від логіки: поки що єдиний канал — журнал у БД. Щоб додати
Telegram/email/webhook, достатньо реалізувати Channel.send.
"""
from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from . import db, repo
from .config import Config, shift_label
from .planning import PlanResult, coord_link

log = logging.getLogger("dtp.notify")

RECIPIENTS = {"patrol": "Патрульна поліція", "ambulance": "Швидка допомога"}


@dataclass
class Message:
    recipient: str
    cell_id: int
    rank: int
    level: str
    mu: float
    rr: float
    shift_label: str
    date: str
    lat: float
    lon: float

    @property
    def text(self) -> str:
        return (
            f"[{RECIPIENTS[self.recipient]}] Зміна {self.date} {self.shift_label}. "
            f"Пріоритет №{self.rank}, комірка {self.cell_id}, рівень «{self.level}». "
            f"Очікувана кількість ДТП μ = {self.mu:.5f}, відносний ризик RR = {self.rr:.2f}. "
            f"Координати: {coord_link(self.lat, self.lon)}"
        )

    def payload(self) -> dict:
        return {
            "recipient": self.recipient,
            "date": self.date,
            "shift": self.shift_label,
            "rank": self.rank,
            "cell_id": self.cell_id,
            "level": self.level,
            "mu": self.mu,
            "rr": self.rr,
            "lat": self.lat,
            "lon": self.lon,
            "map_url": coord_link(self.lat, self.lon),
        }


class Channel(ABC):
    name = "channel"

    @abstractmethod
    def send(self, message: Message) -> str:
        """Надсилає повідомлення. Повертає статус для журналу."""


class JournalChannel(Channel):
    """Поки що сповіщення лише записуються в журнал."""

    name = "journal"

    def send(self, message: Message) -> str:
        log.info(message.text)
        return "записано в журнал"


@dataclass
class DispatchResult:
    status: str  # sent | duplicate | skipped
    count: int
    reason: str
    plan_id: int | None = None


class NotificationService:
    def __init__(self, cfg: Config, channels: list[Channel] | None = None):
        self.cfg = cfg
        self.channels = channels or [JournalChannel()]

    def build_messages(self, plan: PlanResult) -> list[Message]:
        msgs: list[Message] = []
        for r in plan.plan_cells.itertuples():
            for recipient in RECIPIENTS:
                msgs.append(
                    Message(
                        recipient=recipient,
                        cell_id=int(r.cell_id),
                        rank=int(r.rank),
                        level=r.level,
                        mu=float(r.mu_shift),
                        rr=float(r.rr),
                        shift_label=shift_label(plan.shift),
                        date=plan.date.isoformat(),
                        lat=float(r.lat),
                        lon=float(r.lon),
                    )
                )
        return msgs

    def dispatch(self, plan: PlanResult, plan_id: int) -> DispatchResult:
        """Надсилає повідомлення для плану, якщо для нього їх ще не було."""
        with db.session(self.cfg.db_path) as conn:
            if repo.plan_has_notifications(conn, plan_id):
                return DispatchResult("duplicate", 0, "Повідомлення для цього плану вже надсилалися", plan_id)
            now_s = datetime.now(self.cfg.tz).isoformat(timespec="seconds")
            rows = []
            for msg in self.build_messages(plan):
                for ch in self.channels:
                    status = ch.send(msg)
                    rows.append(
                        {
                            "plan_id": plan_id,
                            "created_at": now_s,
                            "channel": ch.name,
                            "recipient": msg.recipient,
                            "cell_id": msg.cell_id,
                            "rank": msg.rank,
                            "level": msg.level,
                            "mu": msg.mu,
                            "rr": msg.rr,
                            "status": status,
                            "text": msg.text,
                            "payload_json": json.dumps(msg.payload(), ensure_ascii=False),
                        }
                    )
            repo.insert_notifications(conn, rows)
        return DispatchResult("sent", len(rows), "Повідомлення сформовано та збережено в журналі", plan_id)
