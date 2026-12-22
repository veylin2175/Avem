"""Сканер БЗ: постройка, уровни, ускорение, перенос, поиск, жизнь БЗ, система БЗ с вратами,
реликвии, сверхновая для кораблей."""
import math
import unittest

from game import config
from game.fleet import Fleet, ORBIT
from game.hexgrid import ORIGIN
from game.player import Player
from game.whitestar import BUILDING, FOUND, IDLE, NONE, SCANNING, UPGRADING, WhiteStarProgram
from game.starsystem import (generate_system, generate_white_system, in_band, ring_bands,
                             valid_station_site, white_rings)


def find_site(home):
    for sector in home.sectors.values():
        if not sector.explored or sector.hex == ORIGIN:
            continue
        cx, cy = home.sector_center(sector)
        for r in range(0, 60, 4):
            for i in range(24):
                a = i * math.tau / 24
                x, y = cx + r * math.cos(a), cy + r * math.sin(a)
                if valid_station_site(home, x, y):
                    return x, y
    raise AssertionError("нет места")


class WhiteStarTests(unittest.TestCase):
    def setUp(self):
        self.home = generate_system(466564)
        self.player = Player()
        self.prog = WhiteStarProgram()

    def test_cluster_has_no_white_scanner(self):
        self.assertIsNone(self.home.get_object("station:white"))
        self.assertNotIn("red", config.STAR_TYPES)                 # КЗ удалена из игры
        self.assertEqual(len(self.home.stations), len(config.STAR_TYPES) - 1)

    def test_rings_by_level(self):
        expected = {1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 3, 8: 4, 9: 4, 10: 5}
        for level, rings in expected.items():
            self.assertEqual(white_rings(level), rings)
            s = generate_white_system(7, level)
            self.assertEqual(max(sec.ring for sec in s.sectors.values()), rings)

    def test_white_system_layout(self):
        off = []
        gate_sectors = set()
        for seed in range(1, 40):
            s = generate_white_system(seed, 1 + seed % 10)
            (gate,) = s.stations
            self.assertEqual((gate.kind, gate.target), ("gate", "home"))
            self.assertEqual(s.layout.hex_to_world(gate.sector), (gate.x, gate.y))   # в центре сектора
            lvl = 1 + seed % 10
            self.assertEqual(len(s.planets), config.WHITE_PLANETS_BY_LEVEL[lvl - 1])
            self.assertEqual(len({p.sector for p in s.planets}), len(s.planets))     # по одной в секторе
            self.assertEqual(s.sectors[gate.sector].ring, white_rings(lvl))         # врата — во внешнем поясе
            bands = ring_bands(s.layout, s.sectors)
            limit = s.layout.inner_radius * config.PLACEMENT_FRACTION
            for p in s.planets:
                self.assertNotIn(p.sector, (gate.sector, ORIGIN))
                cx, cy = s.layout.hex_to_world(p.sector)
                self.assertLessEqual(math.hypot(p.x - cx, p.y - cy) + p.radius, limit + 1e-6)  # внутри сектора
                if s.rotates:                                       # «дорожки» нужны только при вращении
                    self.assertTrue(in_band(p.x, p.y, p.radius - 1e-6, bands[s.sectors[p.sector].ring]))
                off.append(math.hypot(p.x - cx, p.y - cy))
                self.assertEqual(p.kind.name, "Crumbling Ice")
                self.assertEqual(len(p.relics), config.WHITE_RELICS_PER_PLANET)
            self.assertEqual({r for p in s.planets for r in p.relics}, {"Relic"})   # подпись — Relic
            for a in s.asteroids:
                self.assertNotEqual(a.sector, ORIGIN)
                self.assertGreater(math.hypot(a.x - gate.x, a.y - gate.y), gate.radius)
            self.assertTrue(all(sec.explored for sec in s.sectors.values()))
            self.assertIs(s.get_object("station:home"), gate)
            gate_sectors.add((s.level, gate.sector))
        self.assertGreater(sum(1 for d in off if d > 5), len(off) // 2)   # планеты не в центрах секторов
        self.assertGreater(len(gate_sectors), 20)                       # врата — в разных секторах

    def test_site_rules(self):
        p = self.home.visible_planets[0]
        self.assertFalse(valid_station_site(self.home, p.x, p.y))                  # на планете
        self.assertFalse(valid_station_site(self.home, 0, 0))                      # на звезде
        closed = next(h for h, s in self.home.sectors.items() if not s.explored)
        self.assertFalse(valid_station_site(self.home, *self.home.layout.hex_to_world(closed)))
        x, y = find_site(self.home)
        self.assertTrue(valid_station_site(self.home, x, y))

    def test_full_cycle(self):
        t = 1000.0
        x, y = find_site(self.home)
        self.assertEqual(self.prog.state(t), NONE)
        self.assertTrue(self.prog.place_scanner(self.home, x, y, self.player, t))
        self.assertEqual(self.player.currencies["credits"], 1000 - config.WHITE_SCANNER_COST)
        self.assertFalse(self.prog.place_scanner(self.home, x, y, self.player, t))   # лимит/деньги
        st = self.home.get_object("station:white")
        self.assertFalse(st.ready)
        self.assertEqual(self.prog.state(t + 1), BUILDING)
        self.assertFalse(self.prog.start_scan(self.player, t + 1))
        self.assertEqual(self.prog.update(self.home, t + config.WHITE_SCANNER_BUILD_TIME), ["built"])
        self.assertTrue(st.ready)
        t2 = t + 10
        self.assertEqual(self.prog.state(t2), IDLE)
        self.assertTrue(self.prog.start_scan(self.player, t2))
        self.assertEqual(self.prog.state(t2 + 30), SCANNING)
        self.assertAlmostEqual(self.prog.scan_left(t2 + 30), config.WHITE_SCAN_TIME - 30)
        self.assertEqual(self.prog.update(self.home, t2 + config.WHITE_SCAN_TIME + 5), ["found"])
        self.assertEqual(self.prog.state(t2 + 100), FOUND)
        # жизнь считается от момента окончания поиска, а не от момента update
        self.assertAlmostEqual(self.prog.star_dies_at, t2 + config.WHITE_SCAN_TIME + config.WHITE_STAR_LIFETIME)
        self.assertIsNotNone(self.prog.system())
        p2 = WhiteStarProgram.from_dict(self.prog.to_dict())
        self.assertEqual(p2, self.prog)
        self.assertEqual(self.prog.update(self.home, self.prog.star_dies_at), ["supernova"])
        self.assertEqual(self.prog.state(self.prog.scanner_ready_at + 1e6), IDLE)     # можно искать снова

    def test_scan_finished_while_offline_and_already_dead(self):
        x, y = find_site(self.home)
        self.prog.place_scanner(self.home, x, y, self.player, 0)
        self.prog.update(self.home, 5)
        self.prog.start_scan(self.player, 10)
        self.assertEqual(self.prog.update(self.home, 10 + config.WHITE_SCAN_TIME + config.WHITE_STAR_LIFETIME + 1),
                         ["found", "supernova"])

    def test_supernova_ships(self):
        x, y = find_site(self.home)
        self.prog.place_scanner(self.home, x, y, self.player, 0)
        scanner = self.home.get_object("station:white")
        red = generate_white_system(11)
        fleet = Fleet.starting(self.home)
        bs, tr = fleet.ships
        fleet.teleport(bs, red, red.get_object("station:home"))
        fleet.teleport(tr, red, red.planets[0])
        self.assertEqual(bs.system, "white")
        gx, gy = red.orbit_point(red.get_object("station:home"))
        self.assertAlmostEqual(bs.x, gx)
        saved, lost = fleet.resolve_supernova("white", "station:home", self.home, scanner)
        self.assertEqual((saved, lost), ([bs], [tr]))
        self.assertEqual(fleet.ships, [bs])
        self.assertEqual((bs.system, bs.at, bs.state), ("home", "station:white", ORBIT))


    def built(self, t=0.0):
        x, y = find_site(self.home)
        self.assertTrue(self.prog.place_scanner(self.home, x, y, self.player, t))
        self.prog.update(self.home, t + config.WHITE_SCANNER_BUILD_TIME)
        return t + config.WHITE_SCANNER_BUILD_TIME

    def test_scan_cost_and_planets_by_level(self):
        from game.whitestar import scan_cost
        from game.starsystem import white_planets
        costs = (0, 100, 250, 500, 1000, 1500, 2500, 5000, 10000, 50000)
        planets = config.WHITE_PLANETS_BY_LEVEL
        for level in range(1, 11):
            self.assertEqual(scan_cost(level), costs[level - 1])
            self.assertEqual(white_planets(level), planets[level - 1])
            self.assertEqual(len(generate_white_system(5, level).planets), planets[level - 1])
        t = self.built()
        self.player.currencies.update(credits=10**6, crystals=10**4, hydrogen=150)
        self.prog.start_upgrade(self.player, t)
        self.prog.speed_up(self.player, t)
        self.prog.update(self.home, t)                                  # уровень 2: поиск — 100 водорода
        self.assertTrue(self.prog.start_scan(self.player, t))
        self.assertEqual(self.player.currencies["hydrogen"], 50)

    def test_upgrade_and_speedup(self):
        t = self.built()
        self.assertEqual(self.prog.level, 1)                              # 1 уровень — сразу
        self.player.currencies.update(credits=10_000_000, crystals=10_000)
        cost, secs = config.WHITE_UPGRADES[2]
        self.assertEqual((cost, secs), (10_000, 4 * 3600.0))
        self.assertTrue(self.prog.start_upgrade(self.player, t))
        self.assertEqual(self.player.currencies["credits"], 10_000_000 - cost)
        self.assertEqual(self.prog.state(t + 1), UPGRADING)
        self.assertFalse(self.prog.start_scan(self.player, t + 1))         # во время улучшения не ищет
        self.assertFalse(self.prog.start_upgrade(self.player, t + 1))      # одно улучшение за раз
        self.assertEqual(self.prog.update(self.home, t + secs), ["upgraded"])
        self.assertEqual(self.prog.level, 2)
        # ускорение: 300 кристаллов за сутки, пропорционально оставшемуся
        t = t + secs
        self.assertTrue(self.prog.start_upgrade(self.player, t))           # 2 → 3: сутки
        self.assertEqual(self.prog.speedup_cost(t), 300)
        self.assertEqual(self.prog.speedup_cost(t + 43_200), 150)
        self.assertEqual(self.prog.speedup_cost(t + 86_399), 1)
        crystals = self.player.currencies["crystals"]
        self.assertTrue(self.prog.speed_up(self.player, t + 43_200))
        self.assertEqual(self.player.currencies["crystals"], crystals - 150)
        self.assertEqual(self.prog.update(self.home, t + 43_200), ["upgraded"])
        self.assertEqual(self.prog.level, 3)
        self.player.currencies["crystals"] = 0
        t += 43_200
        self.prog.start_upgrade(self.player, t)
        self.assertFalse(self.prog.speed_up(self.player, t + 1))           # нет кристаллов

    def test_max_level_and_found_size(self):
        t = self.built()
        self.player.currencies.update(credits=10**9, crystals=10**6)
        for lvl in range(2, 11):
            self.assertTrue(self.prog.start_upgrade(self.player, t))
            self.assertTrue(self.prog.speed_up(self.player, t))
            self.prog.update(self.home, t)
            self.assertEqual(self.prog.level, lvl)
        self.assertIsNone(self.prog.next_upgrade())
        self.assertFalse(self.prog.start_upgrade(self.player, t))
        self.player.currencies["hydrogen"] = 50_000                      # поиск на 10 уровне
        self.assertTrue(self.prog.start_scan(self.player, t))
        self.assertEqual(self.player.currencies["hydrogen"], 0)
        self.prog.update(self.home, t + config.WHITE_SCAN_TIME)
        self.assertEqual(self.prog.star_level, 10)
        self.assertEqual(max(s.ring for s in self.prog.system().sectors.values()), 5)
        p2 = WhiteStarProgram.from_dict(self.prog.to_dict())
        self.assertEqual(p2, self.prog)

    def test_move_scanner(self):
        t = self.built()
        st = self.home.get_object("station:white")
        old = (st.x, st.y)
        target = None
        for sector in self.home.sectors.values():
            if not sector.explored or sector.hex == ORIGIN:
                continue
            cx, cy = self.home.sector_center(sector)
            for r in range(0, 60, 4):
                for i in range(24):
                    a = i * math.tau / 24
                    x, y = cx + r * math.cos(a), cy + r * math.sin(a)
                    if math.hypot(x - st.x, y - st.y) > 20 and valid_station_site(self.home, x, y, ignore=st):
                        target = (x, y)
                        break
                if target:
                    break
            if target:
                break
        self.assertIsNotNone(target)
        self.assertFalse(self.prog.move_scanner(self.home, 0, 0, self.player, t))   # на звезду нельзя
        self.assertTrue(self.prog.move_scanner(self.home, *target, self.player, t))
        st2 = self.home.get_object("station:white")
        self.assertIs(st2, st)                                          # та же станция (корабли при ней)
        self.assertAlmostEqual(st.x, target[0], places=6)
        self.assertAlmostEqual(st.y, target[1], places=6)
        self.assertNotEqual((st.x, st.y), old)
        self.assertEqual(len([s for s in self.home.stations if s.target == "white"]), 1)


if __name__ == "__main__":
    unittest.main()
