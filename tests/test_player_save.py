"""Тесты игрока (уровни, ник) и сохранения."""
import json
import os
import tempfile
import unittest

from game import config, savegame
from game.player import Player, level_for_xp, xp_for_level, xp_to_advance
from game.starsystem import generate_star_system, generate_system


class LevelTests(unittest.TestCase):
    def test_xp_steps(self):
        self.assertEqual(xp_to_advance(1), 50)
        self.assertEqual(xp_to_advance(2), 100)
        self.assertEqual(xp_for_level(1), 0)
        self.assertEqual(xp_for_level(2), 50)
        self.assertEqual(xp_for_level(3), 150)
        self.assertEqual(xp_for_level(4), 300)

    def test_level_from_xp(self):
        self.assertEqual(level_for_xp(0), 1)
        self.assertEqual(level_for_xp(49), 1)
        self.assertEqual(level_for_xp(50), 2)
        self.assertEqual(level_for_xp(149), 2)
        self.assertEqual(level_for_xp(150), 3)
        self.assertEqual(level_for_xp(10 ** 9), config.MAX_LEVEL)

    def test_player_progress_and_cap(self):
        p = Player()
        self.assertEqual((p.level, p.xp_in_level, p.xp_needed), (1, 0, 50))
        self.assertEqual(p.add_xp(170), 2)                 # 1 → 3
        self.assertEqual((p.level, p.xp_in_level, p.xp_needed), (3, 20, 150))
        p.add_xp(10 ** 9)
        self.assertEqual(p.level, config.MAX_LEVEL)
        self.assertEqual(p.xp_needed, 0)

    def test_defaults_and_rename(self):
        p = Player()
        self.assertEqual(p.nickname, "Adem")
        self.assertEqual(p.currencies, {"credits": 1000, "hydrogen": 1000, "crystals": 1000})
        self.assertEqual(p.scores, {"WS": 0, "BS": 0, "QS": 0})
        self.assertFalse(p.rename("   "))
        self.assertTrue(p.rename("  Капитан   Немо  "))
        self.assertEqual(p.nickname, "Капитан Немо")
        p.rename("x" * 100)
        self.assertEqual(len(p.nickname), config.NICKNAME_MAX_LEN)


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "sub", "save.json")

    def test_round_trip(self):
        p = Player()
        p.rename("Нео")
        p.add_xp(321)
        p.scores["QS"] = 7
        p.currencies["credits"] = 2_641_908
        home = generate_system(4242)
        home.sectors[next(h for h, s in home.sectors.items() if not s.explored)].explored = True
        systems = {"home": home, "blue": generate_star_system("blue", 5)}
        savegame.save({"player": p.to_dict(),
                       "world": {"seed": 4242, "current": "blue",
                                 "explored": savegame.explored_to_dict(systems)},
                       "settings": {"skin": "classic", "show_grid": False}}, self.path)
        data = savegame.load(self.path)
        self.assertEqual(data["version"], savegame.VERSION)
        q = Player.from_dict(data["player"])
        self.assertEqual(q.to_dict(), p.to_dict())
        self.assertEqual(data["world"]["current"], "blue")
        fresh = {"home": generate_system(4242), "blue": generate_star_system("blue", 5)}
        savegame.apply_explored(fresh, data["world"]["explored"])
        self.assertEqual(savegame.explored_to_dict(fresh), savegame.explored_to_dict(systems))
        self.assertFalse(os.path.exists(self.path + ".tmp"))

    def test_missing_and_broken(self):
        self.assertIsNone(savegame.load(self.path))
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as f:
            f.write("{not json")
        self.assertIsNone(savegame.load(self.path))
        self.assertTrue(os.path.exists(self.path + ".broken"))

    def test_old_save_without_new_fields(self):
        q = Player.from_dict({"nickname": "Old"})
        self.assertEqual(q.nickname, "Old")
        self.assertEqual(q.currencies["hydrogen"], 1000)


if __name__ == "__main__":
    unittest.main()
