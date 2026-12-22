"""Главный цикл: окно, обработка ввода, обновление камеры и отрисовка."""
from __future__ import annotations

import math
import os
import random
import sys
import time

import pygame
import pygame.gfxdraw

from . import config
from .camera import Camera
from .fleet import FLYING, Fleet
from . import gpu, savegame
from .player import Player
from .render import Renderer
from .ships_view import SHIP_DIR, ShipView, sprite_path
from .whitestar import FOUND, WhiteStarProgram, scan_cost
from .research import ResearchProgram
from . import combat
from .combat import Abaddon
from .combat_view import CombatView
from .speedup import crystals_for
from .stations import LONG, SHORT, SectorScanners, Shipyard, scan_circle


def object_title(obj) -> str:
    """Как объект называется в панели корабля: «WHITE STAR SCANNER», «Asteroid», имя планеты."""
    from .starsystem import Asteroid, Planet, Station
    if isinstance(obj, Planet):
        return obj.name
    if isinstance(obj, Asteroid):
        return "Asteroid"
    if isinstance(obj, Station):
        if obj.kind == "research":
            return "RESEARCH STATION"
        if obj.kind in ("srscan", "lrscan", "shipyard"):
            return obj.name.upper()
        if obj.kind == "gate":
            return "WHITE STAR GATE"
        names = {"white": "WHITE STAR SCANNER", "blue": "BLUE STAR SCANNER", "purple": "QUANTUM STAR SCANNER",
                 "black": "BLACK HOLE SCANNER"}
        return names.get(obj.target, obj.name.upper())
    return "—"
from .fleet import ORBIT
from .ui import UI, HudInfo, fmt_time
from .hexgrid import Hex
from .skins import SkinManager
from .starsystem import (generate_star_system, generate_system, generate_white_system,
                         valid_station_site, white_planets, white_rings)
from . import supernova

DRAG_BUTTONS = (1, 2, 3)   # ЛКМ, колёсико (нажатие), ПКМ. Кнопки 4/5 — это старые «события колёсика».
CLICK_SLOP = 5             # если мышь сдвинулась меньше чем на столько пикселей — это клик, а не перетаскивание


def _bindings() -> dict[str, tuple[set[int], set[int]]]:
    """Действие → (коды клавиш, скан-коды).

    Скан-коды — это физические клавиши, поэтому управление работает и при
    русской раскладке (R, H, WASD остаются на своих местах).
    """
    k = pygame
    return {
        "quit": ({k.K_ESCAPE}, set()),
        "go:home": ({k.K_h}, {k.KSCAN_H}),         # H — home: домой, к жёлтой звезде
        "new_system": ({k.K_F5}, set()),            # F5 — новый мир
        "toggle_help": ({k.K_F1}, set()),
        "show_all": ({k.K_HOME, k.K_0, k.K_KP0}, {k.KSCAN_0, k.KSCAN_KP_0}),
        "toggle_grid": ({k.K_g}, {k.KSCAN_G}),
        "dev_reveal": ({k.K_RIGHTBRACKET}, {k.KSCAN_RIGHTBRACKET}),   # ] — режим разработчика
        "next_skin": ({k.K_k}, {k.KSCAN_K}),     # K — следующий скин
        "zoom_in": ({k.K_PLUS, k.K_EQUALS, k.K_KP_PLUS}, {k.KSCAN_EQUALS, k.KSCAN_KP_PLUS}),
        "zoom_out": ({k.K_MINUS, k.K_KP_MINUS}, {k.KSCAN_MINUS, k.KSCAN_KP_MINUS}),
        "left": ({k.K_LEFT, k.K_a}, {k.KSCAN_A}),
        "right": ({k.K_RIGHT, k.K_d}, {k.KSCAN_D}),
        "up": ({k.K_UP, k.K_w}, {k.KSCAN_W}),
        "down": ({k.K_DOWN, k.K_s}, {k.KSCAN_S}),
        # Переходы к звёздам: клавиши из config.STAR_TYPES (M — белая, B — голубая, ...)
        **{f"go:{kind}": ({pygame.key.key_code(spec["key"].lower())},
                          {getattr(pygame, f"KSCAN_{spec['key'].upper()}")})
           for kind, spec in config.STAR_TYPES.items()},
    }


def _enable_windows_dpi_awareness() -> None:
    """Без этого при масштабе Windows 125–150% полноэкранная картинка
    рендерится в уменьшенном разрешении и растягивается (выглядит мыльно)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)   # Windows 8.1+
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()        # Windows Vista/7
    except Exception:
        pass


class App:
    def __init__(
        self,
        seed: int | None = None,
        size: tuple[int, int] = config.WINDOW_SIZE,
        fullscreen: bool = config.FULLSCREEN,
        save_path: str | None = None,
        load_save: bool = True,
    ):
        _enable_windows_dpi_awareness()
        # Инициализируем только видео и шрифты: звук не нужен (и без звуковой карты не упадёт).
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_caption(config.WINDOW_TITLE)
        self.window_size = size
        self.fullscreen = fullscreen
        self.time_s = 0.0                    # время с запуска — для анимаций скинов
        self.gpu = None
        self.bodies = None                   # планеты/астероиды на видеокарте (planets_gl)
        self.ship_gl = None                  # корабли на видеокарте (ships_gl)
        self.enemy_gl = None                 # корабли Abaddon на видеокарте (палитра «abyss»)
        self.dev_reveal = False              # ] — все сектора открыты (временно, для разработки)
        self._dev_opened: dict[str, set] = {}   # система → сектора, открытые только этим режимом
        if gpu.available():
            try:
                self.gpu = gpu.GPUDisplay()
                self.skins = SkinManager(gpu=True, default_key=config.DEFAULT_SKIN)
                self.screen = self._set_display_mode()
            except Exception as e:           # нет OpenGL 3.3 / драйвера — работаем без видеокарты
                import traceback
                traceback.print_exc()
                print(f"[gpu] OpenGL недоступен, включён программный режим: {e}")
                self.gpu = None
        if self.gpu is None:
            self.skins = SkinManager(gpu=False, default_key=config.DEFAULT_SKIN)
            self.screen = self._set_display_mode()
        self.clock = pygame.time.Clock()
        self.renderer = Renderer()
        self.renderer.gl_bodies = self.bodies is not None
        self.bindings = _bindings()
        self.held: set[str] = set()
        self.show_help = True
        self.show_grid = config.SHOW_GRID
        self.running = True
        self.camera = None
        self._drag_button: int | None = None
        self._press_pos: tuple[int, int] | None = None
        self._dragged = False
        self._cursor: int | None = None
        self.fade = 0.0                      # 0 — нет затемнения, 1 — полностью чёрный экран
        self._transition_to: str | None = None
        self.ui = UI()
        self.ui.on_rename = self._rename
        self.ui.on_build = self._start_placement
        self.ui.on_cancel_place = self._cancel_placement
        self.ui.on_scan = self._start_scan
        self.ui.on_upgrade = self._start_upgrade
        self.ui.on_speedup = self._speed_up
        self.ui.on_move = self._start_move
        self.ui.on_leave = self._leave_white
        self.ui.on_home = lambda: self.go_to("home")
        self.ui.on_white = lambda: self.go_to("white")
        self.ui.on_ship_move = self._start_ship_move
        self.ui.on_ship_move_cancel = self._cancel_ship_move
        self.ui.on_relic = self._load_relic
        self.ui.on_ship_jump = self._jump_selected
        self.ui.on_ship_load = self._open_load
        self.ui.on_research_open = self._open_research_relic
        self.ui.on_research_add_slot = self._add_research_slot
        self.ui.on_sector_pick = self._start_sector_pick
        self.ui.on_shipyard_upgrade = self._upgrade_shipyard
        self.ui.on_sector_speedup = self._speed_up_sector
        self.ui.on_speedup_key = self.speed_up
        self.ui.on_produce_ship = self._produce_ship
        self.ship_view = ShipView(self.ui.font)
        self.ui.ship_view = self.ship_view      # спрайты кораблей — для окна верфи
        self.combat_view = CombatView()
        self.abaddon = Abaddon(sizes=self.ship_view.sizes)   # вражеская фракция
        self.ui.on_modules = None
        self.fleet = Fleet()
        self.whitestar = WhiteStarProgram()
        self.research = ResearchProgram()
        self.scanners = SectorScanners()
        self.shipyard = Shipyard()
        self.picking: str | None = None      # сканер секторов, для которого выбираем сектор на карте
        self.placing: str | None = None      # выбираем место станции: "build" / "move" (сканер БЗ), "research",
                                             # "sr_scanner", "lr_scanner", "shipyard"
        self.ship_moving: int | None = None  # Move в панели корабля: ждём ЛКМ по точке назначения
        self.relic_ship: int | None = None   # окно планеты открыто кнопкой Load этого корабля
        self._nova: float | None = None      # секунд с момента сверхновой (пока смотрим на неё)
        self._nova_fx = None                 # шейдер сверхновой (создаётся при первой нужде)

        # --- сохранение: игрок, мир, настройки ---
        self.save_path = save_path or config.SAVE_PATH
        data = savegame.load(self.save_path) if load_save else None
        self.player = Player.from_dict(data["player"]) if data and "player" in data else Player()
        world = (data or {}).get("world", {})
        settings = (data or {}).get("settings", {})
        if "show_grid" in settings:
            self.show_grid = bool(settings["show_grid"])
        keys = [sk.key for sk in self.skins.skins]
        if settings.get("skin") in keys:
            self.skins.index = keys.index(settings["skin"])
        saved_seed = world.get("seed")
        self.new_system(seed if seed is not None else saved_seed, save=False)
        if saved_seed is not None and self.systems["home"].seed == saved_seed:
            # сохранения старого формата (v1) — без кораблей и со старой картой открытых секторов
            if int(data.get("version", 1)) >= 2:
                savegame.apply_explored(self.systems, world.get("explored"))
                self.whitestar = WhiteStarProgram.from_dict(self._white_save(world))
                self.whitestar.attach(self.systems["home"], self.now())
                self.research = ResearchProgram.from_dict(world.get("research"))
                self.research.attach(self.systems["home"], self.now())
                self.scanners = SectorScanners.from_dict(world.get("scanners"))
                self.scanners.attach(self.systems["home"], self.now())
                self.shipyard = Shipyard.from_dict(world.get("shipyard"))
                self.shipyard.attach(self.systems["home"], self.now())
                if self.whitestar.star_alive:
                    self.spawn_white_star(self.whitestar.star_seed, self.whitestar.star_level,
                                          enemies="abaddon" not in world)
                    if "abaddon" in world:              # стражи — с их прочностью
                        self.abaddon = Abaddon.from_dict(world["abaddon"])
                        self.abaddon.sizes = self.ship_view.sizes
                        self.abaddon.place(self.systems, self.fleet, 0.0)
                if world.get("fleet"):
                    fleet = Fleet.from_dict(world["fleet"])
                    for ship in fleet.ships:            # сохранения с КЗ: корабли у сканера КЗ
                        if ship.at == "station:red":
                            ship.at = "station:white"
                    self._set_fleet(fleet)
            # пока игра была выключена, сканер мог достроиться, улучшиться, БЗ — найтись или взорваться
            self.update_world(0.0)
            self._rescue_orphans()
            if world.get("current") in self.systems:
                self._activate(world["current"])
        self._autosave_left = config.AUTOSAVE_SECONDS
        self.save_game()

    def _set_display_mode(self) -> pygame.Surface:
        """Создаёт окно. Возвращает поверхность, на которой рисует pygame."""
        if self.gpu is not None:
            size = self.gpu.open(self.window_size, self.fullscreen)
            self.skins.init_gl(self.gpu)
            self.bodies = self._make_bodies()
            return self._make_overlays(size)
        if self.fullscreen:
            # (0, 0) — родное разрешение рабочего стола.
            return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        return pygame.display.set_mode(self.window_size, pygame.RESIZABLE)

    def _make_bodies(self):
        """Планеты и астероиды на видеокарте (шейдер). Если не собрался — простые кружки."""
        from . import planets_gl
        try:
            bodies = planets_gl.Bodies(self.gpu)
        except Exception as exc:                      # noqa: BLE001 — старый драйвер и т.п.
            print(f"[planets] шейдер планет недоступен ({exc}), рисую кружками")
            bodies = None
        if hasattr(self, "renderer"):
            self.renderer.gl_bodies = bodies is not None
        from . import ships_gl
        try:
            self.ship_gl = ships_gl.ShipRenderer(
                self.gpu.ctx, SHIP_DIR,
                {k: os.path.basename(sprite_path(v["sprite"])) for k, v in config.SHIP_TYPES.items()},
                keep=self.gpu._keep, palette=config.SHIP_PALETTE)
            self.ship_gl.relief = config.SHIP_RELIEF
            sprites = {}
            for k, v in config.ENEMY_TYPES.items():
                rgba = ships_gl.load_sprite(sprite_path(v["sprite"]))
                from .combat_view import _load_meta
                eng = [tuple(e) for e in _load_meta(v["sprite"]).get("engines", [])]
                sprites[k] = (rgba, eng or [(0.5, 0.97, 0.05)])
            self.enemy_gl = ships_gl.ShipRenderer(self.gpu.ctx, SHIP_DIR, sprites, keep=self.gpu._keep,
                                                  palette="abyss")
            self.enemy_gl.relief = config.SHIP_RELIEF
        except Exception as exc:                      # noqa: BLE001
            print(f"[ships] шейдер кораблей недоступен ({exc}), рисую спрайтами")
            self.ship_gl = None
            self.enemy_gl = None
        return bodies

    def _draw_ships_gl(self, system, cam) -> None:
        """Корабли текущей системы — видеокартой (2.5D, свет от звезды, факел в полёте)."""
        if self.ship_gl is None:
            return
        w, h = self.gpu.size
        star = cam.world_to_screen(system.star.x, system.star.y)
        groups: dict = {}
        for s in self.fleet.in_system(system.kind):
            sx, sy = cam.world_to_screen(s.x, s.y)
            length = self.ship_view.length_px(s.type, cam.zoom)
            if not (-length < sx < w + length and -length < sy < h + length):
                continue
            ang = math.radians(s.angle)
            light = math.atan2(star[1] - sy, star[0] - sx)
            thrust = 1.0 if s.state == FLYING else 0.0
            groups.setdefault(s.type, []).append((sx, sy, length, ang, light, thrust, 0.0, (s.id * 0.37) % 1.0))
        for kind, items in groups.items():
            if kind in self.ship_gl.types:
                self.ship_gl.draw(kind, items, (w, h), self.time_s)
        if self.enemy_gl is not None:                   # корабли Abaddon — своей палитрой
            eg: dict = {}
            for e in self.abaddon.in_system(system.kind):
                sx, sy = cam.world_to_screen(e.x, e.y)
                length = self.ship_view.length_px(e.type, cam.zoom)
                if not (-length < sx < w + length and -length < sy < h + length):
                    continue
                light = math.atan2(star[1] - sy, star[0] - sx)
                eg.setdefault(e.type, []).append((sx, sy, length, math.radians(e.angle), light,
                                                  1.0 if e.dest else 0.35, 0.0,
                                                  (e.id * 0.53) % 1.0))
            for kind, items in eg.items():
                if kind in self.enemy_gl.types:
                    self.enemy_gl.draw(kind, items, (w, h), self.time_s)

    def _make_overlays(self, size) -> pygame.Surface:
        """Режим OpenGL: интерфейсный слой рисуется дважды — на чёрном и на белом фоне
        (см. game/gpu.py). Возвращает «чёрную» поверхность."""
        self._overlay_white = pygame.Surface(size, pygame.SRCALPHA)
        return pygame.Surface(size, pygame.SRCALPHA)

    def _on_window_resized(self) -> None:
        if self.gpu is not None:
            size = pygame.display.get_window_size()
            if tuple(size) != tuple(self.gpu.size):
                self.gpu.resize(size)
                self.screen = self._make_overlays(size)
        else:
            self.screen = pygame.display.get_surface()
        self.camera.resize(self.screen.get_size())
        if not self.fullscreen:
            self.window_size = self.screen.get_size()   # запомнить размер окна

    def toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen
        self.screen = self._set_display_mode()
        self.camera.resize(self.screen.get_size())
        self.held.clear()

    # --- сохранение -------------------------------------------------------------------
    def save_game(self) -> None:
        try:
            savegame.save({
                "player": self.player.to_dict(),
                "world": {"seed": self.systems["home"].seed, "current": self.current,
                          "explored": self._explored_for_save(),
                          "fleet": self.fleet.to_dict(),
                          "whitestar": self.whitestar.to_dict(), "research": self.research.to_dict(),
                          "abaddon": self.abaddon.to_dict(),
                          "scanners": self.scanners.to_dict(), "shipyard": self.shipyard.to_dict()},
                "settings": {"skin": self.skins.current.key, "show_grid": self.show_grid},
            }, self.save_path)
        except OSError as e:
            print(f"[save] Не удалось сохранить игру: {e}")

    # --- режим разработчика ----------------------------------------------------------
    def toggle_dev_reveal(self) -> None:
        """] — открыть все сектора во всех системах / вернуть как было.
        В сохранение открытые этим режимом сектора не попадают."""
        self.dev_reveal = not self.dev_reveal
        if self.dev_reveal:
            for name in self.systems:
                self._dev_reveal_system(name)
        else:
            for name, cells in self._dev_opened.items():
                system = self.systems.get(name)
                if system is None:
                    continue
                for h in cells:
                    if h in system.sectors:
                        system.sectors[h].explored = False
            self._dev_opened.clear()
        text = "DEV: все сектора открыты" if self.dev_reveal else "DEV: сектора как были"
        print(f"[dev] {text}")
        cam = self.camera
        self.ship_view.toast(text, cam.center_x, cam.center_y, color=config.ACCENT, seconds=2.5)

    def announce(self, text: str, color, seconds: float = 4.0, size: int = 24) -> None:
        """Крупная надпись в верхней части экрана (поднимается и тает)."""
        w, h = self.screen.get_size()
        x, y = self.camera.screen_to_world(w / 2, h * 0.3)
        self.ship_view.toast(text, x, y, color=color, seconds=seconds, size=size)

    def _dev_reveal_system(self, name: str) -> None:
        system = self.systems[name]
        opened = self._dev_opened.setdefault(name, set())
        for h, sector in system.sectors.items():
            if not sector.explored:
                sector.explored = True
                opened.add(h)

    def _explored_for_save(self) -> dict:
        data = savegame.explored_to_dict(self.systems)
        for name, cells in self._dev_opened.items():
            if name in data:
                skip = {(h.q, h.r) for h in cells}
                data[name] = [c for c in data[name] if tuple(c) not in skip]
        return data

    def _rename(self, name: str) -> None:
        if self.player.rename(name):
            self.save_game()

    # --- системы -------------------------------------------------------------------
    def new_system(self, seed: int | None = None, save: bool = True) -> None:
        """Новая домашняя система и связанные с ней системы звёзд всех типов."""
        home = generate_system(seed)
        rng = random.Random(home.seed)
        self._dev_opened = {}                # старые системы заменяются — их пометки не нужны
        self.systems = {"home": home}
        for kind in config.STAR_TYPES:
            if kind != "white":            # БЗ появляется, только когда её найдёт сканер
                self.systems[kind] = generate_star_system(kind, rng.randrange(1, 1_000_000))
        size = self.screen.get_size()
        # У каждой системы своя камера — при возвращении вид остаётся прежним.
        self.cameras = {name: Camera(size, s.radius) for name, s in self.systems.items()}
        self._set_fleet(Fleet.starting(home))
        self.whitestar = WhiteStarProgram()
        self.research = ResearchProgram()
        self.scanners = SectorScanners()
        self.shipyard = Shipyard()
        self.abaddon = Abaddon(sizes=self.ship_view.sizes)
        self.combat_view.clear()
        self.picking = None
        self.placing = None
        self.ship_moving = None
        self._nova = None
        self._transition_to = None
        self.fade = 0.0
        self._activate("home")
        if save:
            self.save_game()

    def _set_fleet(self, fleet: Fleet) -> None:
        fleet.sizes = self.ship_view.sizes          # размеры кораблей — по их спрайтам
        self.fleet = fleet

    def _activate(self, name: str) -> None:
        if self._drag_button is not None and self.camera is not None:
            self.camera.end_drag()
        self._drag_button = None
        self._press_pos = None
        self.current = name
        self.system = self.systems[name]
        if self.dev_reveal:
            self._dev_reveal_system(name)            # система могла появиться уже в режиме ]
        self.camera = self.cameras[name]
        self.camera.resize(self.screen.get_size())   # окно могло поменять размер
        pygame.display.set_caption(f"{config.WINDOW_TITLE} — {self.system.name}")

    @staticmethod
    def now() -> float:
        """Реальное время (таймеры сканера и БЗ идут и при выключенной игре)."""
        return time.time()

    # --- белая звезда ------------------------------------------------------------------
    @staticmethod
    def _white_save(world: dict) -> dict | None:
        """Сканер БЗ из сохранения. В старых сохранениях был сканер КЗ — он становится
        сканером БЗ 1 уровня на том же месте (КЗ из игры удалена)."""
        if world.get("whitestar"):
            return world["whitestar"]
        old = world.get("redstar") or {}
        if old.get("scanner_pos"):
            return {"scanner_pos": old["scanner_pos"], "scanner_ready_at": old.get("scanner_ready_at", 0.0)}
        return None

    def spawn_white_star(self, seed: int, level: int = 1, enemies: bool = True) -> None:
        """Создать систему найденной БЗ (из seed; размер — по уровню сканера). enemies — поставить
        стражей Abaddon у планет (по уровню)."""
        white = generate_white_system(seed, level)
        self.whitestar.apply_relics(white)            # увезённых реликвий на планетах уже нет
        white.set_time(self.now())
        self.systems["white"] = white
        self.cameras["white"] = Camera(self.screen.get_size(), white.radius)
        if enemies:
            self.abaddon.clear("white")
            self.abaddon.spawn_white(white, level)

    def _remove_white(self) -> None:
        self.abaddon.clear("white")
        self.combat_view.clear()
        self.systems.pop("white", None)
        self.cameras.pop("white", None)
        if self._transition_to == "white":
            self._transition_to = None
        if self.current == "white":
            self._activate("home")

    def _home_anchor(self):
        """Куда возвращаются корабли из БЗ: к сканеру БЗ (или к первой видимой планете)."""
        home = self.systems["home"]
        return home.get_object("station:white") or (home.visible_planets or home.planets)[0]

    def _rescue_orphans(self) -> None:
        """Корабли в системах, которых больше нет: со врат — домой, остальные потеряны."""
        for kind in {s.system for s in self.fleet.ships} - set(self.systems):
            self.fleet.resolve_supernova(kind, "station:home", self.systems["home"], self._home_anchor())

    def _supernova(self) -> None:
        """БЗ стала сверхновой: корабли на вратах — домой, остальные уничтожены."""
        saved, lost = self.fleet.resolve_supernova("white", "station:home", self.systems["home"],
                                                   self._home_anchor())
        if lost:
            print(f"[supernova] уничтожено кораблей: {len(lost)}")
        if self.current == "white" and "white" in self.systems:
            self._nova = 0.0                      # смотрим на вспышку, потом — домой
        else:
            self._remove_white()
        self.save_game()

    def _leave_white(self) -> None:
        """Leave White Star: досрочный выход. Все корабли из БЗ возвращаются домой к сканеру
        (никто не гибнет), система исчезает; можно искать новую звезду."""
        if "white" not in self.systems or self._nova is not None or not self.whitestar.leave():
            return
        home, anchor = self.systems["home"], self._home_anchor()
        back = [s for s in self.fleet.ships if s.system == "white"]
        for ship in back:
            self.fleet.teleport(ship, home, anchor)
        self._remove_white()
        self.announce("You have left the White Star", config.WHITE_FOUND_COLOR, seconds=3.0, size=22)
        self.save_game()

    def rotate_systems(self) -> None:
        """Повернуть пояса секторов всех систем к текущему моменту (config.SECTOR_ROTATION)."""
        now = self.now()
        for system in self.systems.values():
            system.set_time(now)

    def update_world(self, dt: float) -> None:
        """Вращение поясов, таймеры сканера и БЗ, сверхновая."""
        self.rotate_systems()
        for event in self.whitestar.update(self.systems["home"], self.now()):
            if event == "found":
                self.spawn_white_star(self.whitestar.star_seed, self.whitestar.star_level)
                self.announce("A new White Star has been discovered", config.WHITE_FOUND_COLOR)
                self.save_game()
            elif event == "supernova":
                self._supernova()
            elif event in ("built", "upgraded"):
                self.save_game()
        for event in self.research.update(self.systems["home"], self.now()):
            if event == "researched":
                self.announce("Relic research complete — open it in the Research Station",
                              config.RELIC_COLOR, seconds=3.5, size=22)
            self.save_game()
        home = self.systems["home"]
        for event in self.scanners.update(home, self.now()):
            if event[0] == "explored":
                self.announce(f"Sector {home.sectors[event[2]].label} explored", config.UI_ACCENT,
                              seconds=3.0, size=22)
            self.save_game()
        if self.picking is not None and (self.current != "home" or not self.scanners.candidates(
                self.picking, home, self.now())):
            self.picking = None                         # выбирать больше нечего
        for event in self.shipyard.update(home, self.now()):
            if event == "upgraded":
                self.announce(f"Shipyard upgraded to level {self.shipyard.level}", config.UI_ACCENT,
                              seconds=3.0, size=22)
            elif event.startswith("produced:"):
                kind = event.split(":", 1)[1]
                yard = home.get_object("station:shipyard")
                if kind in config.SHIP_TYPES and yard is not None:
                    ship = self.fleet.add(kind, home, yard)
                    self.ship_view.toast(f"{kind.upper()} READY", ship.x, ship.y - 8, color=config.UI_ACCENT,
                                         seconds=2.5)
                    self.announce(f"New {kind} at the Shipyard", config.UI_ACCENT, seconds=3.0, size=22)
            self.save_game()
        self._update_relics()
        self._repair(self.now())
        if self._nova is not None:
            self._nova += dt
            if self.current != "white":
                self._nova = None
                self._remove_white()
            elif self._nova > config.WHITE_SUPERNOVA_STAY and self._transition_to is None:
                self.go_to("home")

    def _start_placement(self, what: str) -> None:
        """Постройка из окна SPACE STATIONS: what — "white_scanner", "research_station",
        "sr_scanner", "lr_scanner" или "shipyard"."""
        credits = self.player.currencies.get("credits", 0)
        ok = {"research_station": lambda: self.research.can_build(credits),
              "sr_scanner": lambda: self.scanners.can_build(SHORT, credits),
              "lr_scanner": lambda: self.scanners.can_build(LONG, credits),
              "shipyard": lambda: self.shipyard.can_build(credits)}.get(
            what, lambda: self.whitestar.can_build(credits))()
        if ok:
            self.ui.close_windows()
            self.go_to("home")
            self.ship_moving = None
            self.picking = None
            self.placing = {"research_station": "research", "white_scanner": "build"}.get(what, what)

    def _start_move(self) -> None:
        """Move в панели сканера: выбрать новое место для сканера."""
        if self.whitestar.can_move(self.player.currencies.get("credits", 0), self.now()):
            self.ui.close_windows()
            self.go_to("home")
            self.placing = "move"

    def _cancel_placement(self) -> None:
        self.placing = None
        self.picking = None

    def _placing_ignore(self):
        """Станция, которую переносят (её место не мешает новому)."""
        return self.systems["home"].get_object("station:white") if self.placing == "move" else None

    def _place_at(self, pos) -> bool:
        wx, wy = self.camera.screen_to_world(*pos)
        home, now = self.systems["home"], self.now()
        if self.placing == "move":
            ok = self.whitestar.move_scanner(home, wx, wy, self.player, now)
        elif self.placing == "research":
            ok = self.research.place(home, wx, wy, self.player, now)
        elif self.placing in ("sr_scanner", "lr_scanner"):
            ok = self.scanners.place(SHORT if self.placing == "sr_scanner" else LONG,
                                     home, wx, wy, self.player, now) is not None
        elif self.placing == "shipyard":
            ok = self.shipyard.place(home, wx, wy, self.player, now)
        else:
            ok = self.whitestar.place_scanner(home, wx, wy, self.player, now)
        if ok:
            self.placing = None
            self.save_game()
        return ok

    # --- реликвии и исследование ----------------------------------------------------------
    def _relic_transport(self, planet):
        """Свободный транспорт на орбите планеты: тот, чьей кнопкой Load открыто окно; иначе —
        выделенный; иначе — первый свободный."""
        white = self.systems.get("white")
        if white is None or planet not in white.planets:
            return None
        oid = white.object_id(planet)
        cands = [s for s in self.fleet.at_object("white", oid)
                 if s.state == ORBIT and s.relic_capacity > s.relics and self.whitestar.ship_job(s.id) is None]
        if self.relic_ship is not None:
            mine = self.fleet.get(self.relic_ship)
            return mine if mine in cands else None
        sel = self.fleet.selected_ship
        if sel in cands:
            return sel
        return cands[0] if cands else None

    def _relic_planet(self):
        white = self.systems.get("white")
        if white is None or self.current != "white" or self.ui.relics_open is None:
            return None
        return next((p for p in white.planets if p.name == self.ui.relics_open), None)

    def _load_relic(self, index: int) -> None:
        """Клик по реликвии в окне планеты: погрузить её на транспорт на орбите (RELIC_LOAD_TIME)."""
        planet = self._relic_planet()
        if planet is None or index >= len(planet.relics) or self.whitestar.job(planet.name, index):
            return
        ship = self._relic_transport(planet)
        if ship is None:
            self.ship_view.toast("No free transport in orbit", planet.x, planet.y - planet.radius,
                                 color=config.SHIP_NO_FUEL_COLOR, seconds=2.0)
            return
        oid = self.systems["white"].object_id(planet)
        if self.whitestar.start_loading(ship.id, oid, planet.name, index, self.now()):
            self.save_game()

    def _update_relics(self) -> None:
        """Погрузки реликвий (отмена, если транспорт улетел) и выгрузка на исследовательскую станцию."""
        now = self.now()
        white = self.systems.get("white")
        for j in list(self.whitestar.loading):
            ship = self.fleet.get(j["ship"])
            if ship is None or white is None or ship.system != "white" or ship.at != j["oid"] or ship.state == "flying":
                self.whitestar.loading.remove(j)             # транспорт улетел — погрузка отменена
                continue
            if now >= j["done_at"]:
                self.whitestar.finish_loading(j, white)
                ship.relics += 1
                self.ship_view.toast("Relic loaded", ship.x, ship.y, color=config.RELIC_COLOR, seconds=2.0)
                self.save_game()
        # реликвия вывезена: транспорт с ней вернулся домой — очки БЗ
        for ship in self.fleet.ships:
            if ship.system == "home" and ship.relics > ship.relics_scored:
                gain = (ship.relics - ship.relics_scored) * config.WS_PER_RELIC
                self.player.scores["WS"] = self.player.scores.get("WS", 0) + gain
                ship.relics_scored = ship.relics
                self.ship_view.toast(f"+{gain} WS", ship.x, ship.y - 8, color=config.RELIC_COLOR, seconds=2.5)
                self.save_game()
        # транспорт с реликвией на орбите исследовательской станции — выгрузить в очередь
        for ship in self.fleet.at_object("home", "station:research"):
            while ship.relics > 0 and ship.state == ORBIT and self.research.add_relic(now):
                ship.relics -= 1
                ship.relics_scored = min(ship.relics_scored, ship.relics)
                self.ship_view.toast("Relic delivered", ship.x, ship.y, color=config.RELIC_COLOR, seconds=2.0)
                self.save_game()

    def _jump_selected(self) -> None:
        """Кнопка Jump (после подтверждения): телепорт выделенного корабля с врат / сканера."""
        ship = self.fleet.selected_ship
        where = self._can_jump(ship) if ship is not None else None
        if where:
            self._jump(ship, where)

    def _open_load(self) -> None:
        """Кнопка Load у транспорта на планете БЗ: окно планеты, реликвии грузятся на этот корабль."""
        ship = self.fleet.selected_ship
        planet = self._ship_relic_planet(ship)
        if planet is not None:
            self.relic_ship = ship.id
            self.ui.open_relics(planet.name)

    def _ship_relic_planet(self, ship):
        """Планета БЗ (с реликвиями), на орбите которой стоит транспорт, или None."""
        if ship is None or ship.system != "white" or ship.relic_capacity <= 0 or not ship.at \
                or not ship.at.startswith("planet:") or self.current != "white":
            return None
        obj = self.systems["white"].get_object(ship.at)
        return obj if obj in self.systems["white"].planets else None

    def _open_research_relic(self, index: int) -> None:
        reward = self.research.open(index, self.player, self.now())
        if reward:
            text = "   ".join(f"+{v:,}".replace(",", " ") + f" {k}" for k, v in reward.items())
            self.announce(text, config.RELIC_COLOR, seconds=3.0, size=24)
            self.save_game()

    # --- сканеры секторов и верфь ----------------------------------------------------------
    def _start_sector_pick(self, sid: str) -> None:
        """Кнопка Scan в окне сканера секторов: выбрать сектор на карте."""
        if self.scanners.candidates(sid, self.systems["home"], self.now()):
            self.ui.close_windows()
            self.go_to("home")
            self.ship_moving = None
            self.placing = None
            self.picking = sid

    def _pick_sector_at(self, pos) -> bool:
        wx, wy = self.camera.screen_to_world(*pos)
        home = self.systems["home"]
        sector = home.sector_at(wx, wy)
        if sector is None or not self.scanners.start_scan(self.picking, sector, home, self.now()):
            return False
        self.picking = None
        self.save_game()
        return True

    def _speed_up_sector(self, sid: str) -> None:
        self.speed_up(f"sscan:{sid}")

    def _produce_ship(self, ship_type: str) -> None:
        if self.shipyard.produce(ship_type, self.player, len(self.fleet.ships), self.now()):
            self.save_game()

    def _upgrade_shipyard(self) -> None:
        if self.shipyard.start_upgrade(self.player, self.now()):
            self.save_game()

    def _scanner_info(self, sid: str | None):
        """Окно сканера секторов (открытого кликом по станции)."""
        it = self.scanners.get(sid) if sid else None
        if it is None:
            return None
        now, home = self.now(), self.systems["home"]
        state = self.scanners.state(it, now)
        target = home.sectors.get(Hex(*it["scan"])) if it.get("scan") else None
        return dict(id=sid, kind=it["kind"], number=self.scanners.number(sid), state=state,
                    build_time=self.scanners.build_time(it["kind"]),
                    build_left=max(0.0, it["ready_at"] - now),
                    scan_left=self.scanners.scan_left(it, now), scan_time=config.SECTOR_SCAN_TIME,
                    target=target.label if target else "",
                    can_scan=bool(self.scanners.candidates(sid, home, now)),
                    speedup_cost=self.scanners.speedup_cost(it, now),
                    can_speedup=state == "scanning" and
                    self.player.currencies.get("crystals", 0) >= self.scanners.speedup_cost(it, now))

    def _shipyard_info(self):
        y = self.shipyard
        if y.pos is None:
            return None
        now = self.now()
        nxt = y.next_cost()
        return dict(state=y.state(now), level=y.level, max_level=config.SHIPYARD_MAX_LEVEL,
                    build_left=max(0.0, y.ready_at - now), ships=len(self.fleet.ships),
                    capacity=y.capacity(now), next_capacity=(y.level + 1 + config.SHIPYARD_BASE_SHIPS - 1)
                    if nxt else None, next_cost=nxt, upgrade_time=config.SHIPYARD_UPGRADE_TIME,
                    upgrade_left=y.upgrade_left(now),
                    can_upgrade=y.can_upgrade(self.player.currencies.get("credits", 0), now),
                    production=dict(type=y.production["type"], left=y.production_left(now),
                                    total=config.SHIP_BUILD[y.production["type"]]["time"])
                    if y.production else None,
                    builds=[dict(type=t, credits=spec["credits"], time=spec["time"],
                                 can=y.can_produce(t, self.player.currencies.get("credits", 0),
                                                   len(self.fleet.ships), now))
                            for t, spec in config.SHIP_BUILD.items() if t in config.SHIP_TYPES],
                    full=len(self.fleet.ships) >= y.capacity(now))

    def _draw_sector_marks(self, surf, cam, system) -> None:
        """Поверх тумана: сектора, которые сейчас открываются (контур и таймер), и — при выборе
        сектора для сканера — доступные сектора (подсвечены), под курсором — ярче."""
        if system is not self.systems["home"]:
            return
        now = self.now()
        t = pygame.time.get_ticks() / 1000.0
        scanning = {Hex(*it["scan"]): it for it in self.scanners.items if it.get("scan")}
        cands = set()
        hovered = None
        if self.picking is not None:
            cands = {s.hex for s in self.scanners.candidates(self.picking, system, now)}
            mp = pygame.mouse.get_pos() if pygame.mouse.get_focused() else None
            if mp is not None and not self.ui.blocks_mouse(mp):
                hs = system.sector_at(*cam.screen_to_world(*mp))
                hovered = hs.hex if hs is not None and hs.hex in cands else None
            st = system.get_object(f"station:{self.picking}")
            if st is not None:                          # сканер, для которого выбираем
                sx, sy = cam.world_to_screen(st.x, st.y)
                pygame.draw.circle(surf, config.UI_ACCENT, (round(sx), round(sy)),
                                   max(4, round(st.radius * cam.zoom * (1.5 + 0.1 * math.sin(t * 4)))), 1)
                if self.scanners.get(self.picking)["kind"] == SHORT:   # круг досягаемости
                    ccx, ccy, rad = scan_circle(system, system.sectors[st.sector])
                    c = cam.world_to_screen(ccx, ccy)
                    n = 96
                    rr = rad * cam.zoom
                    for i in range(0, n, 2):                # пунктир
                        a0, a1 = math.tau * i / n + t * 0.2, math.tau * (i + 1) / n + t * 0.2
                        pygame.draw.aaline(surf, config.UI_ACCENT, (c[0] + rr * math.cos(a0), c[1] + rr * math.sin(a0)),
                                           (c[0] + rr * math.cos(a1), c[1] + rr * math.sin(a1)))
        for h in cands | set(scanning):
            sector = system.sectors[h]
            pts = [cam.world_to_screen(x, y) for x, y in system.sector_corners(sector)]
            cx, cy = cam.world_to_screen(*system.sector_center(sector))
            pts = [(cx + (x - cx) * 0.94, cy + (y - cy) * 0.94) for x, y in pts]
            if h in scanning:
                it = scanning[h]
                frac = 1.0 - self.scanners.scan_left(it, now) / max(1.0, config.SECTOR_SCAN_TIME)
                col = tuple(int(c * (0.6 + 0.4 * (0.5 + 0.5 * math.sin(t * 2.5)))) for c in config.UI_ACCENT)
                pygame.draw.aalines(surf, col, True, pts)
                r_px = system.layout.size * cam.zoom
                if r_px > 40:
                    fs = max(12, min(22, round(r_px * 0.16)))
                    img = self.ui.font(fs).render(fmt_time(self.scanners.scan_left(it, now)), True, config.UI_ACCENT)
                    surf.blit(img, img.get_rect(center=(round(cx), round(cy))))
                    bar = pygame.Rect(0, 0, round(r_px * 0.8), max(2, round(r_px * 0.035)))
                    bar.midtop = (round(cx), round(cy + fs * 0.8))
                    pygame.draw.rect(surf, (40, 52, 60), bar)
                    fill = bar.copy()
                    fill.width = max(0, round(bar.width * frac))
                    pygame.draw.rect(surf, config.UI_ACCENT, fill)
            else:
                veil = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
                pygame.draw.polygon(veil, (*config.UI_ACCENT, 70 if h == hovered else 26), pts)
                surf.blit(veil, (0, 0))
                pygame.draw.aalines(surf, config.UI_ACCENT if h == hovered else
                                    tuple(int(c * 0.7) for c in config.UI_ACCENT), True, pts)

    def _add_research_slot(self) -> None:
        if self.research.add_slot(self.player):
            self.save_game()

    # --- панель корабля: Move ---------------------------------------------------------
    def _start_ship_move(self) -> None:
        ship = self.fleet.selected_ship
        if ship is not None and ship.system == self.current and self._nova is None:
            self.placing = None
            self.ship_moving = ship.id

    def _cancel_ship_move(self) -> None:
        self.ship_moving = None

    def _start_scan(self) -> None:
        if self.whitestar.start_scan(self.player, self.now()):
            self.save_game()

    def _start_upgrade(self) -> None:
        if self.whitestar.start_upgrade(self.player, self.now()):
            self.save_game()

    def _speed_up(self) -> None:
        """SPEED UP во вкладке Upgrade сканера БЗ (то же, что ускорение "ws_upgrade")."""
        self.speed_up("ws_upgrade")

    # --- ускорение за кристаллы: любой таймер ------------------------------------------------
    def _timers(self, now: float) -> dict:
        """Все идущие таймеры, которые можно ускорить: ключ → (осталось секунд, закончить сейчас)."""
        out = {}
        ws = self.whitestar

        def put(key, left, finish):
            if left > 0:
                out[key] = (left, finish)

        state = ws.state(now)
        put("ws_build", ws.build_left(now) if state == "building" else 0,
            lambda: setattr(ws, "scanner_ready_at", now))
        put("ws_upgrade", ws.upgrade_left(now) if ws.upgrading(now) else 0,
            lambda: setattr(ws, "upgrade_done_at", now))
        put("ws_scan", ws.scan_left(now) if state == "scanning" else 0,
            lambda: setattr(ws, "scan_done_at", now))
        for j in ws.loading:
            put(f"load:{j['ship']}", j["done_at"] - now, lambda j=j: j.__setitem__("done_at", now))
        r = self.research
        if r.pos is not None:
            put("rs_build", r.ready_at - now, lambda: setattr(r, "ready_at", now))
            cur = next((e for e in r.queue if e["start"] is not None and not r._done(e, now)), None)
            if cur is not None:
                put("rs_research", cur["start"] + config.RESEARCH_TIME - now,
                    lambda e=cur: e.__setitem__("start", now - config.RESEARCH_TIME))
        for it in self.scanners.items:
            put(f"sbuild:{it['id']}", it["ready_at"] - now, lambda it=it: it.__setitem__("ready_at", now))
            if it.get("scan"):
                put(f"sscan:{it['id']}", it["done_at"] - now, lambda it=it: it.__setitem__("done_at", now))
        for ship in self.fleet.ships:                  # ремонт линкоров — только дома, у планеты или станции
            if self._repairable(ship):
                put(f"repair:{ship.id}", self.repair_left(ship),
                    lambda ship=ship: (setattr(ship, "hp", float(ship.max_hp)), setattr(ship, "repair_t", 0.0)))
        y = self.shipyard
        if y.pos is not None:
            put("sy_build", y.ready_at - now, lambda: setattr(y, "ready_at", now))
            put("sy_upgrade", y.upgrade_left(now), lambda: setattr(y, "upgrade_done_at", now))
            if y.production:
                put("sy_ship", y.production_left(now), lambda: y.production.__setitem__("done_at", now))
        return out

    def speedup_cost(self, key: str) -> int:
        t = self._timers(self.now()).get(key)
        return crystals_for(t[0]) if t else 0

    def speed_up(self, key: str) -> bool:
        """Закончить таймер key сейчас за кристаллы."""
        t = self._timers(self.now()).get(key)
        if t is None:
            return False
        cost = crystals_for(t[0])
        if self.player.currencies.get("crystals", 0) < cost:
            return False
        self.player.currencies["crystals"] -= cost
        t[1]()
        self.update_world(0.0)                          # результат — сразу
        self.save_game()
        return True

    def _speedups(self, now: float) -> dict:
        """Для интерфейса: ключ → (цена в кристаллах, хватает ли)."""
        crystals = self.player.currencies.get("crystals", 0)
        out = {}
        for key, (left, _) in self._timers(now).items():
            cost = crystals_for(left)
            out[key] = (cost, crystals >= cost)
        return out

    def _can_jump(self, ship) -> str | None:
        """Куда корабль может телепортироваться прямо сейчас: "white", "home" или None."""
        if ship.system != self.current or ship.state == FLYING or self._nova is not None:
            return None
        if ship.system == "home" and ship.at == "station:white" and "white" in self.systems:
            st = self.systems["home"].get_object("station:white")
            if st is not None and st.ready and self.whitestar.state(self.now()) == FOUND:
                return "white"
        if ship.system == "white" and ship.at == "station:home":
            return "home"
        return None

    def _jump(self, ship, where: str) -> None:
        """Телепорт: со сканера — на врата БЗ, с врат — к сканеру дома. Вид остаётся на месте
        (перейти следом — значок БЗ слева, клавиша M или кнопка «домой»)."""
        if where == "white":
            white = self.systems["white"]
            self.fleet.teleport(ship, white, white.get_object("station:home"))
        else:
            self.fleet.teleport(ship, self.systems["home"], self._home_anchor())
        self.save_game()

    def _hud_info(self) -> HudInfo:
        now = self.now()
        prog = self.whitestar
        in_white = self.current == "white"
        alive = prog.star_alive and "white" in self.systems
        cur = self.player.currencies
        credits = cur.get("credits", 0)
        stations = [
            dict(key="white_scanner", title="WHITE STAR SCANNER", icon="white", built=prog.built,
                 limit=config.WHITE_SCANNER_LIMIT, cost=config.WHITE_SCANNER_COST,
                 build_time=config.WHITE_SCANNER_BUILD_TIME, affordable=credits >= config.WHITE_SCANNER_COST,
                 text="Can detect nearby White Stars"),
            dict(key="research_station", title="RESEARCH STATION", icon="research", built=self.research.built,
                 limit=config.RESEARCH_LIMIT, cost=config.RESEARCH_COST,
                 build_time=config.RESEARCH_BUILD_TIME, affordable=credits >= config.RESEARCH_COST,
                 text="Researches relics brought by transports"),
            dict(key="sr_scanner", title="SHORT RANGE SCANNER", icon="srscan",
                 built=self.scanners.count(SHORT), limit=self.scanners.limit(SHORT),
                 cost=self.scanners.cost(SHORT) or config.SR_SCANNER_COSTS[-1],
                 build_time=config.SR_SCANNER_BUILD_TIME, affordable=self.scanners.can_build(SHORT, credits),
                 text="Explores the sectors around it"),
            dict(key="lr_scanner", title="LARGE RANGE SCANNER", icon="lrscan",
                 built=self.scanners.count(LONG), limit=self.scanners.limit(LONG), cost=config.LR_SCANNER_COST,
                 build_time=config.LR_SCANNER_BUILD_TIME, affordable=self.scanners.can_build(LONG, credits),
                 text="Explores any sector of the system"),
            dict(key="shipyard", title="SHIPYARD", icon="shipyard", built=self.shipyard.built, limit=1,
                 cost=self.shipyard.cost(), build_time=config.SHIPYARD_BUILD_TIME,
                 affordable=self.shipyard.can_build(credits), text="Holds your fleet: more ships per level"),
        ]
        scanner = None
        if prog.scanner_pos is not None:
            nxt = prog.next_upgrade()
            scanner = dict(state=prog.state(now), build_left=prog.build_left(now), scan_left=prog.scan_left(now),
                           scan_time=config.WHITE_SCAN_TIME, life_left=prog.life_left(now),
                           star_name=self.systems["white"].star.name if alive else "",
                           star_level=prog.star_level,
                           cost=prog.scan_cost(),
                           affordable=cur.get("hydrogen", 0) >= prog.scan_cost(),
                           planets=white_planets(prog.level),
                           next_planets=white_planets(prog.level + 1) if nxt else None,
                           next_scan_cost=scan_cost(prog.level + 1) if nxt else None,
                           level=prog.level, max_level=config.WHITE_MAX_LEVEL,
                           upgrading=prog.upgrading(now), upgrade_left=prog.upgrade_left(now),
                           upgrade_time=(nxt[1] if nxt else 0.0), next_cost=(nxt[0] if nxt else None),
                           can_upgrade=prog.can_upgrade(self.player, now),
                           speedup_cost=prog.speedup_cost(now),
                           can_speedup=prog.upgrading(now) and cur.get("crystals", 0) >= prog.speedup_cost(now),
                           rings=white_rings(prog.level),
                           next_rings=white_rings(prog.level + 1) if nxt else None,
                           can_move=prog.can_move(credits, now))
        return HudInfo(
            star_time=(prog.life_left(now) if alive else 0.0) if in_white else None,
            row="stations" if self.current == "home" else "home",
            white=(self.systems["white"].star.name, prog.life_left(now)) if alive and not in_white else None,
            stations=stations, scanner=scanner, placing=self.placing, relics=self._relics_info(),
            ship=self._ship_info(), research=self._research_info(),
            sector_scanner=self._scanner_info(self.ui.sector_scanner_open), shipyard=self._shipyard_info(),
            fleet=(len(self.fleet.ships), self.shipyard.capacity(now) if self.shipyard.pos else None),
            speedups=self._speedups(now),
            picking=self.picking is not None,
            modules=[dict(key=k, name=m["name"], kind=m["kind"], dps=m.get("dps", 0), range=m.get("range", 0),
                          text=m.get("text", ""),
                          installed=sum(1 for sh in self.fleet.ships if k in sh.modules))
                     for k, m in config.MODULES.items() if m.get("faction") == "player"])

    @staticmethod
    def _modules_info(modules) -> list:
        out = []
        for m in modules:
            spec = config.MODULES.get(m)
            if spec:
                out.append(dict(key=m, name=spec["name"], dps=spec.get("dps", 0), range=spec.get("range", 0),
                                faction=spec.get("faction", "player")))
        return out

    def _enemy_info(self, e):
        """Нижняя панель корабля Abaddon: прочность, оружие, что делает."""
        system = self.systems.get(e.system)
        planet = system.get_object(e.at) if system is not None else None
        tgt = self.fleet.get(e.aim) if e.aim is not None else None
        dest = system.get_object(e.dest) if (system is not None and e.dest) else None
        if tgt:
            status = f"Attacking {tgt.type.upper()}"
        elif dest is not None:
            status = f"Moving to {object_title(dest)}"
        else:
            status = f"Guarding {object_title(planet) if planet is not None else '—'}"
        return dict(enemy=True, id=f"e{e.id}", type=e.type, title=e.spec["title"].upper(), status=status,
                    hp=e.hp, max_hp=e.max_hp, modules=self._modules_info(e.modules), about=e.spec.get("text", ""),
                    dps=combat.dps_of(e.modules), range=combat.range_of(e.modules))

    def _ship_info(self):
        """Нижняя панель выделенного корабля: название, где стоит / куда летит, отсчёт, About."""
        ship = self.fleet.selected_ship
        enemy = self.abaddon.selected_enemy
        if ship is None and enemy is not None and enemy.system == self.current:
            self.ship_moving = None
            return self._enemy_info(enemy)
        if ship is None:
            self.ship_moving = None
            return None
        if self.ship_moving is not None and (self.ship_moving != ship.id or ship.system != self.current):
            self.ship_moving = None
        system = self.systems.get(ship.system)
        def title(oid):
            obj = system.get_object(oid) if (system is not None and oid) else None
            return object_title(obj) if obj is not None else "—"
        info = dict(id=ship.id, type=ship.type, title=ship.type.upper(), state=ship.state,
                    at=title(ship.at) if ship.state != "flying" else None,
                    target=title(ship.target) if ship.target else None,
                    countdown=ship.countdown, launch_total=config.SHIP_LAUNCH_DELAY,
                    flight_left=ship.flight_left(), flight_progress=ship.flight_progress(),
                    stops=len(ship.route), speed=ship.spec["speed"],
                    relics=ship.relics, capacity=ship.relic_capacity,
                    moving=self.ship_moving == ship.id, can_move=ship.system == self.current and self._nova is None,
                    system={"home": "Home System", "white": "White Star", "blue": "Blue Star",
                            "purple": "Quantum Star", "black": "Black Hole"}.get(ship.system, ship.system))
        j = self.whitestar.ship_job(ship.id)
        if j is not None:
            info["loading_left"] = max(0.0, j["done_at"] - self.now())
        info["can_jump"] = bool(self._can_jump(ship))
        info["jump_to"] = {"white": "White Star", "home": "Home System"}.get(self._can_jump(ship) or "", "")
        info["can_load"] = self._ship_relic_planet(ship) is not None
        info["modules"] = self._modules_info(ship.modules)
        if ship.hp is not None:
            info["hp"], info["max_hp"] = ship.hp, ship.max_hp
            if self._repairable(ship):
                info["repair_left"] = self.repair_left(ship)
            info["dps"], info["range"] = combat.dps_of(ship.modules), combat.range_of(ship.modules)
        if ship.aim is not None:
            info["attacking"] = True
        return info

    def _research_info(self):
        r = self.research
        if r.pos is None:
            return None
        now = self.now()
        return dict(state=r.state(now), build_left=r.build_left(now), slots=r.slots(now),
                    researched=r.researched, research_time=config.RESEARCH_TIME,
                    can_add_slot=r.can_add_slot(self.player.currencies.get("crystals", 0)),
                    slot_cost=config.RESEARCH_SLOT_COST, slots_max=config.RESEARCH_SLOTS_MAX,
                    reward=dict(config.RESEARCH_REWARD))

    def _relics_info(self):
        """Окно реликвий: (планета, строки, подсказка) или None (планеты здесь нет).
        Строка: name, loading (идёт погрузка), left, frac."""
        name = self.ui.relics_open
        if name is None:
            return None
        now = self.now()
        if self.relic_ship is not None:                 # корабль кнопки Load улетел — окно общее
            ship = self.fleet.get(self.relic_ship)
            planet = self._ship_relic_planet(ship)
            if planet is None or planet.name != name:
                self.relic_ship = None
        for p in self.system.visible_planets:
            if p.name == name:
                rows = []
                for i, r in enumerate(p.relics):
                    j = self.whitestar.job(p.name, i) if self.current == "white" else None
                    left = max(0.0, j["done_at"] - now) if j else 0.0
                    rows.append(dict(name=r, loading=j is not None, left=left,
                                     frac=1.0 - left / config.RELIC_LOAD_TIME if j else 0.0))
                if self.current != "white":
                    hint = ""
                elif self.relic_ship is not None and self._relic_transport(p) is not None:
                    hint = "Click a relic to load it onto this transport"
                elif self._relic_transport(p) is not None:
                    hint = "Click a relic to load it onto the transport in orbit"
                elif any(s.type in config.RELIC_CARGO for s in self.fleet.at_object("white", self.system.object_id(p))):
                    hint = "The transport in orbit is busy or full"
                else:
                    hint = "Bring a transport into orbit to load a relic"
                return p.name, rows, hint
        return None

    def go_to(self, name: str, instant: bool = False) -> None:
        """Перейти в систему: "home" (жёлтая звезда) или тип звезды из config.STAR_TYPES."""
        if name not in self.systems:
            return
        if name != "home":
            self.placing = None
        if name == self.current and self._transition_to is None:
            return
        if instant or config.FADE_TIME <= 0:
            self._transition_to = None
            self.fade = 0.0
            self._activate(name)
        else:
            self._transition_to = name    # экран затемняется, затем система меняется

    def _update_transition(self, dt: float) -> None:
        speed = dt / (config.FADE_TIME / 2) if config.FADE_TIME > 0 else 1.0
        if self._transition_to is not None:
            self.fade = min(1.0, self.fade + speed)
            if self.fade >= 1.0:
                target, self._transition_to = self._transition_to, None
                if target != self.current:
                    self._activate(target)
        elif self.fade > 0:
            self.fade = max(0.0, self.fade - speed)

    # --- цикл ----------------------------------------------------------------------
    def run(self) -> None:
        while self.running:
            dt = min(self.clock.tick(config.FPS) / 1000.0, 0.1)
            for event in pygame.event.get():
                self.handle_event(event)
            self._pan_with_keys(dt)
            self.camera.update(dt)
            self._update_transition(dt)
            self.update_ships(dt)
            self.update_world(dt)
            self.time_s += dt
            self._autosave_left -= dt
            if self._autosave_left <= 0:
                self._autosave_left = config.AUTOSAVE_SECONDS
                self.save_game()
            self.draw()
            pygame.display.flip()
        self.save_game()
        pygame.quit()

    def update_ships(self, dt: float) -> None:
        self.rotate_systems()
        for ship in self.fleet.update(dt, self.systems, self.player):
            self.ship_view.toast("Недостаточно водорода", ship.x, ship.y)
        self.ship_view.update(dt)
        self.update_combat(dt)

    def update_combat(self, dt: float) -> None:
        """Стражи Abaddon у планет и бой (шагами не длиннее COMBAT_MAX_STEP)."""
        self.abaddon.place(self.systems, self.fleet, dt)
        left = max(0.0, dt)
        while left > 1e-9:
            h = min(left, config.COMBAT_MAX_STEP)
            left -= h
            for ev in combat.step(h, self.fleet, self.abaddon):
                self._combat_event(ev)
        self.combat_view.update(dt)

    def _combat_event(self, ev) -> None:
        kind = ev[0]
        if kind == "shot":
            _, side, shooter, target = ev
            self.combat_view.shot(side, shooter, target)
        elif kind == "killed_ship":
            ship = ev[1]
            self.combat_view.blast(ship.x, ship.y, 12.0, (255, 150, 90), "boom")
            if self.ship_moving == ship.id:
                self.ship_moving = None
            self.announce(f"{ship.type.capitalize()} destroyed by Abaddon", config.UI_DANGER, seconds=3.0, size=22)
            self.save_game()
        elif kind == "killed_enemy":
            e = ev[1]
            self.combat_view.blast(e.x, e.y, 16.0, (255, 120, 70), "boom")
            self.announce(f"{e.spec['title']} destroyed", config.UI_ACCENT, seconds=3.0, size=22)
            self.save_game()

    # --- ремонт линкоров дома ----------------------------------------------------------------
    def _repairable(self, ship) -> bool:
        """Ремонт идёт у планеты или станции родной системы (стоит на орбите), пока HP не полное."""
        return (ship.hp is not None and ship.max_hp and ship.hp < ship.max_hp and ship.system == "home"
                and ship.state != FLYING and bool(ship.at) and ship.at.split(":")[0] in ("planet", "station"))

    def repair_left(self, ship) -> float:
        if not self._repairable(ship):
            return 0.0
        return (ship.max_hp - ship.hp) / ship.max_hp * config.REPAIR_FULL_TIME

    def _repair(self, now: float) -> None:
        """Полное восстановление — REPAIR_FULL_TIME; идёт по реальному времени (и при выключенной игре)."""
        for ship in self.fleet.ships:
            if not self._repairable(ship):
                ship.repair_t = 0.0
                continue
            if ship.repair_t <= 0:
                ship.repair_t = now
                continue
            gain = ship.max_hp * max(0.0, now - ship.repair_t) / config.REPAIR_FULL_TIME
            ship.hp = min(float(ship.max_hp), ship.hp + gain)
            ship.repair_t = now if ship.hp < ship.max_hp else 0.0

    def _enemy_at(self, wx: float, wy: float):
        return self.abaddon.enemy_at(self.current, wx, wy, tolerance=3 / self.camera.zoom)

    def _ship_at(self, wx: float, wy: float):
        return self.fleet.ship_at(self.current, wx, wy, tolerance=3 / self.camera.zoom)

    def _object_at(self, wx: float, wy: float):
        """Объект под курсором, к которому можно отправить корабль (сканер, планета, астероид)."""
        return self.system.object_at(wx, wy, tolerance=6 / self.camera.zoom)

    def _commandable(self):
        """Выделенный корабль, которому сейчас можно отдать приказ (в том числе в полёте —
        тогда ПКМ добавляет следующую точку маршрута)."""
        ship = self.fleet.selected_ship
        if ship is None or ship.system != self.current:
            return None
        return ship

    def _nova_phase(self):
        """Сверхновая в текущей системе: T (секунды относительно взрыва) или None."""
        if self.current != "white":
            return None
        if self._nova is not None:
            return self._nova
        if self.whitestar.star_alive:
            left = self.whitestar.life_left(self.now())
            if left < supernova.pre_time(self.system):
                return -left
        return None

    def draw(self, mouse_pos: tuple[int, int] | None = None) -> None:
        if mouse_pos is None and pygame.mouse.get_focused():
            mouse_pos = pygame.mouse.get_pos()
        cam, system = self.camera, self.system
        nova_t = self._nova_phase()
        world = nova_t is None or nova_t < supernova.gone_at(system)   # после взрыва системы нет
        hovered_sector = hovered_planet = hovered_station = hovered_ship = hovered_enemy = None
        over_ui = self.ui.blocks_mouse(mouse_pos)
        if (mouse_pos is not None and not self._dragged and self._transition_to is None and not over_ui
                and world and not self.placing):
            wx, wy = cam.screen_to_world(*mouse_pos)
            hovered_sector = system.sector_at(wx, wy)
            hovered_ship = self._ship_at(wx, wy)
            if hovered_ship is None:
                hovered_enemy = self._enemy_at(wx, wy)
            if hovered_ship is None and hovered_enemy is None:
                hovered_station = system.station_at(wx, wy, tolerance=4 / cam.zoom)
                if hovered_station is None:
                    hovered_planet = system.planet_at(wx, wy, tolerance=5 / cam.zoom)
                    if hovered_planet is None:
                        hovered_planet = system.asteroid_at(wx, wy, tolerance=6 / cam.zoom)
        skin = self.skins.current
        ui_scale = self.ui.scale(self.screen.get_size())
        ghost = None
        if self.placing and mouse_pos is not None and not over_ui and self.current == "home":
            gx, gy = cam.screen_to_world(*mouse_pos)
            ghost = (gx, gy, valid_station_site(system, gx, gy, ignore=self._placing_ignore()))

        def ships(surf):
            self.ship_view.draw(surf, cam, system, self.fleet, hovered_ship, self.time_s, ui_scale,
                                sprites=self.ship_gl is None)
            self.combat_view.draw(surf, cam, system, self.fleet, self.abaddon, self.ship_view, ui_scale,
                                  sprites=self.enemy_gl is None, hovered_enemy=hovered_enemy)
            if ghost is not None:
                self.renderer.draw_site_ghost(surf, cam, *ghost)
            self._draw_sector_marks(surf, cam, system)

        info = self._hud_info()
        args = (system, cam, hovered_sector, hovered_planet, mouse_pos, self.show_help,
                self.show_grid, hovered_station, self.fade, skin, self.time_s)
        ui_args = (self.player, system, skin, self.renderer, self.time_s, mouse_pos, info)
        if self.gpu is not None:
            g = self.gpu
            g.clear()
            g.draw_starfield(self.renderer.starfield, cam)
            if world:
                skin.draw_gl(g, system, cam, self.time_s)
                if self.bodies is not None:
                    self.bodies.draw(system, cam, self.time_s)
                self._draw_ships_gl(system, cam)
            if nova_t is not None:
                if self._nova_fx is None:
                    self._nova_fx = supernova.Supernova(g)
                self._nova_fx.draw(cam, system, nova_t)
            self.renderer.draw(self.screen, *args, backdrop=(0, 0, 0), after_world=ships, world=world)
            self.ui.draw(self.screen, *ui_args)
            self.renderer.draw(self._overlay_white, *args, backdrop=(255, 255, 255), after_world=ships,
                               world=world)
            self.ui.draw(self._overlay_white, *ui_args)
            g.draw_overlay(self.screen, self._overlay_white)
        if self.gpu is not None:
            g = self.gpu
            if config.SHOW_PLAYER_HUD and skin.draws_hud_star:
                for item in self.ui.gl_items:
                    if not self.ui.gl_visible(item):
                        continue
                    what, kind, x, y, r, _ = item
                    if what == "star":
                        skin.draw_hud_star(g, kind, x, y, r, self.time_s)
                    else:
                        skin.draw_station_icon(g, kind, x, y, r, self.time_s)
        else:
            self.renderer.draw(self.screen, *args, after_world=ships, world=world)
            if nova_t is not None and nova_t >= 0:          # без видеокарты — просто белая вспышка
                k = min(1.0, nova_t / 0.05) * (0.35 * math.exp(-nova_t / 0.35) + 0.65 * math.exp(-nova_t / 2.4))
                veil = pygame.Surface(self.screen.get_size())
                veil.fill((255, 236, 230))
                veil.set_alpha(int(255 * min(1.0, k)))
                self.screen.blit(veil, (0, 0))
            self.ui.draw(self.screen, *ui_args)
        self.ui.end_frame()
        # Курсор: «рука» над тем, на что можно нажать, «крестик» — куда можно отправить корабль.
        clickable_station = (hovered_station is not None and hovered_station.kind in
                                                                   ("scanner", "research", "srscan", "lrscan",
                                                                    "shipyard")) or \
            (bool(getattr(hovered_planet, "relics", None)) and self._commandable() is None)
        if self._dragged:
            self._set_cursor(pygame.SYSTEM_CURSOR_SIZEALL)
        elif ghost is not None:
            self._set_cursor(pygame.SYSTEM_CURSOR_CROSSHAIR)
        elif hovered_ship is not None or hovered_enemy is not None or clickable_station or \
                self.ui.wants_hand(mouse_pos):
            self._set_cursor(pygame.SYSTEM_CURSOR_HAND)
        elif (hovered_planet is not None or hovered_station is not None) and self._commandable() is not None:
            self._set_cursor(pygame.SYSTEM_CURSOR_CROSSHAIR)     # сюда можно отправить корабль
        else:
            self._set_cursor(pygame.SYSTEM_CURSOR_ARROW)

    def _set_cursor(self, cursor: int) -> None:
        if cursor != self._cursor:
            self._cursor = cursor
            _set_cursor(cursor)

    def _click(self, pos: tuple[int, int]) -> None:
        """Одиночный клик ЛКМ (без перетаскивания): выбрать корабль, нажать сканер или снять выбор."""
        if self.placing:
            self._place_at(pos)                         # выбор места для станции
            return
        if self.picking is not None:
            self._pick_sector_at(pos)                   # выбор сектора для сканера секторов
            return
        if self._nova is not None:
            return
        wx, wy = self.camera.screen_to_world(*pos)
        if self.ship_moving is not None:                # Move: ЛКМ по точке — приказ, как ПКМ
            ship = self.fleet.get(self.ship_moving)
            if ship is None or ship.system != self.current:
                self.ship_moving = None
                return
            if self._order_at(ship, wx, wy):
                self.ship_moving = None
            return
        ship = self._ship_at(wx, wy)
        if ship is not None:
            self.abaddon.selected = None
            if self.fleet.selected == ship.id:
                self.fleet.selected = None              # прыжок — кнопкой Jump в панели корабля
            else:
                self.fleet.selected = ship.id
            return
        enemy = self._enemy_at(wx, wy)
        if enemy is not None:                           # корабль Abaddon — его панель
            self.fleet.selected = None
            self.abaddon.selected = None if self.abaddon.selected == enemy.id else enemy.id
            return
        station = self.system.station_at(wx, wy, tolerance=4 / self.camera.zoom)
        if station is not None:
            if station.kind == "scanner" and station.target == "white":
                self.ui.open_scanner()                  # панель сканера БЗ
            elif station.kind == "research":
                self.ui.open_research()                 # окно исследовательской станции
            elif station.kind in ("srscan", "lrscan"):
                self.ui.open_sector_scanner(station.target)
            elif station.kind == "shipyard":
                self.ui.open_shipyard()
            elif station.kind == "scanner":
                self.go_to(station.target)
            return
        planet = self.system.planet_at(wx, wy, tolerance=5 / self.camera.zoom)
        if planet is not None and planet.relics:
            self.relic_ship = None
            self.ui.open_relics(planet.name)            # окно со списком реликвий
            return
        self.fleet.selected = None                      # клик по пустому месту — снять выбор
        self.abaddon.selected = None

    def _right_click(self, pos: tuple[int, int]) -> None:
        """Одиночный ПКМ: приказ выделенному кораблю.

        По объекту — отсчёт до вылета; во время отсчёта или полёта — следующая точка маршрута;
        ещё раз по последней точке во время отсчёта — вылет сразу; по точке маршрута — отмена
        точек после неё; по месту, где корабль стоит (или по самому кораблю/соседу), — отмена."""
        ship = self._commandable()
        if ship is None or self.placing or self._nova is not None:
            return
        wx, wy = self.camera.screen_to_world(*pos)
        if self._order_at(ship, wx, wy):
            self.ship_moving = None

    def _order_at(self, ship, wx: float, wy: float) -> bool:
        """Приказ кораблю лететь к объекту в точке мира. True — приказ принят (или изменён)."""
        target = self._object_at(wx, wy)
        if target is None:
            other = self._ship_at(wx, wy)
            if other is not None and other.at:
                target = self.system.get_object(other.at)
        if target is None:
            return False
        result = self.fleet.order(ship, self.system, target, self.player)
        if result == "no_fuel":
            need = self.fleet.order_cost(self.system, ship, self.system.object_id(target))
            self.ship_view.toast(f"Недостаточно водорода: нужно {need}", ship.x, ship.y)
        elif result == "full":
            self.ship_view.toast(f"Не больше {config.SHIP_MAX_WAYPOINTS} точек маршрута", ship.x, ship.y)
        return result not in ("no_fuel", "full", "invalid")

    # --- ввод ----------------------------------------------------------------------
    def _action(self, event) -> str | None:
        for action, (keys, scancodes) in self.bindings.items():
            if event.key in keys or getattr(event, "scancode", None) in scancodes:
                return action
        return None

    def handle_event(self, event: pygame.event.Event) -> None:
        cam = self.camera
        if event.type == pygame.QUIT:
            self.running = False
            return
        if self.ui.handle_event(event, self.player):     # интерфейс — раньше карты
            if self.ui.rename_open:
                self.held.clear()                         # пока вводится ник — карта не двигается
            return

        elif event.type == pygame.MOUSEWHEEL:
            # precise_y — дробная прокрутка с тачпада (pygame 2.1.3+), иначе целые «щелчки».
            steps = getattr(event, "precise_y", 0.0) or event.y
            cam.zoom_at(pygame.mouse.get_pos(), steps)

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button in DRAG_BUTTONS:
            if self._drag_button is None:
                self._drag_button = event.button
                self._press_pos = event.pos
                self._dragged = False
                cam.begin_drag(event.pos)

        elif event.type == pygame.MOUSEBUTTONUP and event.button == self._drag_button:
            was_click = not self._dragged
            self._drag_button = None
            self._press_pos = None
            self._dragged = False
            cam.end_drag()
            if was_click and self._transition_to is None:
                if event.button == 1:
                    self._click(event.pos)
                elif event.button == 3:
                    self._right_click(event.pos)

        elif event.type == pygame.MOUSEMOTION and cam.dragging:
            if self._press_pos is not None and not self._dragged:
                dx, dy = event.pos[0] - self._press_pos[0], event.pos[1] - self._press_pos[1]
                self._dragged = dx * dx + dy * dy > CLICK_SLOP * CLICK_SLOP
            cam.drag_to(event.pos)

        elif event.type in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED):
            self._on_window_resized()

        elif event.type == pygame.KEYDOWN and (
            event.key == pygame.K_F11 or (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT)
        ):
            self.toggle_fullscreen()

        elif event.type == pygame.WINDOWFOCUSLOST:
            self.held.clear()

        elif event.type == pygame.KEYDOWN:
            action = self._action(event)
            if action in ("left", "right", "up", "down"):
                self.held.add(action)
            elif action == "quit":
                if self.placing:
                    self.placing = None                 # Esc: отмена выбора места
                elif self.picking is not None:
                    self.picking = None                 # Esc: отмена выбора сектора
                elif self.ship_moving is not None:
                    self.ship_moving = None             # Esc: отмена Move
                elif self.fleet.selected is not None or self.abaddon.selected is not None:
                    self.fleet.selected = None          # Esc сначала снимает выбор корабля
                    self.abaddon.selected = None
                else:
                    self.running = False
            elif action and action.startswith("go:"):
                self.go_to(action[3:])
            elif action == "new_system":
                self.new_system()
            elif action == "toggle_help":
                self.show_help = not self.show_help
            elif action == "show_all":
                cam.show_all()
            elif action == "toggle_grid":
                self.show_grid = not self.show_grid
            elif action == "dev_reveal":
                self.toggle_dev_reveal()
            elif action == "next_skin":
                self.skins.next()
            elif action == "zoom_in":
                cam.zoom_at_center(1)
            elif action == "zoom_out":
                cam.zoom_at_center(-1)

        elif event.type == pygame.KEYUP:
            self.held.discard(self._action(event))

    def _pan_with_keys(self, dt: float) -> None:
        dx = ("right" in self.held) - ("left" in self.held)
        dy = ("down" in self.held) - ("up" in self.held)
        if dx or dy:
            step = config.PAN_SPEED * dt
            self.camera.pan_by_pixels(dx * step, dy * step)


def _set_cursor(cursor: int) -> None:
    try:
        pygame.mouse.set_system_cursor(cursor)
    except (pygame.error, AttributeError):
        pass
