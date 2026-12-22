"""Сканеры секторов (Short / Large Range), верфь и счётчик кораблей."""
import unittest

from game import config
from game.player import Player
from game.starsystem import generate_system
from game.stations import LONG, SHORT, SectorScanners, Shipyard, adjacent_now, shipyard_capacity
from tests.test_app_whitestar import AppWhiteStarTests
from tests.test_whitestar import find_site


class SectorScannerTests(unittest.TestCase):
    def setUp(self):
        self.home = generate_system(466564)
        self.player = Player()
        self.player.currencies["credits"] = 10 ** 9

    def test_costs_grow_and_limit_is_12(self):
        for s in self.home.sectors.values():         # места хватит на все 12
            s.explored = True
        sc = SectorScanners()
        spent = 0
        for n in range(12):
            self.assertEqual(sc.cost(SHORT), config.SR_SCANNER_COSTS[n])
            x, y = find_site(self.home)
            self.assertIsNotNone(sc.place(SHORT, self.home, x, y, self.player, 0.0))
            spent += config.SR_SCANNER_COSTS[n]
        self.assertEqual(config.SR_SCANNER_COSTS, (4_000, 10_000, 25_000, 75_000, 150_000, 250_000, 500_000,
                                                   1_000_000, 2_000_000, 4_000_000, 8_000_000, 15_000_000))
        self.assertIsNone(sc.cost(SHORT))
        self.assertFalse(sc.can_build(SHORT, 10 ** 9))
        self.assertEqual(self.player.currencies["credits"], 10 ** 9 - spent)
        self.assertEqual(sc.cost(LONG), 20_000_000)
        x, y = find_site(self.home)
        self.assertEqual(sc.place(LONG, self.home, x, y, self.player, 0.0), "lrscan")
        self.assertFalse(sc.can_build(LONG, 10 ** 9))                     # один на систему

    def test_short_range_opens_a_neighbour_in_two_days(self):
        sc = SectorScanners()
        x, y = find_site(self.home)
        sid = sc.place(SHORT, self.home, x, y, self.player, 0.0)
        self.assertEqual(sc.candidates(sid, self.home, 10.0), [])         # ещё строится
        self.assertEqual(sc.update(self.home, config.SR_SCANNER_BUILD_TIME), [("built", sid)])
        t = config.SR_SCANNER_BUILD_TIME
        st = self.home.get_object(f"station:{sid}")
        own = self.home.sectors[st.sector]
        cands = sc.candidates(sid, self.home, t)
        self.assertTrue(cands)
        near = adjacent_now(self.home, own)
        for c in cands:
            self.assertIn(c, near)
            self.assertFalse(c.explored)
        far = next(s for s in self.home.sectors.values() if not s.explored and s not in near)
        self.assertFalse(sc.start_scan(sid, far, self.home, t))            # не сосед
        target = cands[0]
        self.assertTrue(sc.start_scan(sid, target, self.home, t))
        self.assertEqual(sc.candidates(sid, self.home, t), [])            # занят
        self.assertEqual(sc.update(self.home, t + config.SECTOR_SCAN_TIME - 1), [])
        self.assertFalse(target.explored)
        self.assertEqual(sc.update(self.home, t + config.SECTOR_SCAN_TIME), [("explored", sid, target.hex)])
        self.assertTrue(target.explored)
        self.assertEqual(config.SECTOR_SCAN_TIME, 2 * 86400)
        sc2 = SectorScanners.from_dict(sc.to_dict())
        self.assertEqual(sc2.to_dict(), sc.to_dict())

    def test_short_range_circle_covers_all_sectors_around(self):
        from game.hexgrid import ORIGIN
        for s in self.home.sectors.values():
            if s.ring in (1, 2):
                near = adjacent_now(self.home, s)      # без поворота: ровно 6 соседей
                self.assertEqual({o.hex for o in near}, {h for h in self.home.sectors if h.distance(s.hex) == 1})
        for t in (17.0, 123.0, 777.0):                 # пояса повернулись: соседи все, кто задевает круг
            self.home.set_time(t)
            for s in self.home.sectors.values():
                if s.ring in (1, 2, 3):
                    n = len(adjacent_now(self.home, s))
                    self.assertTrue(6 <= n <= 9, n)

    def test_speedup_for_crystals(self):
        sc = SectorScanners()
        x, y = find_site(self.home)
        sid = sc.place(SHORT, self.home, x, y, self.player, 0.0)
        sc.update(self.home, 100.0)
        target = sc.candidates(sid, self.home, 100.0)[0]
        sc.start_scan(sid, target, self.home, 100.0)
        it = sc.get(sid)
        self.assertEqual(sc.speedup_cost(it, 100.0), 2 * config.SPEEDUP_CRYSTALS_PER_DAY)
        self.assertEqual(sc.speedup_cost(it, 100.0 + 86400), config.SPEEDUP_CRYSTALS_PER_DAY)
        self.player.currencies["crystals"] = 10
        self.assertFalse(sc.speed_up(sid, self.player, 100.0))
        self.player.currencies["crystals"] = 1000
        self.assertTrue(sc.speed_up(sid, self.player, 100.0))
        self.assertEqual(self.player.currencies["crystals"], 1000 - 2 * config.SPEEDUP_CRYSTALS_PER_DAY)
        self.assertEqual(sc.update(self.home, 100.0), [("explored", sid, target.hex)])
        self.assertTrue(target.explored)
        self.assertFalse(sc.speed_up(sid, self.player, 100.0))

    def test_large_range_opens_any_sector(self):
        sc = SectorScanners()
        x, y = find_site(self.home)
        sc.place(LONG, self.home, x, y, self.player, 0.0)
        sc.update(self.home, 100.0)
        closed = [s for s in self.home.sectors.values() if not s.explored]
        self.assertEqual(len(sc.candidates("lrscan", self.home, 100.0)), len(closed))
        far = max(closed, key=lambda s: s.ring)
        self.assertTrue(sc.start_scan("lrscan", far, self.home, 100.0))
        sc.update(self.home, 100.0 + config.SECTOR_SCAN_TIME)
        self.assertTrue(far.explored)

    def test_two_scanners_cannot_target_one_sector(self):
        sc = SectorScanners()
        x, y = find_site(self.home)
        a = sc.place(SHORT, self.home, x, y, self.player, 0.0)
        x, y = find_site(self.home)
        sc.place(LONG, self.home, x, y, self.player, 0.0)
        sc.update(self.home, 100.0)
        target = sc.candidates(a, self.home, 100.0)[0]
        self.assertTrue(sc.start_scan(a, target, self.home, 100.0))
        self.assertNotIn(target, sc.candidates("lrscan", self.home, 100.0))


class ShipyardTests(unittest.TestCase):
    def test_levels_capacity_and_costs(self):
        home, player = generate_system(466564), Player()
        player.currencies["credits"] = 10 ** 9
        y = Shipyard()
        self.assertEqual(y.capacity(0.0), 0)
        x_, y_ = find_site(home)
        self.assertTrue(y.place(home, x_, y_, player, 0.0))
        self.assertEqual(player.currencies["credits"], 10 ** 9 - 4_000)
        self.assertFalse(y.place(home, *find_site(home), player, 0.0))          # одна
        self.assertEqual(y.capacity(1.0), 3)                                     # строится, но место есть
        self.assertFalse(y.can_produce("transport", 10 ** 9, 0, 1.0))            # строить корабли — нельзя
        self.assertEqual(y.update(home, config.SHIPYARD_BUILD_TIME), ["built"])
        t = config.SHIPYARD_BUILD_TIME
        self.assertEqual(y.capacity(t), 3)
        for level in range(2, 13):
            before = player.currencies["credits"]
            self.assertTrue(y.start_upgrade(player, t))
            self.assertEqual(before - player.currencies["credits"], config.SR_SCANNER_COSTS[level - 1])
            self.assertFalse(y.start_upgrade(player, t))                       # уже улучшается
            t += config.SHIPYARD_UPGRADE_TIME
            self.assertEqual(y.update(home, t), ["upgraded"])
            self.assertEqual(y.level, level)
            self.assertEqual(y.capacity(t), level + 2)
        self.assertIsNone(y.next_cost())
        self.assertFalse(y.start_upgrade(player, t))
        self.assertEqual(shipyard_capacity(12), 14)
        self.assertEqual(Shipyard.from_dict(y.to_dict()), y)


class AppStationsTests(AppWhiteStarTests):
    def build(self, key):
        app, ui = self.app, self.app.ui
        self.click(ui.rects["stations"].center)
        self.click(ui.rects[f"build_{key}"].center)
        self.assertIsNotNone(app.placing)
        x, y = find_site(app.systems["home"])
        app.camera.center_x, app.camera.center_y = x, y
        app.draw((0, 0))
        self.click(app.camera.world_to_screen(x, y))
        self.assertIsNone(app.placing)

    def test_short_scanner_flow_and_counter(self):
        app, ui = self.app, self.app.ui
        app.player.currencies["credits"] = 100_000
        self.assertEqual(ui.rects.get("fleet") is not None, True)
        self.build("sr_scanner")
        self.assertEqual(app.player.currencies["credits"], 100_000 - 4_000)
        self.clock.t += config.SR_SCANNER_BUILD_TIME
        self.settle(0.1)
        st = app.systems["home"].get_object("station:sr1")
        self.assertTrue(st.ready)
        self.click_world(st.x, st.y)
        self.assertEqual(ui.sector_scanner_open, "sr1")
        self.click(ui.rects["sector_scan_btn"].center)
        self.assertEqual(app.picking, "sr1")
        target = app.scanners.candidates("sr1", app.systems["home"], app.now())[0]
        cam = app.camera
        cx, cy = app.systems["home"].sector_center(target)
        cam.center_x, cam.center_y = cx, cy
        app.draw((0, 0))
        self.click(cam.world_to_screen(cx, cy))
        self.assertIsNone(app.picking)
        self.assertIsNotNone(app.scanners.get("sr1")["scan"])
        # ускорение за кристаллы — в окне сканера
        app.player.currencies["crystals"] = 0
        self.click_world(st.x, st.y)
        self.assertNotIn("speedup:sscan:sr1", ui.rects)                # кристаллов нет
        app.player.currencies["crystals"] = 1000
        self.settle(0.05)
        self.click(ui.rects["speedup:sscan:sr1"].center)
        self.assertTrue(target.explored)
        self.assertEqual(app.player.currencies["crystals"], 1000 - 2 * config.SPEEDUP_CRYSTALS_PER_DAY)
        # сохранение: сканер и открытый сектор на месте
        app.save_game()
        app2 = self.make_app(load=True)
        self.assertIsNotNone(app2.systems["home"].get_object("station:sr1"))
        self.assertTrue(app2.systems["home"].sectors[target.hex].explored)

    def test_shipyard_counter(self):
        app, ui = self.app, self.app.ui
        app.player.currencies["credits"] = 100_000
        n = len(app.fleet.ships)
        self.assertEqual(app._hud_info().fleet, (n, None))
        self.build("shipyard")
        self.clock.t += config.SHIPYARD_BUILD_TIME
        self.settle(0.1)
        self.assertEqual(app._hud_info().fleet, (n, 3))
        st = app.systems["home"].get_object("station:shipyard")
        self.click_world(st.x, st.y)
        self.assertTrue(ui.shipyard_open)
        self.click(ui.rects["shipyard_upgrade_btn"].center)
        self.assertEqual(app.player.currencies["credits"], 100_000 - 4_000 - 10_000)
        self.clock.t += config.SHIPYARD_UPGRADE_TIME
        self.settle(0.1)
        self.assertEqual(app.shipyard.level, 2)
        self.assertEqual(app._hud_info().fleet, (n, 4))

    def test_build_ships_at_shipyard(self):
        app, ui = self.app, self.app.ui
        app.player.currencies["credits"] = 100_000
        app.player.currencies["crystals"] = 0
        self.build("shipyard")
        n = len(app.fleet.ships)
        st = app.systems["home"].get_object("station:shipyard")
        self.click_world(st.x, st.y)
        self.assertTrue(ui.shipyard_open)
        self.assertNotIn("produce_transport", ui.rects)                  # ещё строится
        self.clock.t += config.SHIPYARD_BUILD_TIME
        self.settle(0.05)
        self.assertIn("produce_transport", ui.rects)
        cr = app.player.currencies["credits"]
        self.click(ui.rects["produce_transport"].center)
        self.assertEqual(app.player.currencies["credits"], cr - config.SHIP_BUILD["transport"]["credits"])
        self.assertNotIn("produce_miner", ui.rects)                      # по одному за раз
        self.clock.t += config.SHIP_BUILD["transport"]["time"]
        self.settle(0.1)
        self.assertEqual(len(app.fleet.ships), n + 1)
        new = app.fleet.ships[-1]
        self.assertEqual((new.type, new.system, new.at), ("transport", "home", "station:shipyard"))
        # места нет (3 из 3) — строить нельзя
        self.assertEqual(len(app.fleet.ships), app.shipyard.capacity(app.now()))
        self.assertNotIn("produce_miner", ui.rects)
        self.assertFalse(app.shipyard.produce("miner", app.player, len(app.fleet.ships), app.now()))
        # сохранение: новый корабль и идущее производство
        app.shipyard.level = 2
        self.settle(0.05)
        self.click(ui.rects["produce_miner"].center)
        app.save_game()
        app2 = self.make_app(load=True)
        self.assertEqual(app2.shipyard.production["type"], "miner")
        self.assertEqual(len(app2.fleet.ships), n + 1)

    def test_everything_can_be_sped_up(self):
        """Ускорение за кристаллы: постройки, улучшения, поиск БЗ, изучение, производство, открытие."""
        from game.speedup import crystals_for
        app, ui = self.app, self.app.ui
        app.player.currencies["credits"] = 10 ** 7
        app.player.currencies["crystals"] = 10 ** 6
        home = app.systems["home"]
        self.assertEqual(crystals_for(86400), config.SPEEDUP_CRYSTALS_PER_DAY)
        self.assertEqual(crystals_for(60), 1)
        self.assertEqual(crystals_for(0), 0)
        # постройки
        self.build("shipyard")
        self.build("research_station")
        self.build("sr_scanner")
        self.build("white_scanner")
        for key in ("sy_build", "rs_build", "sbuild:sr1", "ws_build"):
            self.assertIn(key, app._timers(app.now()))
            cr = app.player.currencies["crystals"]
            self.assertTrue(app.speed_up(key))
            self.assertEqual(app.player.currencies["crystals"], cr - 1)          # минута — 1 кристалл
            self.assertNotIn(key, app._timers(app.now()))
        self.assertEqual(app.shipyard.state(app.now()), "ready")
        self.assertTrue(home.get_object("station:research").ready)
        self.assertTrue(home.get_object("station:sr1").ready)
        self.assertEqual(app.whitestar.state(app.now()), "idle")
        # улучшение верфи, производство
        app.shipyard.start_upgrade(app.player, app.now())
        self.assertTrue(app.speed_up("sy_upgrade"))
        self.assertEqual(app.shipyard.level, 2)
        n = len(app.fleet.ships)
        app.shipyard.produce("battleship", app.player, n, app.now())
        cost = app.speedup_cost("sy_ship")
        self.assertEqual(cost, crystals_for(config.SHIP_BUILD["battleship"]["time"]))
        self.assertTrue(app.speed_up("sy_ship"))
        self.assertEqual(len(app.fleet.ships), n + 1)
        # поиск БЗ
        app.whitestar.start_scan(app.player, app.now())
        self.assertTrue(app.speed_up("ws_scan"))
        self.assertTrue(app.whitestar.star_alive)
        # изучение реликвии: текущая заканчивается, следующая начинается сразу
        app.research.add_relic(app.now())
        app.research.add_relic(app.now())
        self.assertEqual(app.speedup_cost("rs_research"), crystals_for(config.RESEARCH_TIME))
        self.assertTrue(app.speed_up("rs_research"))
        self.assertEqual([x["state"] for x in app.research.slots(app.now())][:2], ["done", "researching"])
        # в окне — кнопка SPEED UP RESEARCH
        app.ui.open_research()
        self.settle(0.05)
        self.assertIn("speedup:rs_research", ui.rects)
        self.click(ui.rects["speedup:rs_research"].center)
        self.assertEqual(app.research.done_count(app.now()), 2)
        # без кристаллов — нельзя
        app.player.currencies["crystals"] = 0
        app.research.add_relic(app.now())
        self.assertFalse(app.speed_up("rs_research"))


del AppWhiteStarTests


if __name__ == "__main__":
    unittest.main()
