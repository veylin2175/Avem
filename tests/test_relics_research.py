"""Панель корабля (About / Move, полосы отсчёта), погрузка реликвий на транспорт,
исследовательская станция и её очередь."""
import unittest

import pygame

from game import config
from game.research import ResearchProgram
from tests.test_app_whitestar import AppWhiteStarTests
from tests.test_whitestar import find_site


class ResearchProgramTests(unittest.TestCase):
    def test_queue_is_sequential_and_works_offline(self):
        from game.starsystem import generate_system
        from game.player import Player
        home, player = generate_system(466564), Player()
        r = ResearchProgram()
        x, y = find_site(home)
        self.assertTrue(r.place(home, x, y, player, 0.0))
        self.assertEqual(player.currencies["credits"], 1000 - config.RESEARCH_COST)
        self.assertFalse(r.add_relic(10.0))                              # ещё строится
        self.assertEqual(r.update(home, config.RESEARCH_BUILD_TIME), ["built"])
        t = config.RESEARCH_BUILD_TIME
        for _ in range(config.RESEARCH_SLOTS):
            self.assertTrue(r.add_relic(t))
        self.assertFalse(r.add_relic(t))                                  # 4 места — полна
        slots = r.slots(t + 600)
        self.assertEqual([s_["state"] for s_ in slots], ["researching", "queued", "queued", "queued"])
        self.assertAlmostEqual(slots[0]["left"], config.RESEARCH_TIME - 600)
        # игра выключена 2.5 часа: изучены две (ждут Open), третья идёт полчаса
        later = t + 2.5 * config.RESEARCH_TIME
        self.assertEqual(r.update(home, later), ["researched", "researched"])
        self.assertEqual(r.update(home, later), [])
        self.assertEqual(r.done_count(later), 2)
        self.assertEqual(r.researched, 0)                                 # сами не открываются
        states = [s_["state"] for s_ in r.slots(later)]
        self.assertEqual(states, ["done", "done", "researching", "queued"])
        self.assertAlmostEqual(r.slots(later)[2]["left"], config.RESEARCH_TIME * 0.5)
        r2 = ResearchProgram.from_dict(r.to_dict())
        self.assertEqual(r2, r)
        # Open: награда, реликвия исчезает, остальные сдвигаются; неизученную не открыть
        self.assertIsNone(r.open(2, player, later))
        cr, h2 = player.currencies["credits"], player.currencies.get("hydrogen", 0)
        self.assertEqual(r.open(1, player, later), config.RESEARCH_REWARD)
        self.assertEqual(player.currencies["credits"], cr + config.RESEARCH_REWARD["credits"])
        self.assertEqual(player.currencies["hydrogen"], h2 + config.RESEARCH_REWARD["hydrogen"])
        self.assertEqual(r.researched, 1)
        self.assertEqual([s_["state"] for s_ in r.slots(later)], ["done", "researching", "queued", "empty"])
        # место освободилось — новая реликвия встаёт в конец
        self.assertTrue(r.add_relic(later))
        # следующая изучается, даже если готовую не открыли
        self.assertEqual(r.update(home, t + 3 * config.RESEARCH_TIME), ["researched"])
        self.assertEqual([s_["state"] for s_ in r.slots(t + 3 * config.RESEARCH_TIME)],
                         ["done", "done", "researching", "queued"])

    def test_add_slot(self):
        from game.player import Player
        r, player = ResearchProgram(), Player()
        self.assertEqual(r.slots_count, config.RESEARCH_SLOTS)
        player.currencies["crystals"] = config.RESEARCH_SLOT_COST - 1
        self.assertFalse(r.add_slot(player))
        player.currencies["crystals"] = 100 * config.RESEARCH_SLOT_COST
        while r.add_slot(player):
            pass
        self.assertEqual(r.slots_count, config.RESEARCH_SLOTS_MAX)
        spent = (config.RESEARCH_SLOTS_MAX - config.RESEARCH_SLOTS) * config.RESEARCH_SLOT_COST
        self.assertEqual(player.currencies["crystals"], 100 * config.RESEARCH_SLOT_COST - spent)
        self.assertEqual(len(r.slots(0.0)), config.RESEARCH_SLOTS_MAX)
        self.assertEqual(ResearchProgram.from_dict(r.to_dict()).slots_count, config.RESEARCH_SLOTS_MAX)

    def test_old_queue_format(self):
        r = ResearchProgram.from_dict({"pos": [1.0, 2.0], "ready_at": 0.0, "queue": [100.0, 200.0],
                                       "researched": 3})
        self.assertEqual(len(r.queue), 2)
        self.assertEqual(r.researched, 3)
        self.assertEqual(r.slots_count, config.RESEARCH_SLOTS)


class AppRelicsTests(AppWhiteStarTests):
    def test_ship_panel_move_and_bars(self):
        app, ui = self.app, self.app.ui
        ship = app.fleet.ships[0]
        self.click_world(ship.x, ship.y)
        self.assertEqual(app.fleet.selected, ship.id)
        self.assertIn("ship_panel", ui.rects)
        self.click(ui.rects["ship_about"].center)
        self.assertTrue(ui.ship_about)
        self.click(ui.rects["ship_move"].center)
        self.assertEqual(app.ship_moving, ship.id)
        target = next(p for p in app.systems["home"].visible_planets if app.systems["home"].object_id(p) != ship.at)
        self.click_world(target.x, target.y)                           # ЛКМ по точке — приказ
        self.assertIsNone(app.ship_moving)
        self.assertEqual(ship.state, "pending")
        info = app._ship_info()
        self.assertEqual(info["target"], target.name)
        self.settle(config.SHIP_LAUNCH_DELAY + 0.5)
        self.assertEqual(ship.state, "flying")
        info = app._ship_info()
        self.assertGreater(info["flight_left"], 0)
        self.assertGreaterEqual(info["flight_progress"], 0)

    def test_load_relic_and_research(self):
        app, ui = self.app, self.app.ui
        self.build_and_find()
        white = app.systems["white"]
        planet = white.planets[0]
        transport = next(s for s in app.fleet.ships if s.type == "transport")
        battleship = next(s for s in app.fleet.ships if s.type == "battleship")
        app.fleet.teleport(battleship, white, planet)                   # линкор реликвии не возит
        app.go_to("white", instant=True)
        self.settle(0.1)
        self.click_world(planet.x, planet.y)
        self.assertEqual(ui.relics_open, planet.name)
        self.click(ui.rects["relic_0"].center)
        self.assertEqual(app.whitestar.loading, [])
        app.fleet.teleport(transport, white, planet)
        self.settle(0.1)
        self.click(ui.rects["relic_1"].center)
        self.assertEqual(len(app.whitestar.loading), 1)
        self.assertNotIn("relic_1", ui.rects)                           # грузится — со шкалой
        self.clock.t += config.RELIC_LOAD_TIME
        self.settle(0.1)
        self.assertEqual(transport.relics, 1)
        self.assertEqual(len(planet.relics), config.WHITE_RELICS_PER_PLANET - 1)
        # второй реликвии транспорт не возьмёт
        self.click(ui.rects["relic_0"].center)
        self.assertEqual(app.whitestar.loading, [])
        # сохранение: увезённая реликвия не возвращается, груз на месте
        app.save_game()
        app2 = self.make_app(load=True)
        p2 = next(p for p in app2.systems["white"].planets if p.name == planet.name)
        self.assertEqual(len(p2.relics), config.WHITE_RELICS_PER_PLANET - 1)
        self.assertEqual(app2.fleet.get(transport.id).relics, 1)
        # исследовательская станция: построить, транспорт на орбиту — реликвия выгружается
        app.go_to("home", instant=True)
        self.settle(0.1)
        app.player.currencies["credits"] = 1000
        self.click(ui.rects["stations"].center)
        self.click(ui.rects["build_research_station"].center)
        self.assertEqual(app.placing, "research")
        home = app.systems["home"]
        x, y = find_site(home)
        self.click_world(x, y)
        self.assertIsNotNone(home.get_object("station:research"))
        ws = app.player.scores["WS"]
        app.fleet.teleport(transport, home, home.get_object("station:research"))
        self.settle(0.1)
        self.assertEqual(transport.relics, 1)                           # станция ещё строится
        self.assertEqual(app.player.scores["WS"], ws + config.WS_PER_RELIC)   # вывезена — очки БЗ
        self.settle(0.5)
        self.assertEqual(app.player.scores["WS"], ws + config.WS_PER_RELIC)   # только один раз
        self.clock.t += config.RESEARCH_BUILD_TIME
        self.settle(0.1)
        self.assertEqual(transport.relics, 0)
        self.assertEqual(app.research.slots(self.clock.t)[0]["state"], "researching")
        st = home.get_object("station:research")
        self.click_world(st.x, st.y)
        self.assertTrue(ui.research_open)
        self.clock.t += config.RESEARCH_TIME
        self.settle(0.1)
        self.assertEqual(app.research.researched, 0)                    # ждёт Open
        self.assertIn("rslot_0", ui.rects)
        self.assertNotIn("research_open_btn", ui.rects)
        cr = app.player.currencies["credits"]
        self.click(ui.rects["rslot_0"].center)                          # выбрать изученную
        self.assertIn("research_open_btn", ui.rects)
        self.click(ui.rects["research_open_btn"].center)
        self.assertEqual(app.research.researched, 1)
        self.assertEqual(app.research.queue, [])
        self.assertEqual(app.player.currencies["credits"], cr + config.RESEARCH_REWARD["credits"])
        # докупка места за кристаллы
        app.player.currencies["crystals"] = config.RESEARCH_SLOT_COST
        self.settle(0.1)
        self.click(ui.rects["research_add_slot"].center)
        self.assertEqual(app.research.slots_count, config.RESEARCH_SLOTS + 1)
        self.assertEqual(app.player.currencies["crystals"], 0)

    def test_load_button_binds_relic_window_to_ship(self):
        app, ui = self.app, self.app.ui
        self.build_and_find()
        white = app.systems["white"]
        planet = white.planets[0]
        transport = next(s for s in app.fleet.ships if s.type == "transport")
        battleship = next(s for s in app.fleet.ships if s.type == "battleship")
        app.go_to("white", instant=True)
        app.fleet.teleport(battleship, white, white.get_object("station:home"))
        app.fleet.teleport(transport, white, planet)
        self.settle(0.1)
        app.fleet.selected = battleship.id                            # линкор на вратах: Jump, без Load
        self.settle(0.1)
        self.assertIn("ship_jump", ui.rects)
        self.assertNotIn("ship_load", ui.rects)
        app.fleet.selected = transport.id                             # транспорт у ледяной планеты: Load
        self.settle(0.1)
        self.assertNotIn("ship_jump", ui.rects)
        self.click(ui.rects["ship_load"].center)
        self.assertEqual(ui.relics_open, planet.name)
        self.assertEqual(app.relic_ship, transport.id)
        self.click(ui.rects["relic_2"].center)
        self.assertEqual(app.whitestar.ship_job(transport.id)["index"], 2)

    def test_loading_cancelled_when_transport_leaves(self):
        app = self.app
        self.build_and_find()
        white = app.systems["white"]
        planet, other = white.planets[0], white.planets[1]
        transport = next(s for s in app.fleet.ships if s.type == "transport")
        app.fleet.teleport(transport, white, planet)
        app.go_to("white", instant=True)
        self.settle(0.1)
        app.ui.open_relics(planet.name)
        app._load_relic(0)
        self.assertEqual(len(app.whitestar.loading), 1)
        app.player.currencies["hydrogen"] = 10_000
        app.fleet.order(transport, white, other, app.player)
        app.fleet.launch(transport, white, app.player)
        self.settle(0.1)
        self.assertEqual(app.whitestar.loading, [])
        self.assertEqual(len(planet.relics), config.WHITE_RELICS_PER_PLANET)


del AppWhiteStarTests        # импортированный класс не запускать здесь ещё раз отдельно


if __name__ == "__main__":
    unittest.main()
