"""Фракция Abaddon, модули и бой."""
import math
import unittest

from game import config
from game.combat import Abaddon, Enemy, dps_of, range_of, step
from game.fleet import Fleet
from game.starsystem import generate_white_system
from tests.test_app_whitestar import AppWhiteStarTests


class CombatModelTests(unittest.TestCase):
    def setUp(self):
        self.white = generate_white_system(12345, 2)
        self.force = Abaddon()
        self.fleet = Fleet()

    def test_config(self):
        self.assertEqual(config.SHIP_TYPES["battleship"]["hp"], 4000)
        self.assertEqual(dps_of(["cannon"]), 150)
        self.assertEqual(config.ENEMY_TYPES["harbinger"]["hp"], 6000)
        self.assertEqual(dps_of(config.ENEMY_TYPES["harbinger"]["modules"]), 50)
        self.assertEqual(config.ENEMY_TYPES["harbinger"]["title"], "Abaddon Harbinger")

    def test_spawn_by_level(self):
        self.assertEqual(self.force.spawn_white(generate_white_system(1, 1), 1), [])
        en = self.force.spawn_white(self.white, 2)
        self.assertEqual(len(en), len(self.white.planets))
        self.assertEqual({e.at for e in en}, {self.white.object_id(p) for p in self.white.planets})
        self.assertTrue(all(e.type == "harbinger" and e.hp == 6000 for e in en))
        self.assertEqual(Abaddon.from_dict(self.force.to_dict()).to_dict(), self.force.to_dict())

    def battleship_at(self, planet):
        bs = self.fleet.add("battleship", self.white, planet)
        bs.x, bs.y = self.fleet.slot(self.white, bs)
        return bs

    def sim(self, seconds, dt=0.05):
        events = []
        t = 0.0
        while t < seconds - 1e-9:
            self.force.place({"white": self.white}, self.fleet, dt)
            events += step(dt, self.fleet, self.force)
            t += dt
        return events

    def test_duel_math(self):
        self.force.spawn_white(self.white, 2)
        bs = self.battleship_at(self.white.planets[0])
        e = self.force.enemies[0]
        events = self.sim(10.0)
        self.assertAlmostEqual(e.hp, 6000 - 1500, delta=1)
        self.assertAlmostEqual(bs.hp, 4000 - 500, delta=1)
        sides = {ev[1] for ev in events if ev[0] == "shot"}
        self.assertEqual(sides, {"player", "abaddon"})
        events = self.sim(30.0)
        self.assertNotIn(e, self.force.enemies)
        self.assertIn(("killed_enemy", e, bs), [(k, a, b) for k, a, b in [ev[:3] for ev in events
                                                                           if ev[0] == "killed_enemy"]])
        self.assertAlmostEqual(bs.hp, 2000, delta=1)
        self.assertIsNone(self.force.enemies[0].aim)       # другая — далеко

    def test_target_kept_while_in_range_then_nearest(self):
        e1 = Enemy(1, "harbinger", "white", "planet:0", hp=6000, x=0, y=0)
        e2 = Enemy(2, "harbinger", "white", "planet:0", hp=6000, x=40, y=0)
        self.force.enemies = [e1, e2]
        bs = self.battleship_at(self.white.planets[0])
        bs.x, bs.y = 30, 0                                  # e2 ближе (10), e1 — 30
        step(0.1, self.fleet, self.force)
        self.assertEqual(bs.aim, 2)
        bs.x = 15                                           # e1 стала ближе — цель прежняя
        step(0.1, self.fleet, self.force)
        self.assertEqual(bs.aim, 2)
        e2.x = 500                                          # e2 вышла из радиуса — на e1
        step(0.1, self.fleet, self.force)
        self.assertEqual(bs.aim, 1)

    def test_transport_instakill_unless_busy(self):
        self.force.spawn_white(self.white, 2)
        p = self.white.planets[0]
        tr = self.fleet.add("transport", self.white, p)
        tr.x, tr.y = self.fleet.slot(self.white, tr)
        bs = self.battleship_at(p)
        events = self.sim(0.2)                              # Abaddon занят линкором
        self.assertIn(tr, self.fleet.ships)
        self.fleet.ships.remove(bs)                         # линкора нет — транспорт сразу
        events = self.sim(0.05)
        self.assertNotIn(tr, self.fleet.ships)
        kinds = [ev[0] for ev in events]
        self.assertIn("killed_ship", kinds)
        self.assertTrue(any(ev[0] == "shot" and ev[1] == "abaddon" and ev[3] is tr for ev in events))

    def test_out_of_range_no_fight(self):
        self.force.spawn_white(self.white, 2)
        gate = self.white.get_object("station:home")
        bs = self.fleet.add("battleship", self.white, gate)
        bs.x, bs.y = self.fleet.slot(self.white, bs)
        self.assertEqual(self.sim(1.0), [])
        self.assertEqual(bs.hp, 4000)

    def test_battleship_destroyed(self):
        self.force.spawn_white(self.white, 2)
        bs = self.battleship_at(self.white.planets[0])
        bs.hp = 30
        events = self.sim(1.0)
        self.assertNotIn(bs, self.fleet.ships)
        self.assertIn("killed_ship", [ev[0] for ev in events])

    def test_harbinger_follows_ship_into_its_sector(self):
        self.force.spawn_white(self.white, 2)
        e = self.force.enemies[0]
        planet = self.white.get_object(e.at)
        sector = self.white.sector_at(e.x, e.y)
        # корабль в другом секторе — страж стоит
        gate = self.white.get_object("station:home")
        tr = self.fleet.add("transport", self.white, gate)
        tr.x, tr.y = self.fleet.slot(self.white, tr)
        self.sim(6.0)
        self.assertIsNone(e.dest)
        # астероид в секторе стража — корабль «влетает» туда
        ast = next(a for a in self.white.asteroids if self.white.sector_at(a.x, a.y) is sector
                   and math.hypot(a.x - e.x, a.y - e.y) > 80)
        tr.at = self.white.object_id(ast)
        tr.x, tr.y = self.white.orbit_point(ast)
        self.sim(0.5)
        self.assertIsNotNone(e.alert)
        lo, hi = config.ENEMY_REACT_DELAY
        self.assertTrue(lo - 0.6 <= e.alert[1] <= hi)
        self.sim(hi + 0.1)
        self.assertEqual(e.dest, tr.at)                              # летит туда же, где корабль
        x0 = (e.x, e.y)
        self.sim(1.0)
        self.assertNotEqual((e.x, e.y), x0)
        self.sim(20.0)
        self.assertNotIn(tr, self.fleet.ships)                       # догнал — транспорт уничтожен
        self.sim(20.0)
        self.assertIsNone(e.dest)
        self.assertEqual(e.at, self.white.object_id(ast))           # стоит у нового объекта
        self.assertEqual(Abaddon.from_dict(self.force.to_dict()).to_dict(), self.force.to_dict())
        self.assertIsNot(planet, ast)

    def test_ranges(self):
        self.assertEqual(range_of(["cannon"]), 50)
        self.assertEqual(range_of(["weak_cannon"]), 50)


class AppCombatTests(AppWhiteStarTests):
    def test_level2_white_star_has_guards_and_panels(self):
        app, ui = self.app, self.app.ui
        self.build_and_find()
        app.whitestar.star_level = 2                     # БЗ 2 уровня
        app.spawn_white_star(app.whitestar.star_seed, 2)
        white = app.systems["white"]
        self.assertEqual(len(app.abaddon.in_system("white")), len(white.planets))
        bs = next(s for s in app.fleet.ships if s.type == "battleship")
        self.assertEqual((bs.hp, bs.modules), (4000, ["cannon"]))
        app.go_to("white", instant=True)
        e = app.abaddon.enemies[0]
        app.abaddon.place(app.systems, app.fleet, 0.0)
        app.camera.center_x, app.camera.center_y = e.x, e.y
        self.settle(0.05)
        self.click(app.camera.world_to_screen(e.x, e.y))
        self.assertEqual(app.abaddon.selected, e.id)
        info = app._hud_info().ship
        self.assertTrue(info["enemy"])
        self.assertEqual((info["hp"], info["max_hp"]), (6000, 6000))
        self.assertEqual([m["key"] for m in info["modules"]], ["weak_cannon"])
        self.assertIn("module_row", ui.rects)
        # Modules — окно со всеми модулями игрока
        self.click(ui.rects["modules_btn"].center)
        self.assertTrue(ui.modules_open)
        self.assertEqual([m["key"] for m in app._hud_info().modules], ["cannon"])
        # бой в приложении и сохранение прочности
        app.fleet.teleport(bs, white, white.get_object(e.at))
        for _ in range(40):
            app.update_ships(0.25)
        self.assertLess(e.hp, 6000)
        self.assertLess(bs.hp, 4000)
        app.save_game()
        app2 = self.make_app(load=True)
        e2 = app2.abaddon.get(e.id)
        self.assertAlmostEqual(e2.hp, e.hp, delta=0.5)
        self.assertAlmostEqual(app2.fleet.get(bs.id).hp, bs.hp, delta=0.5)

    def test_battleship_repairs_at_home_and_speedup(self):
        app = self.app
        bs = next(s for s in app.fleet.ships if s.type == "battleship")
        self.assertEqual(bs.system, "home")
        bs.hp = 1000
        self.settle(0.05)
        self.clock.t += config.REPAIR_FULL_TIME / 4                    # четверть времени — +1000 HP
        self.settle(0.05)
        self.assertAlmostEqual(bs.hp, 2000, delta=15)
        cost = app.speedup_cost(f"repair:{bs.id}")
        self.assertGreater(cost, 0)
        app.player.currencies["crystals"] = 100
        app.fleet.selected = bs.id
        self.settle(0.05)
        self.assertIn(f"speedup:repair:{bs.id}", self.app.ui.rects)
        self.click(self.app.ui.rects[f"speedup:repair:{bs.id}"].center)
        self.assertEqual(bs.hp, 4000)
        self.assertEqual(app.player.currencies["crystals"], 100 - cost)
        # в полёте и не дома — не ремонтируется и не ускоряется
        bs.hp = 1000
        bs.state = "flying"
        self.clock.t += 120
        self.settle(0.05)
        self.assertEqual(bs.hp, 1000)
        self.assertNotIn(f"repair:{bs.id}", app._timers(app.now()))

    def test_loading_relic_returns_when_transport_destroyed(self):
        app = self.app
        self.build_and_find()
        app.whitestar.star_level = 2
        app.spawn_white_star(app.whitestar.star_seed, 2)
        white = app.systems["white"]
        planet = white.planets[0]
        tr = next(s for s in app.fleet.ships if s.type == "transport")
        app.fleet.teleport(tr, white, planet)
        app.abaddon.enemies = []                                     # пока без стражей
        n = len(planet.relics)
        app.whitestar.start_loading(tr.id, white.object_id(planet), planet.name, 0, app.now())
        app.abaddon.spawn_white(white, 2)
        for _ in range(4):
            app.update_ships(0.1)
        self.assertNotIn(tr, app.fleet.ships)
        self.settle(0.05)
        self.assertEqual(app.whitestar.loading, [])
        self.assertEqual(len(planet.relics), n)                      # реликвия осталась на планете

    def test_level1_has_no_guards(self):
        self.build_and_find()
        self.assertEqual(self.app.abaddon.enemies, [])


del AppWhiteStarTests


if __name__ == "__main__":
    unittest.main()
