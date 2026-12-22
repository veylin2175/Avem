"""БЗ в приложении: окно станций, постройка сканера, панель сканера (About / Scan / Upgrade /
Move), поиск, телепорт, реликвии, сверхновая, сохранение."""
import os
import tempfile
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from game import config  # noqa: E402
from tests.test_whitestar import find_site  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class AppWhiteStarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._gpu = config.USE_GPU
        config.USE_GPU = False

    @classmethod
    def tearDownClass(cls):
        config.USE_GPU = cls._gpu
        pygame.quit()

    def make_app(self, load=False):
        from game.app import App
        App.now = staticmethod(self.clock)            # время игры — под управлением теста
        return App(seed=466564, fullscreen=False, size=(1400, 900), save_path=self.path, load_save=load)

    def tearDown(self):
        from game.app import App
        App.now = self._real_now

    def setUp(self):
        from game.app import App
        self._real_now = App.__dict__["now"]          # сам staticmethod, чтобы вернуть как было
        self.clock = Clock()
        self.path = os.path.join(tempfile.mkdtemp(), "save.json")
        self.app = self.make_app()
        self.app.draw((0, 0))

    def click(self, pos, button=1):
        pos = tuple(int(v) for v in pos)
        self.app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=button, pos=pos))
        self.app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=button, pos=pos))
        self.app.draw((0, 0))

    def click_world(self, x, y, button=1):
        cam = self.app.camera
        cam.center_x, cam.center_y = x, y
        cam.zoom = cam.target_zoom = cam.fit_zoom * 4
        self.click(cam.world_to_screen(x, y), button)

    def settle(self, seconds, dt=1 / 20):
        for _ in range(int(seconds / dt)):
            self.app.update_ships(dt)
            self.app.update_world(dt)
            self.app._update_transition(dt)
        self.app.draw((0, 0))

    def build_and_find(self):
        app, ui = self.app, self.app.ui
        self.click(ui.rects["stations"].center)
        self.assertTrue(ui.stations_open)
        self.click(ui.rects["build_white_scanner"].center)
        self.assertTrue(app.placing)
        self.assertIn("place_cancel", ui.rects)
        x, y = find_site(app.systems["home"])
        self.click_world(x, y)
        self.assertFalse(app.placing)
        self.assertEqual(app.player.currencies["credits"], 1000 - config.WHITE_SCANNER_COST)
        scanner = app.systems["home"].get_object("station:white")
        self.assertFalse(scanner.ready)
        self.clock.t += config.WHITE_SCANNER_BUILD_TIME
        self.settle(0.1)
        self.assertTrue(scanner.ready)
        self.click_world(scanner.x, scanner.y)
        self.assertTrue(ui.scanner_open)
        self.assertEqual(ui.scanner_tab, "scan")
        for tab in ("about", "upgrade", "scan"):                     # вкладки панели
            self.click(ui.rects[f"tab_{tab}"].center)
            self.assertEqual(ui.scanner_tab, tab)
            self.assertTrue(ui.scanner_open)
        self.click(ui.rects["scan_btn"].center)
        self.clock.t += config.WHITE_SCAN_TIME
        self.settle(0.1)
        self.assertIn("white", app.systems)
        self.assertIn("white_row", ui.rects)
        self.assertTrue(ui.scanner_open)
        esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, scancode=41, mod=0, unicode="")
        app.handle_event(esc)                                  # Esc закрывает окно, игра идёт
        self.assertFalse(ui.scanner_open)
        self.assertTrue(app.running)
        return scanner

    def test_cancel_placement(self):
        ui = self.app.ui
        self.click(ui.rects["stations"].center)
        self.click(ui.rects["build_white_scanner"].center)
        self.click(ui.rects["place_cancel"].center)
        self.assertFalse(self.app.placing)
        self.assertEqual(self.app.player.currencies["credits"], 1000)

    def test_full_white_star_flow(self):
        app = self.app
        scanner = self.build_and_find()
        home = app.systems["home"]
        bs, tr = app.fleet.ships
        app.fleet.teleport(bs, home, scanner)          # транспорт остаётся у планеты: корабли
                                                       # в ряду перекрываются, клик — по линкору
        # первый клик — выбор; повторный клик по кораблю больше не прыгает (снимает выбор)
        self.click_world(bs.x, bs.y)
        self.assertEqual(app.fleet.selected, bs.id)
        self.click_world(bs.x, bs.y)
        self.assertEqual(bs.system, "home")
        self.assertIsNone(app.fleet.selected)
        # прыжок — кнопкой Jump в панели корабля, с подтверждением
        self.click_world(bs.x, bs.y)
        self.assertIn("ship_jump", app.ui.rects)
        self.click(app.ui.rects["ship_jump"].center)
        self.assertEqual(bs.system, "home")                                # ждёт подтверждения
        self.click(app.ui.rects["ship_jump"].center)
        self.assertEqual(bs.system, "white")
        self.settle(1.0)
        self.assertEqual(app.current, "home")                              # вид не переключается
        app.go_to("white")
        self.settle(1.0)
        self.assertEqual(app.current, "white")
        self.assertIn("home_btn", app.ui.rects)
        self.assertEqual(bs.at, "station:home")
        # второй корабль — тоже в КЗ, и улетает к планете
        app.fleet.teleport(tr, app.systems["white"], app.systems["white"].get_object("station:home"))
        app.fleet.order(tr, app.systems["white"], app.systems["white"].planets[0], app.player)
        app.fleet.order(tr, app.systems["white"], app.systems["white"].planets[0], app.player)
        self.settle(1.0)
        # сохранение и загрузка, пока КЗ жива
        app.save_game()
        app2 = self.make_app(load=True)
        self.assertEqual(app2.systems["white"].star.name, app.systems["white"].star.name)
        self.assertEqual(app2.current, "white")
        # сверхновая
        self.clock.t = app.whitestar.star_dies_at + 0.01
        self.settle(0.2)
        self.assertEqual([s.id for s in app.fleet.ships], [bs.id])      # транспорт погиб
        self.assertEqual((bs.system, bs.at), ("home", "station:white"))     # линкор был на вратах
        self.assertEqual(app.current, "white")                              # ещё смотрим на вспышку
        self.settle(config.WHITE_SUPERNOVA_STAY + 1.5)
        self.assertEqual(app.current, "home")
        self.assertNotIn("white", app.systems)
        self.assertNotIn("white_row", app.ui.rects)

    def test_star_dies_while_offline(self):
        app = self.app
        self.build_and_find()
        tr = app.fleet.ships[1]
        app.fleet.teleport(tr, app.systems["white"], app.systems["white"].planets[0])
        app.save_game()
        self.clock.t += config.WHITE_STAR_LIFETIME + 10
        app2 = self.make_app(load=True)
        self.assertNotIn("white", app2.systems)
        self.assertEqual(len(app2.fleet.ships), 1)
        self.assertEqual(app2.whitestar.state(self.clock.t), "idle")      # можно искать снова


    def test_upgrade_from_panel(self):
        app, ui = self.app, self.app.ui
        self.click(ui.rects["stations"].center)
        self.click(ui.rects["build_white_scanner"].center)
        self.click_world(*find_site(app.systems["home"]))
        self.clock.t += config.WHITE_SCANNER_BUILD_TIME
        self.settle(0.1)
        scanner = app.systems["home"].get_object("station:white")
        app.player.currencies.update(credits=100_000, crystals=1000)
        self.click_world(scanner.x, scanner.y)
        self.click(ui.rects["tab_upgrade"].center)
        self.click(ui.rects["upgrade_btn"].center)
        self.assertEqual(app.player.currencies["credits"], 90_000)
        self.assertTrue(app.whitestar.upgrading(self.clock.t))
        self.assertIn("speedup_btn", ui.rects)
        self.click(ui.rects["speedup_btn"].center)                    # 4 часа = 50 кристаллов
        self.assertEqual(app.player.currencies["crystals"], 950)
        self.assertEqual(app.whitestar.level, 2)
        # Move: панель закрывается, выбираем новое место
        self.click(ui.rects["tab_move"].center)
        self.assertEqual(app.placing, "move")
        self.assertFalse(ui.scanner_open)
        self.click(ui.rects["place_cancel"].center)
        self.assertIsNone(app.placing)

    def test_leave_white_star(self):
        app, ui = self.app, self.app.ui
        scanner = self.build_and_find()
        home, white = app.systems["home"], app.systems["white"]
        bs, tr = app.fleet.ships
        app.fleet.teleport(bs, white, white.get_object("station:home"))
        app.fleet.teleport(tr, white, white.planets[0])
        self.click_world(scanner.x, scanner.y)
        self.assertIn("leave_btn", ui.rects)
        self.click(ui.rects["leave_btn"].center)                  # первый клик — только подтверждение
        self.assertIn("white", app.systems)
        self.click(ui.rects["leave_btn"].center)
        self.assertNotIn("white", app.systems)
        self.assertEqual(len(app.fleet.ships), 2)                   # никто не погиб
        self.assertTrue(all((s.system, s.at) == ("home", "station:white") for s in app.fleet.ships))
        self.assertEqual(app.whitestar.state(self.clock.t), "idle")
        self.assertNotIn("leave_btn", ui.rects)

    def test_relics_popup(self):
        app = self.app
        self.build_and_find()
        app.go_to("white", instant=True)
        self.settle(0.1)
        planet = app.systems["white"].planets[0]
        self.click_world(planet.x, planet.y)
        self.assertEqual(app.ui.relics_open, planet.name)
        self.assertIn("relics_window", app.ui.rects)
        esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, scancode=41, mod=0, unicode="")
        app.handle_event(esc)
        self.assertIsNone(app.ui.relics_open)

    def test_old_red_save_migrates(self):
        import json
        app = self.app
        x, y = find_site(app.systems["home"])
        app.save_game()
        with open(self.path, encoding="utf-8") as f:
            data = json.load(f)
        bx, by = app.systems["home"].to_base(x, y)
        data["world"].pop("whitestar", None)
        data["world"]["redstar"] = {"scanner_pos": [bx, by], "scanner_ready_at": 0.0,
                                    "star_seed": 5, "star_dies_at": self.clock.t + 100}
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        app2 = self.make_app(load=True)
        self.assertIsNotNone(app2.systems["home"].get_object("station:white"))
        self.assertEqual(app2.whitestar.level, 1)
        self.assertNotIn("red", app2.systems)


if __name__ == "__main__":
    unittest.main()
