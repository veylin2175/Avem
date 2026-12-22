"""Тесты скинов: менеджер и компиляция шейдеров (если доступен OpenGL без окна)."""
import unittest

from game import config

from game.skins import SKINS, SkinManager
from game.skins.classic import ClassicSkin


class SkinManagerTests(unittest.TestCase):
    def test_software_mode_hides_gpu_skins(self):
        mgr = SkinManager(gpu=False, default_key="nebula")
        self.assertTrue(all(not s.needs_gpu for s in mgr.skins))
        self.assertIsInstance(mgr.current, ClassicSkin)   # «туманность» недоступна → классика

    def test_cycle_and_default(self):
        mgr = SkinManager(gpu=True, default_key="classic")
        self.assertEqual(mgr.current.key, "classic")
        seen = {mgr.next().key for _ in range(len(mgr.skins))}
        self.assertEqual(seen, {cls.key for cls in SKINS})

    def test_keys_unique(self):
        keys = [cls.key for cls in SKINS]
        self.assertEqual(len(keys), len(set(keys)))


class ShaderCompileTests(unittest.TestCase):
    """Компилирует все шейдеры на OpenGL-контексте без окна. Пропускается, если его нет."""

    @classmethod
    def setUpClass(cls):
        try:
            import moderngl
            try:
                cls.ctx = moderngl.create_standalone_context(require=330, backend="egl")
            except Exception:
                cls.ctx = moderngl.create_standalone_context(require=330)
        except Exception as e:
            raise unittest.SkipTest(f"нет OpenGL без окна: {e}")

    def test_core_and_skin_shaders_compile(self):
        from game import gpu
        from game.skins.nebula import FRAGMENT_SHADER, STATION_SHADER
        for fs in (gpu._STARFIELD_FS, gpu._OVERLAY_FS, FRAGMENT_SHADER, STATION_SHADER):
            prog = self.ctx.program(vertex_shader=gpu._FULLSCREEN_VS, fragment_shader=fs)
            prog.release()


if __name__ == "__main__":
    unittest.main()


class BlackHoleShaderTests(ShaderCompileTests):
    def test_black_hole_shaders_compile(self):
        from game import blackhole as bh
        for fs in (bh.SCENE_FS, bh.ICON_FS, bh.DOWN_FS, bh.UP_FS, bh.FINAL_FS):
            self.ctx.program(vertex_shader=bh._VS, fragment_shader=fs)

    def test_no_reserved_glsl_names(self):
        """noise1..noise4 — встроенные имена GLSL: на некоторых драйверах (NVIDIA) их
        объявление ломает компиляцию, даже если Mesa это пропускает."""
        import re
        from game import blackhole as bh, planets_gl, supernova
        from game.skins import nebula
        texts = [bh.SCENE_FS, bh.ICON_FS, nebula.FRAGMENT_SHADER, nebula.STATION_SHADER, supernova.SUPERNOVA_FS,
                 planets_gl.VS, planets_gl.FS]
        for t in texts:
            self.assertIsNone(re.search(r"\bnoise[1-4]\s*\(", t))


class PlanetItemsTests(unittest.TestCase):
    """Планеты на видеокарте: у каждого вида игры есть вид шейдера; экземпляры собираются без GL."""

    def test_every_kind_has_shader_type(self):
        from game import planets_gl
        from game.starsystem import PLANET_KINDS
        for k in PLANET_KINDS:
            self.assertIn(k.name, planets_gl.KIND_TO_TYPE)

    def test_items_only_visible_and_rings_on_gas(self):
        from types import SimpleNamespace
        from game import planets_gl
        from game.starsystem import generate_system
        system = generate_system(466564)
        for s in system.sectors.values():
            s.explored = True
        half = system.radius * 1.1
        cam = SimpleNamespace(zoom=500 / half, world_to_screen=lambda x, y: (500 + x * 500 / half, 500 + y * 500 / half))
        items = planets_gl.system_items(system, cam, (1000, 1000), 3.0)
        planets = [it for it in items if it[4] != planets_gl.ASTEROID]
        self.assertEqual(len(planets), len(system.planets))
        for it in planets:
            if it[4] == planets_gl.GAS:
                self.assertGreater(it[7], 0.0)                  # кольца — у всех газовых
        again = planets_gl.system_items(system, cam, (1000, 1000), 3.0)
        self.assertEqual(items, again)                          # зерно стабильно


class WhiteLevelLookTests(unittest.TestCase):
    def test_grows_with_level(self):
        from game.skins.nebula import white_look, white_style
        from game import supernova
        from game.starsystem import generate_white_system
        prev = None
        for level in range(1, 8):                                          # 1–7: светлая ветка растёт
            st = white_style(level)
            key = (st["corona_k"], st["halo2"][2], st["sparkle"], st["iris"])
            if prev is not None:
                self.assertTrue(all(a >= b for a, b in zip(key, prev)))
            prev = key
            self.assertEqual((st["dread"], st["maw"]), (0.0, 0.0))
            self.assertGreaterEqual(st["halo2"][1], 1.0)                    # сияние размытое, не кольцо
        for level in (8, 9):                                               # 8–9: середина с грозной
            st = white_style(level)
            self.assertGreater(st["dread"], 0.0)
            self.assertLess(st["iris"], white_style(7)["iris"] + 0.2)
            self.assertEqual(st["maw"], 0.0)
        peak, boost, size = white_look(10)                                 # 10 — свой, уникальный вид
        self.assertEqual((peak["maw"], peak["dread"], peak["prom"]), (1.0, 1.0, 1.0))   # «Пожиратель»
        self.assertGreater(size, white_look(9)[2])                        # туманность шире
        self.assertEqual(supernova.power_for(generate_white_system(3, 1)), 0.0)
        self.assertEqual(supernova.power_for(generate_white_system(3, 9)), 1.0)
        self.assertFalse(supernova.hyper_for(generate_white_system(3, 9)))
        self.assertTrue(supernova.hyper_for(generate_white_system(3, 10)))
        self.assertEqual(supernova.menace_for(generate_white_system(3, 7)), 0.0)
        self.assertGreater(supernova.menace_for(generate_white_system(3, 8)), 0.0)
        self.assertEqual(supernova.pre_time(generate_white_system(3, 10)), 10.0)   # бьётся за 10 с до взрыва


class WhiteSystemLookTests(unittest.TestCase):
    def test_white_planets_identical_relics_and_plain_asteroids(self):
        from types import SimpleNamespace
        from game import planets_gl
        from game.starsystem import generate_white_system
        red = generate_white_system(12345, 3)
        cam = SimpleNamespace(zoom=1.0, world_to_screen=lambda x, y: (500 + x * 0.5, 500 + y * 0.5))
        items = planets_gl.system_items(red, cam, (1000, 1000), 2.0)
        relics = [it for it in items if it[4] == planets_gl.RELIC]
        self.assertEqual(len(relics), len(red.planets) * config.WHITE_RELICS_PER_PLANET)   # по 3 у планеты
        planets = [it for it in items if it[4] == planets_gl.ICE_CRUMBLE]
        self.assertEqual(len(planets), len(red.planets))
        self.assertEqual(planets[0][5], planets[1][5])          # одинаковое зерно — одинаковый вид
        self.assertEqual(planets[0][2], planets[1][2])          # и размер
        rocks = {it[4] for it in items if it[4] in (planets_gl.ASTEROID, planets_gl.ROCK)}
        self.assertEqual(rocks, {planets_gl.ROCK})              # без водорода
