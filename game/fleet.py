"""Корабли: орбиты, приказы, отсчёт до вылета, полёт, расход водорода. Не зависит от pygame.

Корабль всегда либо на орбите объекта (планеты, сканера, астероида), либо летит между ними.
Точка орбиты — чуть ниже объекта; корабли на одной орбите стоят в ряд по горизонтали,
их общий центр — точка орбиты. Стоящий корабль наклонён на IDLE_ANGLE вправо.

Приказ (ПКМ по объекту): запускается отсчёт LAUNCH_DELAY секунд, потом вылет.
Маршрут — список точек (route): пока корабль ждёт вылета или уже летит, ПКМ по новому
объекту добавляет следующую точку; долетев до точки, корабль сразу летит к следующей.
  * ПКМ по последней точке маршрута во время отсчёта — немедленный вылет;
  * ПКМ по точке маршрута (не последней) — точки после неё отменяются;
  * ПКМ по месту, где корабль стоит (во время отсчёта), — отмена всего маршрута.
Водород списывается в начале каждого перелёта: HYDROGEN_PER_UNIT за единицу расстояния.
Добавить точку можно, только если водорода хватает на весь оставшийся маршрут.

Угол корабля — в градусах по часовой стрелке от направления «вверх» (как нарисован спрайт).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from . import config

ORBIT, PENDING, FLYING = "orbit", "pending", "flying"


@dataclass
class Ship:
    id: int
    type: str                       # ключ config.SHIP_TYPES
    system: str                     # в какой системе ("home", "white", ...)
    at: str | None                  # id объекта, на орбите которого стоит (None — в полёте)
    x: float = 0.0
    y: float = 0.0
    angle: float = config.SHIP_IDLE_ANGLE
    state: str = ORBIT
    route: list = field(default_factory=list)   # точки маршрута (id объектов); route[0] — ближайшая
    countdown: float = 0.0          # сколько осталось до вылета (PENDING)
    dest: tuple | None = None       # точка назначения текущего перелёта (FLYING)
    leg_len: float = 0.0            # длина текущего перелёта (для полосы «сколько осталось»)
    relics: int = 0                 # сколько реликвий в трюме (транспорт возит одну)
    relics_scored: int = 0          # за сколько из них уже начислены очки БЗ (привезены домой)
    hp: float | None = None         # прочность (None — без брони: Abaddon уничтожает сразу)
    modules: list = field(default_factory=list)   # поставленные модули (ключи config.MODULES)
    repair_t: float = 0.0           # с какого момента (App.now) идёт ремонт; 0 — не ремонтируется
    aim: int | None = field(default=None, compare=False)     # по какому врагу стреляет (id)
    cooldown: float = field(default=0.0, compare=False)      # до следующего выстрела (вид)

    @property
    def spec(self) -> dict:
        return config.SHIP_TYPES[self.type]

    @property
    def target(self) -> str | None:
        """Ближайшая точка маршрута (куда летит или куда отправлен)."""
        return self.route[0] if self.route else None

    def to_dict(self) -> dict:
        return {"id": self.id, "type": self.type, "system": self.system, "at": self.at,
                "x": round(self.x, 3), "y": round(self.y, 3), "angle": round(self.angle, 2),
                "state": self.state, "route": list(self.route), "countdown": round(self.countdown, 3),
                "dest": list(self.dest) if self.dest else None, "leg_len": round(self.leg_len, 3),
                "relics": self.relics, "relics_scored": self.relics_scored,
                "hp": None if self.hp is None else round(self.hp, 2), "modules": list(self.modules),
                "repair_t": self.repair_t}

    @classmethod
    def from_dict(cls, d: dict) -> "Ship":
        route = d.get("route")
        if route is None:                                  # старый формат: одна цель
            route = [d["target"]] if d.get("target") else []
        return cls(id=int(d["id"]), type=d["type"], system=d["system"], at=d.get("at"),
                   x=float(d.get("x", 0)), y=float(d.get("y", 0)),
                   angle=float(d.get("angle", config.SHIP_IDLE_ANGLE)), state=d.get("state", ORBIT),
                   route=[str(r) for r in route], countdown=float(d.get("countdown", 0)),
                   dest=tuple(d["dest"]) if d.get("dest") else None, leg_len=float(d.get("leg_len", 0)),
                   relics=int(d.get("relics", 0)), relics_scored=int(d.get("relics_scored", 0)),
                   hp=float(d["hp"]) if d.get("hp") is not None else config.SHIP_TYPES[d["type"]].get("hp"),
                   modules=[m for m in d.get("modules", config.SHIP_TYPES[d["type"]].get("modules", ()))
                            if m in config.MODULES],
                   repair_t=float(d.get("repair_t", 0.0)))

    @property
    def max_hp(self) -> float | None:
        return self.spec.get("hp")

    @property
    def relic_capacity(self) -> int:
        return config.RELIC_CARGO.get(self.type, 0)

    def flight_left(self) -> float:
        """Сколько секунд осталось до конца текущего перелёта (FLYING), иначе 0."""
        if self.state != FLYING or not self.dest:
            return 0.0
        return math.hypot(self.dest[0] - self.x, self.dest[1] - self.y) / max(1e-6, self.spec["speed"])

    def flight_progress(self) -> float:
        """Доля пройденного пути текущего перелёта 0..1."""
        if self.state != FLYING or not self.dest or self.leg_len <= 0:
            return 0.0
        left = math.hypot(self.dest[0] - self.x, self.dest[1] - self.y)
        return max(0.0, min(1.0, 1.0 - left / self.leg_len))


def _turn(angle: float, target: float, max_step: float) -> float:
    """Поворот angle к target не больше чем на max_step градусов (по кратчайшему пути)."""
    diff = (target - angle + 180) % 360 - 180
    if abs(diff) <= max_step:
        return target % 360
    return (angle + math.copysign(max_step, diff)) % 360


def heading(dx: float, dy: float) -> float:
    """Угол направления (dx, dy) — по часовой стрелке от «вверх» (ось y экрана — вниз)."""
    return math.degrees(math.atan2(dx, -dy)) % 360


@dataclass
class Fleet:
    ships: list[Ship] = field(default_factory=list)
    next_id: int = 1
    selected: int | None = None
    # размеры кораблей в мировых единицах (ширина, длина) — задаёт отрисовка по спрайтам
    sizes: dict = field(default_factory=dict)

    # --- создание ------------------------------------------------------------------------
    def add(self, ship_type: str, system, obj) -> Ship:
        spec = config.SHIP_TYPES[ship_type]
        ship = Ship(self.next_id, ship_type, system.kind, system.object_id(obj), hp=spec.get("hp"),
                    modules=list(spec.get("modules", ())))
        self.next_id += 1
        self.ships.append(ship)
        x, y = self.slot(system, ship)
        ship.x, ship.y = x, y
        return ship

    @classmethod
    def starting(cls, home) -> "Fleet":
        """Стартовый флот: линкор и транспорт на орбите одной из планет стартового сектора."""
        fleet = cls()
        start = [p for p in home.visible_planets]
        planet = random.Random(home.seed + 99).choice(start) if start else home.planets[0]
        for t in config.START_SHIPS:
            fleet.add(t, home, planet)
        for s in fleet.ships:                      # сразу встать в ряд (без анимации)
            s.x, s.y = fleet.slot(home, s)
        return fleet

    # --- запросы -------------------------------------------------------------------------
    def get(self, ship_id: int | None) -> Ship | None:
        return next((s for s in self.ships if s.id == ship_id), None)

    @property
    def selected_ship(self) -> Ship | None:
        return self.get(self.selected)

    def in_system(self, kind: str) -> list[Ship]:
        return [s for s in self.ships if s.system == kind]

    def at_object(self, kind: str, oid: str) -> list[Ship]:
        """Корабли на орбите объекта (стоят или ждут вылета), по порядку id."""
        return sorted((s for s in self.ships if s.system == kind and s.at == oid and s.state != FLYING),
                      key=lambda s: s.id)

    def size(self, ship: Ship) -> tuple[float, float]:
        return self.sizes.get(ship.type, (10.0, 20.0))

    def slot(self, system, ship: Ship) -> tuple[float, float]:
        """Место корабля в ряду на орбите: общий центр ряда — точка орбиты."""
        obj = system.get_object(ship.at) if ship.at else None
        if obj is None:
            return ship.x, ship.y
        cx, cy = system.orbit_point(obj)
        group = self.at_object(system.kind, ship.at)
        i = group.index(ship) if ship in group else 0
        return cx + (i - (len(group) - 1) / 2) * config.SHIP_SPACING, cy

    def ship_at(self, kind: str, x: float, y: float, tolerance: float = 0.0) -> Ship | None:
        """Корабль под точкой (проверка по повёрнутому прямоугольнику спрайта)."""
        best = None
        for s in self.in_system(kind):
            w, h = self.size(s)
            a = math.radians(s.angle)
            dx, dy = x - s.x, y - s.y
            lx = dx * math.cos(a) + dy * math.sin(a)          # в системе координат корабля
            ly = -dx * math.sin(a) + dy * math.cos(a)
            if abs(lx) <= w * 0.42 + tolerance and abs(ly) <= h * 0.47 + tolerance:
                best = s                                      # последний — верхний на экране
        return best

    @staticmethod
    def cost(system, a: tuple, b: tuple) -> int:
        """Водород на перелёт между точками a и b."""
        rate = config.HYDROGEN_PER_UNIT.get(system.kind, config.HYDROGEN_PER_UNIT.get("default", 1.0))
        return int(math.ceil(math.hypot(b[0] - a[0], b[1] - a[1]) * rate))

    def route_cost(self, system, ship: Ship, route: list | None = None) -> int:
        """Водород на ещё не оплаченную часть маршрута (текущий перелёт уже оплачен)."""
        route = ship.route if route is None else route
        if ship.state == FLYING:
            start, legs = (route[0] if route else None), route[1:]
        else:
            start, legs = ship.at, route
        prev = system.get_object(start) if start else None
        total = 0
        for oid in legs:
            obj = system.get_object(oid)
            if prev is None or obj is None:
                break
            total += self.cost(system, system.orbit_point(prev), system.orbit_point(obj))
            prev = obj
        return total

    def order_cost(self, system, ship: Ship, oid: str) -> int:
        """Сколько водорода понадобится на маршрут, если добавить в него точку oid."""
        route = [oid] if ship.state == ORBIT else ship.route + [oid]
        return self.route_cost(system, ship, route)

    def trip_cost(self, system, ship: Ship, oid: str) -> int:
        """Водород на перелёт от места стоянки корабля до объекта oid."""
        here = system.get_object(ship.at) if ship.at else None
        there = system.get_object(oid)
        if here is None or there is None:
            return 0
        return self.cost(system, system.orbit_point(here), system.orbit_point(there))

    # --- приказы -------------------------------------------------------------------------
    def order(self, ship: Ship, system, obj, player) -> str:
        """ПКМ по объекту. Возвращает:
        pending (отсчёт пошёл) / queued (точка добавлена) / launched (вылет сразу) /
        truncated (точки после этой отменены) / cancelled (маршрут отменён) /
        no_fuel / full (слишком много точек) / invalid."""
        if obj is None or ship.system != system.kind:
            return "invalid"
        oid = system.object_id(obj)
        hydrogen = player.currencies.get("hydrogen", 0)
        if ship.state == ORBIT:
            if oid == ship.at:
                return "invalid"
            if self.order_cost(system, ship, oid) > hydrogen:
                return "no_fuel"
            ship.state, ship.route, ship.countdown = PENDING, [oid], config.SHIP_LAUNCH_DELAY
            return "pending"
        # отсчёт или полёт
        if ship.state == PENDING and oid == ship.at:          # ПКМ туда, где стоит, — отмена
            self.cancel(ship)
            return "cancelled"
        if oid in ship.route:
            if oid == ship.route[-1]:
                if ship.state == PENDING:                     # повторный ПКМ по цели — сразу
                    return "launched" if self.launch(ship, system, player) else "no_fuel"
                return "invalid"
            del ship.route[ship.route.index(oid) + 1:]        # отменить точки после этой
            return "truncated"
        if len(ship.route) >= config.SHIP_MAX_WAYPOINTS:
            return "full"
        if self.order_cost(system, ship, oid) > hydrogen:
            return "no_fuel"
        ship.route.append(oid)
        return "queued"

    def cancel(self, ship: Ship) -> bool:
        if ship.state == PENDING:
            ship.state, ship.route, ship.countdown = ORBIT, [], 0.0
            return True
        return False

    def launch(self, ship: Ship, system, player) -> bool:
        """Начать перелёт к route[0] (оплатив его). False — не хватило водорода / нет цели:
        корабль остаётся на орбите, маршрут сбрасывается."""
        target = system.get_object(ship.target) if ship.target else None
        cost = self.trip_cost(system, ship, ship.target) if target is not None else 0
        if target is None or cost > player.currencies.get("hydrogen", 0):
            ship.state, ship.route, ship.countdown, ship.dest = ORBIT, [], 0.0, None
            return False
        player.currencies["hydrogen"] -= cost
        ship.state, ship.at, ship.countdown = FLYING, None, 0.0
        ship.dest = system.orbit_point(target)
        ship.leg_len = max(1e-6, math.hypot(ship.dest[0] - ship.x, ship.dest[1] - ship.y))
        return True

    # --- телепорт и сверхновая --------------------------------------------------------------
    def teleport(self, ship: Ship, system, obj) -> None:
        """Мгновенно перенести корабль на орбиту объекта в другой (или этой же) системе."""
        ship.system, ship.at = system.kind, system.object_id(obj)
        ship.state, ship.route, ship.countdown, ship.dest = ORBIT, [], 0.0, None
        ship.angle = config.SHIP_IDLE_ANGLE
        ship.x, ship.y = self.slot(system, ship)

    def resolve_supernova(self, kind: str, gate_oid: str, home, home_obj) -> tuple[list, list]:
        """Звезда системы kind взорвалась. Корабли, стоящие на вратах (gate_oid), переносятся
        домой на орбиту home_obj; все остальные в этой системе уничтожаются.
        Возвращает (спасённые, уничтоженные)."""
        saved, lost = [], []
        for s in list(self.ships):
            if s.system != kind:
                continue
            if s.state != FLYING and s.at == gate_oid and home_obj is not None:
                self.teleport(s, home, home_obj)
                saved.append(s)
            else:
                self.ships.remove(s)
                lost.append(s)
        if self.selected is not None and self.get(self.selected) is None:
            self.selected = None
        return saved, lost

    # --- время ---------------------------------------------------------------------------
    def update(self, dt: float, systems: dict, player) -> list[Ship]:
        """Шаг симуляции. Возвращает корабли, которым не хватило водорода на очередной перелёт
        (они остались на орбите, маршрут сброшен)."""
        failed = []
        for s in self.ships:
            system = systems.get(s.system)
            if system is None:
                continue
            if s.state == PENDING:
                s.countdown -= dt
                if s.countdown <= 0 and not self.launch(s, system, player):
                    failed.append(s)
            if s.state == FLYING and s.dest:
                # цель движется (пояса вращаются) — доворачиваем к её текущей орбите
                target = system.get_object(s.target) if s.target else None
                if target is not None:
                    s.dest = system.orbit_point(target)
                dx, dy = s.dest[0] - s.x, s.dest[1] - s.y
                dist = math.hypot(dx, dy)
                step = s.spec["speed"] * dt
                if dist > 1e-6:
                    s.angle = _turn(s.angle, heading(dx, dy), config.SHIP_TURN_SPEED * dt)
                if dist <= step:                               # прилетел в точку маршрута
                    s.x, s.y = s.dest
                    s.at = s.route.pop(0) if s.route else None
                    s.state, s.dest = ORBIT, None
                    if s.route and not self.launch(s, system, player):   # сразу к следующей
                        failed.append(s)
                else:
                    s.x += dx / dist * step
                    s.y += dy / dist * step
            elif s.state in (ORBIT, PENDING):
                # плавно занять место в ряду и вернуть «стояночный» наклон
                tx, ty = self.slot(system, s)
                k = 1 - math.exp(-config.SHIP_SLOT_SMOOTHING * dt)
                s.x += (tx - s.x) * k
                s.y += (ty - s.y) * k
                s.angle = _turn(s.angle, config.SHIP_IDLE_ANGLE, config.SHIP_TURN_SPEED * dt)
        return failed

    # --- сохранение ----------------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"next_id": self.next_id, "selected": self.selected,
                "ships": [s.to_dict() for s in self.ships]}

    @classmethod
    def from_dict(cls, data: dict) -> "Fleet":
        f = cls(ships=[Ship.from_dict(d) for d in data.get("ships", []) if d.get("type") in config.SHIP_TYPES])
        f.next_id = max([int(data.get("next_id", 1))] + [s.id + 1 for s in f.ships])
        f.selected = data.get("selected") if f.get(data.get("selected")) else None
        return f
