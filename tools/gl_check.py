"""Диагностика OpenGL: проверяет по шагам, что работает, и печатает подробные ошибки.

Запуск из папки проекта:  py -3.12 tools\\gl_check.py
"""
import os
import platform
import sys
import traceback

results = []
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def step(name, fn):
    print(f"\n=== {name}")
    try:
        out = fn()
        if out is not None:
            print(out)
        print("OK")
        results.append((name, True))
        return out
    except Exception:
        traceback.print_exc()
        results.append((name, False))
        return None


def versions():
    import pygame, numpy, moderngl
    try:
        import glcontext
        glc = getattr(glcontext, "__version__", "?")
    except Exception as e:
        glc = f"нет ({e})"
    return (f"Python {sys.version}\n{platform.platform()} ({platform.machine()})\n"
            f"pygame {pygame.version.ver}, SDL {pygame.get_sdl_version()}\n"
            f"numpy {numpy.__version__}, moderngl {moderngl.__version__}, glcontext {glc}")


step("1. версии", versions)

import pygame
pygame.display.init()

ATTRS = dict()


def gl_attrs():
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    return f"OPENGL={pygame.OPENGL:#x} DOUBLEBUF={pygame.DOUBLEBUF:#x} FULLSCREEN={pygame.FULLSCREEN:#x} RESIZABLE={pygame.RESIZABLE:#x}"


step("2. атрибуты OpenGL", gl_attrs)
step("3. окно OpenGL (без vsync)", lambda: pygame.display.set_mode((640, 400), pygame.OPENGL | pygame.DOUBLEBUF) and None)
step("4. окно OpenGL + RESIZABLE + vsync",
     lambda: pygame.display.set_mode((640, 400), pygame.OPENGL | pygame.DOUBLEBUF | pygame.RESIZABLE, vsync=1) and None)

import moderngl
ctx = step("5. moderngl.create_context()", lambda: moderngl.create_context())
if ctx is None:
    ctx = step("5b. moderngl.create_context(require=330)", lambda: moderngl.create_context(require=330))
if ctx is not None:
    step("6. информация о видеокарте",
         lambda: f"{ctx.info['GL_VENDOR']} | {ctx.info['GL_RENDERER']} | {ctx.info['GL_VERSION']} | code {ctx.version_code}")
    step("7. компиляция шейдеров", lambda: [
        ctx.program(vertex_shader=__import__("game.gpu", fromlist=["x"])._FULLSCREEN_VS, fragment_shader=fs).release()
        for fs in (__import__("game.gpu", fromlist=["x"])._STARFIELD_FS,
                   __import__("game.gpu", fromlist=["x"])._OVERLAY_FS,
                   __import__("game.skins.nebula", fromlist=["x"]).FRAGMENT_SHADER)] and None)

    def textures():
        import numpy as np
        t1 = ctx.texture((512, 512), 1, np.zeros((512, 512), "f4").tobytes(), dtype="f4")
        t2 = ctx.texture((640, 400), 4)
        t1.release(); t2.release()
    step("8. текстуры", textures)

step("9. окно на весь экран (OpenGL)",
     lambda: pygame.display.set_mode((0, 0), pygame.OPENGL | pygame.DOUBLEBUF | pygame.FULLSCREEN) and None)


def full_game_display():
    from game import gpu
    from game.skins import SkinManager
    d = gpu.GPUDisplay()
    size = d.open((1280, 800), False)
    SkinManager(gpu=True, default_key="nebula").init_gl(d)
    return f"окно игры {size}"


sys.path.insert(0, ".")
step("10. окно игры целиком (как в main.py, в окне)", full_game_display)

pygame.quit()
print("\n=== ИТОГ")
for name, ok in results:
    print(("  OK   " if ok else "  FAIL ") + name)
