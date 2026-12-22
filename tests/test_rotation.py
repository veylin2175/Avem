"""Вращение поясов секторов: позиции, поиск сектора, станции, полёт к движущейся цели."""
import math
import dataclasses
import unittest
from unittest import mock

from game import config
from game.fleet import FLYING, ORBIT, Fleet
from game.player import Player
from game.whitestar import WhiteStarProgram
from game.starsystem import generate_star_system, generate_system
from tests.test_whitestar import find_site

# В игре сектора статичны; механизм вращения проверяем с включёнными периодами.
ROTATION = {"home": (50.0, 40.0, 30.0), "white": (50.0, 40.0, 30.0, 20.0, 10.0)}


class StaticSectorTests(unittest.TestCase):
    def test_sectors_do_not_move(self):
        h = generate_system(466564)
        self.assertFalse(h.rotates)
        before = [(p.x, p.y) for p in h.planets]
        h.set_time(1000.0)
        self.assertEqual([(p.x, p.y) for p in h.planets], before)

    def test_labels_by_columns(self):
        h = generate_system(466564)
        columns = {}
        for sec in sorted(h.sectors.values(), key=lambda c: h.layout.hex_to_world(c.hex)):
            columns.setdefault(sec.label[0], []).append(sec.label)
        self.assertEqual({k: len(v) for k, v in columns.items()},
                         dict(zip("ABCDEFG", (4, 5, 6, 7, 6, 5, 4))))
        for name, labels in columns.items():          # номера идут сверху вниз
            self.assertEqual(labels, [f"{name}{i}" for i in range(1, len(labels) + 1)])
        self.assertEqual(next(sec.label for sec in h.sectors.values() if sec.ring == 0), "D4")


class RotationTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(config.SECTOR_ROTATION, ROTATION)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.home = generate_system(466564)

    def test_objects_rotate_with_their_ring(self):
        h = self.home
        p = h.planets[0]
        ring = h.sectors[p.sector].ring
        r0, (x0, y0) = math.hypot(p.x, p.y), (p.x, p.y)
        period = config.SECTOR_ROTATION["home"][ring - 1]
        h.set_time(period)                                     # один период — одно гнездо
        self.assertAlmostEqual(math.hypot(p.x, p.y), r0, places=6)   # по кругу вокруг звезды
        a = math.atan2(p.y, p.x) - math.atan2(y0, x0)
        self.assertAlmostEqual((a + math.pi) % (2 * math.pi) - math.pi, 2 * math.pi / (6 * ring), places=6)
        self.assertIs(h.sector_at(p.x, p.y), h.sectors[p.sector])   # сектор едет вместе с планетой
        self.assertAlmostEqual(h.to_base(p.x, p.y)[0], x0, places=6)
        h.set_time(0.0)
        self.assertAlmostEqual(p.x, x0, places=6)

    def test_clockwise_and_inner_rings_faster(self):
        h = self.home
        self.assertGreater(h.ring_angle(1, 10.0), h.ring_angle(2, 10.0))
        self.assertEqual(h.ring_angle(0, 10.0), 0.0)
        q = generate_star_system("purple", 3)
        self.assertNotIn("purple", config.SECTOR_ROTATION)
        self.assertFalse(q.rotates)
        q.planets.append(dataclasses.replace(h.planets[0], sector=next(iter(q.sectors))))
        x, y = q.planets[0].x, q.planets[0].y
        q.set_time(100.0)                                      # не в списке — не вращается
        self.assertEqual((q.planets[0].x, q.planets[0].y), (x, y))

    def test_scanner_rides_its_ring(self):
        h = self.home
        h.set_time(17.0)
        prog, player = WhiteStarProgram(), Player()
        x, y = find_site(h)
        sec = h.sector_at(x, y)
        self.assertTrue(prog.place_scanner(h, x, y, player, 17.0))
        st = h.get_object("station:white")
        self.assertAlmostEqual(st.x, x, places=5)              # стоит там, где поставили
        self.assertIs(h.sectors[st.sector], sec)
        h.set_time(40.0)
        self.assertIs(h.sector_at(st.x, st.y), sec)            # и едет вместе с сектором
        p2 = WhiteStarProgram.from_dict(prog.to_dict())
        h2 = generate_system(466564)
        p2.attach(h2, 50.0)
        h2.set_time(40.0)
        st2 = h2.get_object("station:white")
        self.assertAlmostEqual((st2.x, st2.y)[0], st.x, places=5)   # после загрузки — то же место

    def test_ship_homes_in_on_moving_target(self):
        h = self.home
        fleet, player = Fleet.starting(h), Player()
        bs = fleet.ships[0]
        far = next(sec for sec in h.sectors.values() if sec.ring == 2)      # другой пояс — едет иначе
        far.explored = True
        target = next(a for a in h.visible_asteroids if a.sector == far.hex)
        fleet.order(bs, h, target, player)
        fleet.order(bs, h, target, player)
        self.assertEqual(bs.state, FLYING)
        t = 0.0
        for _ in range(60 * 60):
            t += 1 / 60
            h.set_time(t)
            fleet.update(1 / 60, {"home": h}, player)
            if bs.state == ORBIT:
                break
        self.assertEqual((bs.state, bs.at), (ORBIT, h.object_id(target)))
        tx, ty = h.orbit_point(target)
        self.assertLess(math.hypot(bs.x - tx, bs.y - ty), 20)


if __name__ == "__main__":
    unittest.main()


@mock.patch.dict(config.SECTOR_ROTATION, ROTATION)
class RingClearanceTests(unittest.TestCase):
    """Объекты соседних поясов на разных «дорожках» — при вращении никогда не наложатся."""

    def test_no_overlap_between_rings(self):
        import math
        from game import config
        from game.starsystem import clearance, generate_system
        for seed in range(1, 120):
            s = generate_system(seed)
            objs = [(math.hypot(p.x, p.y), clearance(p.kind, p.radius), s.sectors[p.sector].ring)
                    for p in s.planets]
            objs += [(math.hypot(a.x, a.y), a.radius, s.sectors[a.sector].ring) for a in s.asteroids]
            planets = objs[:len(s.planets)]
            for d1, e1, k1 in planets:
                for d2, e2, k2 in objs:
                    if k1 != k2:
                        self.assertGreaterEqual(abs(d1 - d2), e1 + e2 + config.RING_GAP - 1e-6,
                                                f"seed {seed}: пояса {k1} и {k2} наезжают")
