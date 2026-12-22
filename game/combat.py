"""Фракция Abaddon и бой. Не зависит от pygame.

Враги стоят у планет белой звезды (стражи): у каждой планеты — по config.WHITE_ENEMIES_BY_LEVEL
кораблей (пока только уровень 2: один Abaddon Harbinger). Позиция стража — у края планеты под
углом ENEMY_GUARD_ANGLE; пояса вращаются, страж — вместе с планетой.

Бой (step): у оружия (модули kind="weapon") есть радиус и урон в секунду.
  * Линкор стреляет по первому врагу, оказавшемуся в радиусе (если их несколько — по ближайшему),
    и держит цель, пока она в радиусе; потом — ближайший другой.
  * Abaddon так же выбирает линкоры. Если он не занят линкором, а в радиусе — транспорт или
    майнер (без брони, hp=None), они уничтожаются сразу.
Урон идёт непрерывно (dps * dt); выстрелы (события "shot") — для анимации, раз в fire_interval.

ИИ стража (Abaddon.place): когда корабль игрока влетает в сектор, где стоит страж, через
ENEMY_REACT_DELAY (случайно, 1–5 с) страж летит туда же, где корабль: к объекту, у которого тот
стоит (или куда летит). Летает только между объектами; стреляет и в полёте, как только цель в радиусе.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import config
from .fleet import _turn, heading


# --- модули ---------------------------------------------------------------------------------
def weapons(modules) -> list[dict]:
    return [config.MODULES[m] for m in modules if config.MODULES.get(m, {}).get("kind") == "weapon"]


def dps_of(modules) -> float:
    return float(sum(w["dps"] for w in weapons(modules)))


def range_of(modules) -> float:
    return max((w["range"] for w in weapons(modules)), default=0.0)


def interval_of(modules) -> float:
    return min((w.get("fire_interval", 0.6) for w in weapons(modules)), default=0.6)


# --- враги ----------------------------------------------------------------------------------
@dataclass
class Enemy:
    id: int
    type: str                       # ключ config.ENEMY_TYPES
    system: str
    at: str                         # id объекта, у которого стоит (или от которого летит)
    slot: int = 0                   # номер у этого объекта
    dest: str | None = None         # куда летит (id объекта) — None: стоит у at
    hp: float = 0.0
    x: float = 0.0
    y: float = 0.0
    angle: float = 0.0
    aim: int | None = field(default=None, compare=False)      # id корабля-цели
    cooldown: float = field(default=0.0, compare=False)
    seen: set = field(default_factory=set, compare=False)      # корабли, уже замеченные в секторе
    alert: list | None = field(default=None, compare=False)    # [id корабля, сколько ждать] — реакция

    @property
    def spec(self) -> dict:
        return config.ENEMY_TYPES[self.type]

    @property
    def max_hp(self) -> float:
        return float(self.spec["hp"])

    @property
    def modules(self) -> list:
        return list(self.spec.get("modules", ()))

    def to_dict(self) -> dict:
        return {"id": self.id, "type": self.type, "system": self.system, "at": self.at, "slot": self.slot,
                "hp": round(self.hp, 2), "dest": self.dest, "x": round(self.x, 3), "y": round(self.y, 3),
                "angle": round(self.angle, 2)}

    @classmethod
    def from_dict(cls, d: dict) -> "Enemy":
        return cls(id=int(d["id"]), type=d["type"], system=d["system"], at=d["at"], slot=int(d.get("slot", 0)),
                   hp=float(d.get("hp", config.ENEMY_TYPES[d["type"]]["hp"])), dest=d.get("dest"),
                   x=float(d.get("x", 0.0)), y=float(d.get("y", 0.0)), angle=float(d.get("angle", 0.0)))


def guard_point(system, obj, slot: int = 0) -> tuple[float, float]:
    """Где стоит страж у объекта (планеты, станции, астероида)."""
    a = math.radians(config.ENEMY_GUARD_ANGLE + slot * 35.0)
    d = obj.radius + config.ENEMY_GUARD_GAP
    return obj.x + d * math.cos(a), obj.y + d * math.sin(a)


@dataclass
class Abaddon:
    """Все корабли фракции Abaddon."""
    enemies: list[Enemy] = field(default_factory=list)
    next_id: int = 1
    selected: int | None = None
    sizes: dict = field(default_factory=dict)          # (ширина, длина) по типам — задаёт отрисовка
    rng: random.Random = field(default_factory=random.Random, compare=False, repr=False)

    def spawn_white(self, system, level: int) -> list[Enemy]:
        """Стражи планет белой звезды уровня level."""
        out = []
        for planet in system.planets:
            slot = 0
            for kind, n in config.WHITE_ENEMIES_BY_LEVEL.get(level, {}).items():
                for _ in range(n):
                    e = Enemy(self.next_id, kind, system.kind, system.object_id(planet), slot,
                              hp=float(config.ENEMY_TYPES[kind]["hp"]))
                    self.next_id += 1
                    e.x, e.y = guard_point(system, planet, slot)
                    e.angle = heading(planet.x - e.x, planet.y - e.y)
                    self.enemies.append(e)
                    out.append(e)
                    slot += 1
        return out

    def clear(self, kind: str) -> None:
        self.enemies = [e for e in self.enemies if e.system != kind]
        if self.get(self.selected) is None:
            self.selected = None

    def get(self, eid: int | None) -> Enemy | None:
        return next((e for e in self.enemies if e.id == eid), None)

    @property
    def selected_enemy(self) -> Enemy | None:
        return self.get(self.selected)

    def in_system(self, kind: str) -> list[Enemy]:
        return [e for e in self.enemies if e.system == kind]

    def size(self, e: Enemy) -> tuple[float, float]:
        return self.sizes.get(e.type, (12.0, 18.0))

    def enemy_at(self, kind: str, x: float, y: float, tolerance: float = 0.0) -> Enemy | None:
        for e in self.in_system(kind):
            w, h = self.size(e)
            a = math.radians(e.angle)
            dx, dy = x - e.x, y - e.y
            lx = dx * math.cos(a) + dy * math.sin(a)
            ly = -dx * math.sin(a) + dy * math.cos(a)
            if abs(lx) <= w * 0.45 + tolerance and abs(ly) <= h * 0.48 + tolerance:
                return e
        return None

    def place(self, systems: dict, fleet, dt: float) -> None:
        """ИИ и движение: реакция на корабли в секторе, полёт к объекту, стоянка у объекта
        (пояса вращаются — страж вместе с объектом); нос — на цель, иначе по курсу / наружу."""
        for e in self.enemies:
            system = systems.get(e.system)
            if system is None:
                continue
            if dt > 0:
                self._think(e, system, fleet, dt)
            home = system.get_object(e.at)
            if e.dest is not None:
                dest = system.get_object(e.dest)
                if dest is None:
                    e.dest = None
                else:
                    tx, ty = guard_point(system, dest, e.slot)
                    dx, dy = tx - e.x, ty - e.y
                    dist = math.hypot(dx, dy)
                    step = e.spec.get("speed", 20.0) * max(dt, 0.0)
                    if dist <= step or dist < 1e-6:
                        e.at, e.dest = e.dest, None
                        e.slot = sum(1 for o in self.enemies if o is not e and o.dest is None
                                     and o.system == e.system and o.at == e.at)
                    else:
                        e.x += dx / dist * step
                        e.y += dy / dist * step
                        if fleet.get(e.aim) is None and dt > 0:
                            e.angle = _turn(e.angle, heading(dx, dy), config.SHIP_TURN_SPEED * dt)
            if e.dest is None and home is not None:
                obj = system.get_object(e.at)
                gx, gy = guard_point(system, obj, e.slot)
                if dt > 0 and math.hypot(gx - e.x, gy - e.y) > 0.5:     # доплыть до места стоянки
                    k = 1 - math.exp(-config.SHIP_SLOT_SMOOTHING * dt)
                    e.x += (gx - e.x) * k
                    e.y += (gy - e.y) * k
                else:
                    e.x, e.y = gx, gy
            tgt = fleet.get(e.aim) if e.aim is not None else None
            if tgt is not None:
                want = heading(tgt.x - e.x, tgt.y - e.y)
            elif e.dest is not None:
                continue
            elif home is not None:
                want = heading(home.x - e.x, home.y - e.y) + 180.0     # спиной к объекту — «на страже»
            else:
                continue
            e.angle = _turn(e.angle, want, config.SHIP_TURN_SPEED * 0.5 * dt) if dt > 0 else want % 360

    def _think(self, e: Enemy, system, fleet, dt: float) -> None:
        """Корабль игрока влетел в сектор стража → через 1–5 с страж летит туда же."""
        sector = system.sector_at(e.x, e.y)
        here = set()
        for s in fleet.ships:
            if s.system != e.system:
                continue
            if sector is not None and system.sector_at(s.x, s.y) is sector:
                here.add(s.id)
                if s.id not in e.seen and e.alert is None:
                    lo, hi = config.ENEMY_REACT_DELAY
                    e.alert = [s.id, self.rng.uniform(lo, hi)]
        e.seen = here
        if e.alert is None:
            return
        e.alert[1] -= dt
        if e.alert[1] > 0:
            return
        ship = fleet.get(e.alert[0])
        e.alert = None
        if ship is None or ship.system != e.system:
            return
        where = ship.at if ship.state != "flying" else ship.target
        if where and where != (e.dest or e.at) and system.get_object(where) is not None:
            e.dest = where

    def to_dict(self) -> dict:
        return {"next_id": self.next_id, "enemies": [e.to_dict() for e in self.enemies]}

    @classmethod
    def from_dict(cls, d: dict | None) -> "Abaddon":
        d = d or {}
        en = [Enemy.from_dict(x) for x in d.get("enemies", []) if x.get("type") in config.ENEMY_TYPES]
        nid = max([int(d.get("next_id", 1))] + [e.id + 1 for e in en])
        return cls(enemies=en, next_id=nid)


# --- бой ------------------------------------------------------------------------------------
def _dist(a, b) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


def _pick(shooter, current, candidates, rng_):
    """Цель: прежняя, пока она в радиусе; иначе — ближайшая в радиусе."""
    in_range = [c for c in candidates if _dist(shooter, c) <= rng_]
    if current is not None and current in in_range:
        return current
    return min(in_range, key=lambda c: _dist(shooter, c)) if in_range else None


def step(dt: float, fleet, force: Abaddon) -> list[tuple]:
    """Шаг боя. События:
      ("shot", "player"|"abaddon", shooter, target)  — выстрел (для анимации);
      ("killed_ship", ship, enemy) — корабль игрока уничтожен (уже убран из флота);
      ("killed_enemy", enemy, ship) — враг уничтожен (уже убран)."""
    events = []
    if dt <= 0 or not force.enemies:
        for s in fleet.ships:
            s.aim = None
        return events
    damage_e: dict = {}
    damage_s: dict = {}
    instakill: list = []
    # линкоры (и любые корабли с оружием)
    for s in fleet.ships:
        mods = s.modules
        rng_ = range_of(mods)
        if rng_ <= 0:
            s.aim = None
            continue
        foes = [e for e in force.in_system(s.system) if e.hp > 0]
        cur = force.get(s.aim)
        tgt = _pick(s, cur, foes, rng_)
        s.aim = tgt.id if tgt else None
        if tgt is None:
            s.cooldown = 0.0
            continue
        damage_e[tgt.id] = damage_e.get(tgt.id, 0.0) + dps_of(mods) * dt
        s.cooldown -= dt
        if s.cooldown <= 0:
            events.append(("shot", "player", s, tgt))
            s.cooldown += interval_of(mods)
    # Abaddon
    for e in force.enemies:
        mods = e.modules
        rng_ = range_of(mods)
        ships = [s for s in fleet.ships if s.system == e.system]
        armed = [s for s in ships if s.hp is not None and s.hp > 0]
        cur = fleet.get(e.aim)
        tgt = _pick(e, cur if cur in armed else None, armed, rng_)
        e.aim = tgt.id if tgt else None
        if tgt is not None:
            damage_s[tgt.id] = damage_s.get(tgt.id, 0.0) + dps_of(mods) * dt
            e.cooldown -= dt
            if e.cooldown <= 0:
                events.append(("shot", "abaddon", e, tgt))
                e.cooldown += interval_of(mods)
            continue
        e.cooldown = 0.0
        for s in ships:                                # транспорт / майнер в радиусе — сразу
            if s.hp is None and _dist(e, s) <= rng_ and s not in [k for k, _ in instakill]:
                instakill.append((s, e))
                events.append(("shot", "abaddon", e, s))
    # урон и потери
    for e in list(force.enemies):
        if e.id in damage_e:
            e.hp -= damage_e[e.id]
            if e.hp <= 0:
                e.hp = 0.0
                killer = next((s for s in fleet.ships if s.aim == e.id), None)
                force.enemies.remove(e)
                if force.selected == e.id:
                    force.selected = None
                events.append(("killed_enemy", e, killer))
    dead = []
    for s in fleet.ships:
        if s.id in damage_s:
            s.hp -= damage_s[s.id]
            if s.hp <= 0:
                s.hp = 0.0
                dead.append((s, next((e for e in force.enemies if e.aim == s.id), None)))
    dead += instakill
    for s, e in dead:
        if s in fleet.ships:
            fleet.ships.remove(s)
            if fleet.selected == s.id:
                fleet.selected = None
            events.append(("killed_ship", s, e))
    for e in force.enemies:                            # цель погибла — снять
        if e.aim is not None and fleet.get(e.aim) is None:
            e.aim = None
    return events
