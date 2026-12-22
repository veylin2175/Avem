"""Исследовательская станция: постройка, очередь изучения реликвий. Не зависит от pygame.

Станцию игрок ставит в домашней системе (окно SPACE STATIONS → RESEARCH STATION). Транспорт
с реликвией, прилетевший на её орбиту, сам выгружает реликвию в очередь (мест — slots:
сначала RESEARCH_SLOTS, докупаются за кристаллы до RESEARCH_SLOTS_MAX). Изучается одна
реликвия за раз, RESEARCH_TIME секунд; следующая начинается, как только закончится предыдущая
(даже если изученную ещё не открыли). Изученная остаётся на своём месте «открытой», пока игрок
не нажмёт Open — тогда она даёт RESEARCH_REWARD и исчезает, остальные сдвигаются.
Таймеры — реальное время (идут и при выключенной игре).

Место очереди — dict: added (когда привезли), start (когда началось изучение или None).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import config
from .hexgrid import Hex
from .starsystem import Station, StarSystem, valid_station_site

NONE, BUILDING, READY = "none", "building", "ready"
STATION_NAME = "Research Station"
TARGET = "research"                      # id станции: "station:research"


@dataclass
class ResearchProgram:
    pos: tuple | None = None             # (x, y) станции в домашней системе (без поворота поясов)
    ready_at: float = 0.0                # когда достроится
    queue: list = field(default_factory=list)   # места очереди: {"added", "start"}
    slots_count: int = config.RESEARCH_SLOTS
    researched: int = 0                  # сколько изученных реликвий открыто
    _notified: int = field(default=0, compare=False, repr=False)   # сколько «изучено» уже объявлено

    # --- запросы -------------------------------------------------------------------------
    @property
    def built(self) -> int:
        return 1 if self.pos is not None else 0

    def state(self, now: float) -> str:
        if self.pos is None:
            return NONE
        return BUILDING if now < self.ready_at else READY

    def build_left(self, now: float) -> float:
        return max(0.0, self.ready_at - now)

    @property
    def full(self) -> bool:
        return len(self.queue) >= self.slots_count

    @staticmethod
    def _done(e, now) -> bool:
        return e["start"] is not None and now >= e["start"] + config.RESEARCH_TIME

    def done_count(self, now: float) -> int:
        return sum(1 for e in self.queue if self._done(e, now))

    def slots(self, now: float) -> list[dict]:
        """Места очереди для окна: state = researching / queued / done / empty, left, frac."""
        out = []
        for i in range(self.slots_count):
            if i >= len(self.queue):
                out.append(dict(state="empty", left=0.0, frac=0.0))
                continue
            e = self.queue[i]
            if self._done(e, now):
                out.append(dict(state="done", left=0.0, frac=1.0))
            elif e["start"] is not None:
                left = max(0.0, e["start"] + config.RESEARCH_TIME - now)
                out.append(dict(state="researching", left=left, frac=1.0 - left / config.RESEARCH_TIME))
            else:
                out.append(dict(state="queued", left=config.RESEARCH_TIME, frac=0.0))
        return out

    def can_add_slot(self, crystals: int) -> bool:
        return self.slots_count < config.RESEARCH_SLOTS_MAX and crystals >= config.RESEARCH_SLOT_COST

    # --- действия ------------------------------------------------------------------------
    def can_build(self, credits: int) -> bool:
        return self.built < config.RESEARCH_LIMIT and credits >= config.RESEARCH_COST

    def place(self, home: StarSystem, x: float, y: float, player, now: float) -> bool:
        """Поставить станцию (списывает кредиты). False — нельзя (место, деньги, лимит)."""
        if not self.can_build(player.currencies.get("credits", 0)) or not valid_station_site(home, x, y):
            return False
        player.currencies["credits"] -= config.RESEARCH_COST
        bx, by = home.to_base(x, y)
        self.pos = (float(bx), float(by))
        self.ready_at = now + config.RESEARCH_BUILD_TIME
        self.attach(home, now)
        home.set_time(home.rot_time)
        return True

    def attach(self, home: StarSystem, now: float) -> Station | None:
        home.remove_station(TARGET)
        if self.pos is None:
            return None
        x, y = self.pos
        sector = home.base_sector_at(x, y)
        st = Station(STATION_NAME, config.STATION_RADIUS, sector.hex if sector else Hex(0, 0), x, y,
                     target=TARGET, kind="research", ready=now >= self.ready_at)
        home.stations.append(st)
        self._notified = self.done_count(now)       # уже изученные не объявлять заново
        return st

    def add_relic(self, now: float) -> bool:
        """Принять реликвию в очередь. False — станции нет / строится / очередь полна."""
        if self.state(now) != READY or self.full:
            return False
        self.queue.append({"added": now, "start": None})
        self._advance(now)
        return True

    def add_slot(self, player) -> bool:
        """Докупить место в очереди за RESEARCH_SLOT_COST кристаллов."""
        if not self.can_add_slot(player.currencies.get("crystals", 0)):
            return False
        player.currencies["crystals"] -= config.RESEARCH_SLOT_COST
        self.slots_count += 1
        return True

    def open(self, index: int, player, now: float) -> dict | None:
        """Open у изученной реликвии: награда, реликвия исчезает, остальные сдвигаются.
        Возвращает награду (dict валют) или None."""
        if not (0 <= index < len(self.queue)) or not self._done(self.queue[index], now):
            return None
        self.queue.pop(index)
        self._notified = max(0, self._notified - 1)
        self.researched += 1
        for k, v in config.RESEARCH_REWARD.items():
            player.currencies[k] = player.currencies.get(k, 0) + v
        return dict(config.RESEARCH_REWARD)

    def _advance(self, now: float) -> None:
        """Запустить изучение следующих по очереди: одна за раз, следующая — сразу по окончании
        предыдущей (или с момента, когда её привезли, если лаборатория простаивала)."""
        while True:
            if any(e["start"] is not None and not self._done(e, now) for e in self.queue):
                return                                  # что-то изучается
            waiting = next((e for e in self.queue if e["start"] is None), None)
            if waiting is None:
                return
            ends = [e["start"] + config.RESEARCH_TIME for e in self.queue if e["start"] is not None]
            free = max(ends) if ends else waiting["added"]
            waiting["start"] = max(free, waiting["added"])

    def update(self, home: StarSystem, now: float) -> list[str]:
        """Продвинуть таймеры. События: "built", "researched" (по одному на каждую изученную)."""
        events = []
        st = home.get_object(f"station:{TARGET}")
        if st is not None and not st.ready:
            t = config.RESEARCH_BUILD_TIME
            st.progress = 1.0 if t <= 0 else min(1.0, 1.0 - (self.ready_at - now) / t)
            if now >= self.ready_at:
                st.ready, st.progress = True, 1.0
                events.append("built")
        self._advance(now)
        done = self.done_count(now)
        events += ["researched"] * max(0, done - self._notified)
        self._notified = done
        return events

    # --- сохранение ----------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"pos": list(self.pos) if self.pos else None, "ready_at": self.ready_at,
                "queue": [dict(e) for e in self.queue], "slots": self.slots_count,
                "researched": self.researched}

    @classmethod
    def from_dict(cls, d: dict | None) -> "ResearchProgram":
        d = d or {}
        pos = d.get("pos")
        queue = []
        for e in d.get("queue") or []:
            if isinstance(e, dict):
                queue.append({"added": float(e.get("added") or 0.0), "start": e.get("start")})
            else:                                      # старый формат: момент начала или None
                queue.append({"added": float(e or 0.0), "start": e})
        slots = max(config.RESEARCH_SLOTS, min(config.RESEARCH_SLOTS_MAX, int(d.get("slots") or config.RESEARCH_SLOTS)))
        return cls(pos=tuple(pos) if pos else None, ready_at=float(d.get("ready_at") or 0.0),
                   queue=queue[:slots], slots_count=slots, researched=int(d.get("researched") or 0))
