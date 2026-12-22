"""Флот: орбиты, приказы, отсчёт, полёт, водород, сохранение."""
import math
import unittest

from game import config
from game.fleet import FLYING, ORBIT, PENDING, Fleet, heading
from game.player import Player
from game.starsystem import generate_star_system, generate_system


def run(fleet, systems, player, seconds, dt=1 / 30):
    for _ in range(int(seconds / dt)):
        fleet.update(dt, systems, player)


class FleetTests(unittest.TestCase):
    def setUp(self):
        self.home = generate_system(466564)
        self.systems = {"home": self.home, "blue": generate_star_system("blue", 5)}
        self.player = Player()
        self.fleet = Fleet.starting(self.home)
        self.bs, self.tr = self.fleet.ships

    def test_start_fleet_in_orbit_row(self):
        self.assertEqual([s.type for s in self.fleet.ships], ["battleship", "transport"])
        self.assertEqual(self.bs.at, self.tr.at)
        planet = self.home.get_object(self.bs.at)
        self.assertTrue(self.home.is_visible(planet))
        cx, cy = self.home.orbit_point(planet)
        self.assertGreater(cy, planet.y + planet.radius)                    # ниже планеты
        self.assertAlmostEqual((self.bs.x + self.tr.x) / 2, cx)            # центр ряда — точка орбиты
        self.assertAlmostEqual(self.bs.y, cy)
        self.assertAlmostEqual(self.tr.x - self.bs.x, config.SHIP_SPACING)
        self.assertEqual(self.bs.angle, config.SHIP_IDLE_ANGLE)

    def other_target(self):
        here = self.home.get_object(self.bs.at)
        return next(a for a in self.home.visible_asteroids if a is not here)

    def test_countdown_then_flight_and_hydrogen(self):
        target = self.other_target()
        cost = self.fleet.trip_cost(self.home, self.bs, self.home.object_id(target))
        self.assertEqual(self.fleet.order(self.bs, self.home, target, self.player), "pending")
        run(self.fleet, self.systems, self.player, config.SHIP_LAUNCH_DELAY - 0.5)
        self.assertEqual(self.bs.state, PENDING)
        self.assertEqual(self.player.currencies["hydrogen"], 1000)
        run(self.fleet, self.systems, self.player, 1.0)
        self.assertEqual(self.bs.state, FLYING)
        self.assertEqual(self.player.currencies["hydrogen"], 1000 - cost)
        self.assertAlmostEqual(self.tr.x, self.tr.x)               # оставшийся встаёт в центр
        run(self.fleet, self.systems, self.player, 2.0)
        cx, cy = self.home.orbit_point(self.home.get_object(self.tr.at))
        self.assertAlmostEqual(self.tr.x, cx, delta=0.5)
        run(self.fleet, self.systems, self.player, 60)
        self.assertEqual(self.bs.state, ORBIT)
        self.assertEqual(self.bs.at, self.home.object_id(target))
        self.assertAlmostEqual(self.bs.angle, config.SHIP_IDLE_ANGLE, delta=0.01)
        tx, ty = self.home.orbit_point(target)
        self.assertAlmostEqual(self.bs.x, tx, delta=0.5)
        self.assertAlmostEqual(self.bs.y, ty, delta=0.5)

    def test_second_click_launches_now_and_cancel(self):
        t = self.other_target()
        self.fleet.order(self.bs, self.home, t, self.player)
        self.assertEqual(self.fleet.order(self.bs, self.home, t, self.player), "launched")
        self.assertEqual(self.bs.state, FLYING)
        self.assertEqual(self.fleet.order(self.bs, self.home, t, self.player), "invalid")
        here = self.home.get_object(self.tr.at)
        self.fleet.order(self.tr, self.home, t, self.player)
        self.assertEqual(self.fleet.order(self.tr, self.home, here, self.player), "cancelled")
        self.assertEqual(self.tr.state, ORBIT)
        run(self.fleet, self.systems, self.player, 15)
        self.assertEqual(self.tr.state, ORBIT)                    # отменённый не улетел

    def test_waypoints_chain(self):
        a, b, c = self.home.visible_asteroids[:3]
        ids = [self.home.object_id(o) for o in (a, b, c)]
        self.assertEqual(self.fleet.order(self.bs, self.home, a, self.player), "pending")
        self.assertEqual(self.fleet.order(self.bs, self.home, b, self.player), "queued")
        self.assertEqual(self.bs.route, ids[:2])
        self.assertEqual(self.fleet.order(self.bs, self.home, b, self.player), "launched")  # ПКМ по последней
        self.assertEqual(self.fleet.order(self.bs, self.home, c, self.player), "queued")    # и в полёте
        self.assertEqual(self.bs.route, ids)
        h0 = self.player.currencies["hydrogen"]
        unpaid = self.fleet.route_cost(self.home, self.bs)
        run(self.fleet, self.systems, self.player, 120)
        self.assertEqual(self.bs.state, ORBIT)
        self.assertEqual(self.bs.at, ids[2])
        self.assertEqual(self.bs.route, [])
        self.assertEqual(self.player.currencies["hydrogen"], h0 - unpaid)

    def test_truncate_and_cancel(self):
        a, b, c = self.home.visible_asteroids[:3]
        here = self.home.get_object(self.bs.at)
        for o in (a, b, c):
            self.fleet.order(self.bs, self.home, o, self.player)
        self.assertEqual(self.fleet.order(self.bs, self.home, a, self.player), "truncated")
        self.assertEqual(self.bs.route, [self.home.object_id(a)])
        self.assertEqual(self.bs.state, PENDING)
        self.fleet.order(self.bs, self.home, b, self.player)
        self.assertEqual(self.fleet.order(self.bs, self.home, here, self.player), "cancelled")
        self.assertEqual((self.bs.state, self.bs.route), (ORBIT, []))

    def test_waypoint_needs_fuel_for_whole_route(self):
        a, b = self.home.visible_asteroids[:2]
        self.fleet.order(self.bs, self.home, a, self.player)
        self.player.currencies["hydrogen"] = self.fleet.route_cost(self.home, self.bs)
        self.assertEqual(self.fleet.order(self.bs, self.home, b, self.player), "no_fuel")
        self.assertEqual(len(self.bs.route), 1)

    def test_rate_from_config(self):
        rate = config.HYDROGEN_PER_UNIT["home"]
        self.assertEqual(Fleet.cost(self.home, (0, 0), (100, 0)), math.ceil(100 * rate))

    def test_no_fuel(self):
        self.player.currencies["hydrogen"] = 1
        self.assertEqual(self.fleet.order(self.bs, self.home, self.other_target(), self.player), "no_fuel")
        self.assertEqual(self.bs.state, ORBIT)

    def test_fuel_spent_meanwhile_cancels_launch(self):
        t = self.other_target()
        self.fleet.order(self.bs, self.home, t, self.player)
        self.player.currencies["hydrogen"] = 0
        failed = []
        for _ in range(400):
            failed += self.fleet.update(1 / 30, self.systems, self.player)
        self.assertEqual(failed, [self.bs])
        self.assertEqual(self.bs.state, ORBIT)

    def test_heading_and_hit_test(self):
        self.assertAlmostEqual(heading(0, -1), 0)       # вверх
        self.assertAlmostEqual(heading(1, 0), 90)       # вправо
        self.assertAlmostEqual(heading(0, 1), 180)      # вниз
        self.fleet.sizes = {"battleship": (12.5, 25.0), "transport": (8.3, 16.6)}
        self.assertIs(self.fleet.ship_at("home", self.bs.x, self.bs.y), self.bs)
        self.assertIsNone(self.fleet.ship_at("home", self.bs.x + 100, self.bs.y))

    def test_save_round_trip_mid_flight(self):
        t = self.other_target()
        self.fleet.order(self.bs, self.home, t, self.player)
        self.fleet.order(self.bs, self.home, t, self.player)
        run(self.fleet, self.systems, self.player, 0.5)
        self.fleet.order(self.tr, self.home, t, self.player)
        self.fleet.selected = self.tr.id
        f2 = Fleet.from_dict(self.fleet.to_dict())
        self.assertEqual([s.to_dict() for s in f2.ships], [s.to_dict() for s in self.fleet.ships])
        self.assertEqual(f2.selected, self.tr.id)
        run(f2, self.systems, self.player, 60)
        self.assertTrue(all(s.state == ORBIT and s.at == self.home.object_id(t) for s in f2.ships))


if __name__ == "__main__":
    unittest.main()
