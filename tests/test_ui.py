"""Интерфейс: клики и ввод ника (программный режим, без окна)."""
import os
import tempfile
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

from game import config, savegame
from game.app import App


class UIFlowTests(unittest.TestCase):
    def setUp(self):
        config.USE_GPU = False
        self.path = os.path.join(tempfile.mkdtemp(), "save.json")
        self.app = App(seed=42, fullscreen=False, size=(1280, 800), save_path=self.path)
        self.app.draw(mouse_pos=(5, 5))

    def tearDown(self):
        pygame.quit()

    def send(self, *events):
        for e in events:
            self.app.handle_event(e)
        self.app.draw(mouse_pos=(5, 5))

    def click(self, pos):
        self.send(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos),
                  pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos))

    def key(self, k):
        return pygame.event.Event(pygame.KEYDOWN, key=k, scancode=0, mod=0, unicode="")

    def test_rename_flow_and_save(self):
        ui = self.app.ui
        self.click(ui.rects["level"].center)
        self.assertTrue(ui.player_open)
        self.click(ui.rects["rename_btn"].center)
        self.assertTrue(ui.rename_open)
        self.send(*[self.key(pygame.K_BACKSPACE)] * 10)
        self.send(*[pygame.event.Event(pygame.TEXTINPUT, text=c) for c in "Звёздный волк 2026!!"])
        self.assertEqual(len(ui.rename_text), config.NICKNAME_MAX_LEN)
        self.send(self.key(pygame.K_RETURN))
        self.assertFalse(ui.rename_open)
        self.assertEqual(self.app.player.nickname, "Звёздный волк 20")
        self.assertEqual(savegame.load(self.path)["player"]["nickname"], "Звёздный волк 20")

    def test_cancel_keeps_name_and_esc_does_not_quit(self):
        ui = self.app.ui
        self.click(ui.rects["nickname"].center)
        self.click(ui.rects["rename_btn"].center)
        self.send(pygame.event.Event(pygame.TEXTINPUT, text="X"), self.key(pygame.K_ESCAPE))
        self.assertFalse(ui.rename_open)
        self.assertEqual(self.app.player.nickname, "Adem")
        self.send(self.key(pygame.K_ESCAPE))          # закрывает окно игрока, а не игру
        self.assertFalse(ui.player_open)
        self.assertTrue(self.app.running)

    def test_empty_name_rejected(self):
        ui = self.app.ui
        self.click(ui.rects["level"].center)
        self.click(ui.rects["rename_btn"].center)
        self.send(*[self.key(pygame.K_BACKSPACE)] * 10, self.key(pygame.K_RETURN))
        self.assertTrue(ui.rename_open)
        self.assertTrue(ui.rename_error)
        self.assertEqual(self.app.player.nickname, "Adem")

    def test_click_on_hud_does_not_reach_map(self):
        ui = self.app.ui
        pos = ui.rects["credits"].center
        self.send(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
        self.assertFalse(self.app.camera.dragging)

    def test_reload_restores_world_and_player(self):
        self.app.player.add_xp(500)
        self.app.go_to("blue", instant=True)
        self.app.save_game()
        pygame.quit()
        app2 = App(fullscreen=False, size=(1280, 800), save_path=self.path)
        self.assertEqual(app2.systems["home"].seed, 42)
        self.assertEqual(app2.current, "blue")
        self.assertEqual(app2.player.xp, 500)


if __name__ == "__main__":
    unittest.main()
