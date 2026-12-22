"""Тесты логики без графики: сетка, камера (зум к курсору), генерация системы.

Запуск из папки проекта:  python -m unittest
"""
import math
import random
import unittest

from game import config
from game.camera import Camera
from game.hexgrid import ORIGIN, Hex, HexLayout, hex_ring, hex_spiral
from game.starsystem import generate_star_system, generate_system, generate_white_system


class HexGridTests(unittest.TestCase):
    def test_two_rings_give_19_sectors(self):
        cells = hex_spiral(ORIGIN, 2)
        self.assertEqual(len(cells), 19)
        self.assertEqual(len(set(cells)), 19)
        self.assertEqual(len(hex_ring(ORIGIN, 1)), 6)
        self.assertEqual(len(hex_ring(ORIGIN, 2)), 12)
        self.assertTrue(all(h.distance(ORIGIN) == 2 for h in hex_ring(ORIGIN, 2)))

    def test_world_hex_round_trip(self):
        layout = HexLayout(100)
        rng = random.Random(1)
        for h in hex_spiral(ORIGIN, 4):
            cx, cy = layout.hex_to_world(h)
            self.assertEqual(layout.world_to_hex(cx, cy), h)
            # Любая точка внутри вписанной окружности принадлежит той же клетке.
            for _ in range(20):
                a, d = rng.uniform(0, 2 * math.pi), rng.uniform(0, layout.inner_radius * 0.99)
                self.assertEqual(layout.world_to_hex(cx + d * math.cos(a), cy + d * math.sin(a)), h)

    def test_neighbours_share_an_edge(self):
        layout = HexLayout(100)
        for d in range(6):
            n = ORIGIN.neighbor(d)
            x, y = layout.hex_to_world(n)
            self.assertAlmostEqual(math.hypot(x, y), 2 * layout.inner_radius, places=6)


class CameraTests(unittest.TestCase):
    def make(self):
        return Camera((1280, 800), world_radius=450)

    def run_frames(self, cam, frames=240, dt=1 / 120, check=None):
        for _ in range(frames):
            cam.update(dt)
            if check:
                check()

    def assert_point_stays(self, cam, screen_pos, steps):
        world_before = cam.screen_to_world(*screen_pos)

        def check():
            wx, wy = cam.screen_to_world(*screen_pos)
            self.assertAlmostEqual(wx, world_before[0], places=6)
            self.assertAlmostEqual(wy, world_before[1], places=6)

        cam.zoom_at(screen_pos, steps)
        self.run_frames(cam, check=check)   # проверка на каждом кадре анимации
        self.assertFalse(cam.is_animating)

    def test_zoom_in_keeps_point_under_cursor(self):
        cam = self.make()
        self.assert_point_stays(cam, (900, 250), +4)
        self.assertGreater(cam.relative_zoom, 1.9)

    def test_zoom_out_keeps_point_under_cursor(self):
        cam = self.make()
        cam.zoom_at((640, 400), +6)
        self.run_frames(cam)
        self.assert_point_stays(cam, (500, 450), -2)

    def test_several_notches_mid_animation(self):
        cam = self.make()
        pos = (300, 600)
        world_before = cam.screen_to_world(*pos)
        for _ in range(5):              # быстрые щелчки колёсика подряд
            cam.zoom_at(pos, 1)
            self.run_frames(cam, frames=3)
        self.run_frames(cam)
        wx, wy = cam.screen_to_world(*pos)
        self.assertAlmostEqual(wx, world_before[0], places=6)
        self.assertAlmostEqual(wy, world_before[1], places=6)
        self.assertAlmostEqual(cam.relative_zoom, config.ZOOM_STEP ** 5, places=6)

    def test_zoom_limits(self):
        cam = self.make()
        cam.zoom_at((640, 400), 100)
        self.run_frames(cam, frames=600)
        self.assertAlmostEqual(cam.zoom, cam.max_zoom)
        cam.zoom_at((640, 400), -100)
        self.run_frames(cam, frames=600)
        self.assertAlmostEqual(cam.zoom, cam.min_zoom)

    def test_drag_moves_grabbed_point_with_cursor(self):
        cam = self.make()
        cam.zoom_at((640, 400), 3)
        self.run_frames(cam)
        grabbed = cam.screen_to_world(600, 400)
        cam.begin_drag((600, 400))
        cam.drag_to((700, 450))
        cam.end_drag()
        wx, wy = cam.screen_to_world(700, 450)
        self.assertAlmostEqual(wx, grabbed[0], places=6)
        self.assertAlmostEqual(wy, grabbed[1], places=6)

    def test_camera_cannot_leave_system(self):
        cam = self.make()
        cam.begin_drag((640, 400))
        cam.drag_to((-50000, -50000))
        self.assertLessEqual(math.hypot(cam.center_x, cam.center_y), cam.world_radius + 1e-6)
        # Сразу реагирует на движение обратно — без «мёртвой зоны».
        before = (cam.center_x, cam.center_y)
        cam.drag_to((-49990, -50000))
        self.assertNotEqual(before, (cam.center_x, cam.center_y))

    def test_show_all_returns_to_fit(self):
        cam = self.make()
        cam.zoom_at((100, 100), 5)
        self.run_frames(cam)
        cam.show_all()
        self.run_frames(cam, frames=600)
        self.assertAlmostEqual(cam.relative_zoom, 1.0)
        self.assertAlmostEqual(cam.center_x, 0.0)
        self.assertAlmostEqual(cam.center_y, 0.0)


class StarSystemTests(unittest.TestCase):
    def test_generation_rules_hold_for_many_seeds(self):
        for seed in range(1, 300):
            system = generate_system(seed)
            rings = config.GRID_RINGS
            self.assertEqual(len(system.sectors), 1 + 3 * rings * (rings + 1))
            self.assertEqual(len(system.planets), config.PLANET_COUNT)
            self.assertEqual(system.sectors[ORIGIN].planets, [])        # в центре только звезда
            layout = system.layout
            for sector in system.sectors.values():
                if sector.explored and sector.ring == 1:   # стартовый сектор или сектор сканеров
                    self.assertIn(len(sector.planets), (0, len(config.START_SECTOR_KINDS)))
                else:
                    self.assertLessEqual(len(sector.planets), config.MAX_PLANETS_PER_SECTOR)
                cx, cy = layout.hex_to_world(sector.hex)
                for p in sector.planets:
                    self.assertEqual(p.sector, sector.hex)
                    self.assertLessEqual(math.hypot(p.x - cx, p.y - cy) + p.radius,
                                         layout.inner_radius + 1e-6)     # целиком внутри сектора
                    for q in sector.planets:
                        if q is not p:
                            self.assertGreater(math.hypot(p.x - q.x, p.y - q.y), p.radius + q.radius)
            self.assertEqual(len({p.name for p in system.planets}), config.PLANET_COUNT)

    def test_home_planets_always_the_same_set(self):
        for seed in range(1, 300):
            system = generate_system(seed)
            self.assertEqual(sorted(p.kind.name for p in system.planets), sorted(config.HOME_PLANETS))

    def test_start_sectors(self):
        for seed in range(1, 300):
            system = generate_system(seed)
            explored = [s for s in system.sectors.values() if s.explored]
            self.assertEqual(len(explored), 2)                      # звезда + стартовый сектор
            self.assertTrue(system.sectors[ORIGIN].explored)
            start = next(s for s in explored if s.hex != ORIGIN)
            self.assertEqual(start.ring, 1)
            self.assertEqual(sorted(p.kind.name for p in start.planets),
                             sorted(config.START_SECTOR_KINDS))
            self.assertEqual(system.visible_planets, [p for p in system.planets if p.sector == start.hex])
            hidden = next(p for p in system.planets if p.sector != start.hex)
            self.assertIsNone(system.planet_at(hidden.x, hidden.y))   # в тумане планету «не видно»

    def test_scanners_in_second_sector(self):
        for seed in range(1, 300):
            system = generate_system(seed)
            sts = system.stations
            self.assertEqual([st.target for st in sts], [k for k in config.STAR_TYPES if k != "white"])
            self.assertEqual(len({st.sector for st in sts}), 1)
            sector = system.sectors[sts[0].sector]
            self.assertFalse(sector.explored)                       # пока скрыт
            self.assertEqual(sector.ring, 1)
            start = next(s for s in system.sectors.values() if s.explored and s.ring == 1)
            self.assertEqual(sector.hex.distance(start.hex), 1)     # рядом со стартовым
            self.assertEqual(sector.planets, [])
            sector.explored = True                                  # откроем — станции доступны
            cx, cy = system.layout.hex_to_world(sector.hex)
            for st in sts:
                self.assertLessEqual(math.hypot(st.x - cx, st.y - cy) + st.radius,
                                     system.layout.inner_radius)   # целиком внутри сектора
                self.assertIs(system.station_at(st.x, st.y), st)
                for other in sts:
                    if other is not st:
                        self.assertGreater(math.hypot(st.x - other.x, st.y - other.y), 2 * st.radius)

    def test_asteroids(self):
        for seed in range(1, 120):
            for sys_ in (generate_system(seed), generate_white_system(seed, 1 + seed % 10)):
                per = {}
                for a in sys_.asteroids:
                    per[a.sector] = per.get(a.sector, 0) + 1
                    cx, cy = sys_.layout.hex_to_world(a.sector)
                    self.assertLessEqual(math.hypot(a.x - cx, a.y - cy) + a.radius, sys_.layout.inner_radius)
                    for p in sys_.sectors[a.sector].planets:
                        self.assertGreater(math.hypot(a.x - p.x, a.y - p.y), a.radius + p.radius)
                    self.assertIs(sys_.get_object(f"ast:{a.index}"), a)
                lo, hi = config.ASTEROIDS_PER_SECTOR
                self.assertTrue(all(n <= hi for n in per.values()))
                self.assertGreaterEqual(sum(per.values()), (len(sys_.sectors) - 1) * lo * 0.9)
                self.assertNotIn(ORIGIN, per)                    # в секторе звезды водорода нет
        self.assertEqual(generate_star_system("blue", 3).asteroids, [])   # только ЖЗ и БЗ

    def test_object_ids_round_trip(self):
        s = generate_system(11)
        for obj in s.planets + s.stations + s.asteroids:
            self.assertIs(s.get_object(s.object_id(obj)), obj)
        self.assertIsNone(s.get_object("planet:999"))
        self.assertIsNone(s.get_object("junk"))

    def test_star_type_systems(self):
        for kind, spec in config.STAR_TYPES.items():
            for seed in range(1, 120):
                sys_ = generate_star_system(kind, seed)
                rings = spec["rings"]
                self.assertEqual(sys_.kind, kind)
                self.assertEqual(sys_.stations, [])
                self.assertEqual(len(sys_.sectors), 1 + 3 * rings * (rings + 1))
                self.assertTrue(all(s.explored for s in sys_.sectors.values()))
                self.assertEqual(len(sys_.planets), spec["planets"])
                self.assertTrue(all(p.kind.name in spec["planet_kinds"] for p in sys_.planets))
                self.assertEqual(len({p.sector for p in sys_.planets}), len(sys_.planets))
                self.assertNotIn(ORIGIN, {p.sector for p in sys_.planets})
                self.assertEqual(sys_.star.color, spec["color"])

    def test_same_seed_same_system(self):
        a, b = generate_system(42), generate_system(42)
        self.assertEqual(a.name, b.name)
        self.assertEqual([(p.name, p.x, p.y) for p in a.planets], [(p.name, p.x, p.y) for p in b.planets])

    def test_lookup_helpers(self):
        system = generate_system(7)
        p = system.visible_planets[0]
        self.assertIs(system.planet_at(p.x, p.y), p)
        self.assertEqual(system.sector_at(p.x, p.y).hex, p.sector)
        self.assertIsNone(system.sector_at(10_000, 0))


if __name__ == "__main__":
    unittest.main()
