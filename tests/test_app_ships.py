"""Корабли в приложении: выбор ЛКМ, приказы ПКМ, сохранение (программный режим, без окна)."""
import os
import tempfile
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from game import config  # noqa: E402
from game.fleet import FLYING, ORBIT, PENDING  # noqa: E402


class AppShipsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._gpu = config.USE_GPU
        config.USE_GPU = False

    @classmethod
    def tearDownClass(cls):
        config.USE_GPU = cls._gpu
        pygame.quit()

    def setUp(self):
        from game.app import App
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "save.json")
        self.app = App(seed=466564, fullscreen=False, size=(1200, 800), save_path=self.path, load_save=False)
        cam = self.app.camera
        bs = self.app.fleet.ships[0]
        cam.zoom = cam.target_zoom = 4.0                        # приблизить к кораблям
        cam.center_x, cam.center_y = bs.x, bs.y
        if hasattr(cam, "pin"):
            cam.pin = None

    def click(self, button, world):
        pos = tuple(round(v) for v in self.app.camera.world_to_screen(*world))
        self.app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=button, pos=pos))
        self.app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=button, pos=pos))

    def test_select_order_launch_and_save(self):
        app = self.app
        bs, tr = app.fleet.ships
        self.click(1, (bs.x, bs.y))
        self.assertEqual(app.fleet.selected, bs.id)
        app.draw((0, 0))                                         # рисуется без ошибок (с подсветкой)
        target = next(a for a in app.system.visible_asteroids)
        app.camera.center_x, app.camera.center_y = target.x, target.y
        self.click(3, (target.x, target.y))
        self.assertEqual(bs.state, PENDING)
        app.draw((0, 0))
        self.click(3, (target.x, target.y))                      # второй ПКМ — сразу
        self.assertEqual(bs.state, FLYING)
        self.assertLess(app.player.currencies["hydrogen"], 1000)
        app.update_ships(0.5)
        app.draw((0, 0))
        app.save_game()

        from game.app import App
        app2 = App(fullscreen=False, size=(1200, 800), save_path=self.path, load_save=True)
        self.assertEqual([s.to_dict() for s in app2.fleet.ships], [s.to_dict() for s in app.fleet.ships])
        self.assertEqual(app2.player.currencies["hydrogen"], app.player.currencies["hydrogen"])
        for _ in range(60 * 30):
            app2.update_ships(1 / 30)
        self.assertEqual(app2.fleet.ships[0].state, ORBIT)
        self.assertEqual(app2.fleet.ships[0].at, app.system.object_id(target))

    def test_cancel_by_clicking_own_ship_and_deselect(self):
        app = self.app
        bs, tr = app.fleet.ships
        self.click(1, (tr.x, tr.y))
        target = app.system.visible_asteroids[0]
        cx, cy = app.camera.center_x, app.camera.center_y
        app.camera.center_x, app.camera.center_y = target.x, target.y
        self.click(3, (target.x, target.y))
        self.assertEqual(tr.state, PENDING)
        app.camera.center_x, app.camera.center_y = cx, cy
        self.click(3, (tr.x, tr.y))                              # ПКМ по месту стоянки — отмена
        self.assertEqual(tr.state, ORBIT)
        esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, scancode=41, mod=0)
        app.handle_event(esc)
        self.assertIsNone(app.fleet.selected)
        self.assertTrue(app.running)                             # первый Esc только снял выбор

    def test_rmb_drag_does_not_order(self):
        app = self.app
        bs = app.fleet.ships[0]
        self.click(1, (bs.x, bs.y))
        target = app.system.visible_asteroids[0]
        app.camera.center_x, app.camera.center_y = target.x, target.y
        p = tuple(round(v) for v in app.camera.world_to_screen(target.x, target.y))
        app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=p))
        app.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(p[0] + 40, p[1]), rel=(40, 0), buttons=(0, 0, 1)))
        app.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=(p[0] + 40, p[1])))
        self.assertEqual(bs.state, ORBIT)


if __name__ == "__main__":
    unittest.main()


class DevRevealTests(unittest.TestCase):
    """] — режим разработчика: все сектора открыты, в сохранение это не попадает."""

    @classmethod
    def setUpClass(cls):
        cls._gpu = config.USE_GPU
        config.USE_GPU = False

    @classmethod
    def tearDownClass(cls):
        config.USE_GPU = cls._gpu
        pygame.quit()

    def test_toggle_and_save(self):
        import json
        from game.app import App
        path = os.path.join(tempfile.mkdtemp(), "save.json")
        app = App(seed=466564, fullscreen=False, size=(1200, 800), save_path=path, load_save=False)
        home = app.systems["home"]
        before = {h for h, s in home.sectors.items() if s.explored}
        self.assertLess(len(before), len(home.sectors))
        app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHTBRACKET,
                                            scancode=pygame.KSCAN_RIGHTBRACKET, mod=0, unicode="]"))
        self.assertTrue(app.dev_reveal)
        self.assertTrue(all(s.explored for s in home.sectors.values()))
        self.assertEqual(len(home.visible_planets), len(home.planets))
        app.save_game()
        with open(path, encoding="utf-8") as f:
            saved = {tuple(c) for c in json.load(f)["world"]["explored"]["home"]}
        self.assertEqual(saved, {(h.q, h.r) for h in before})      # в сохранении — как было
        app.toggle_dev_reveal()
        self.assertEqual({h for h, s in home.sectors.items() if s.explored}, before)
