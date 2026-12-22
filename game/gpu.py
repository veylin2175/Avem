"""Вывод на экран через видеокарту (OpenGL, библиотека moderngl).

Кадр собирается из слоёв:
  1. фон: цвет космоса + звёзды с параллаксом (шейдер);
  2. скин: туманность, звезда и т.п. (шейдер скина, см. game/skins);
  3. интерфейсный слой: всё, что рисует pygame (сектора, «туман», планеты, сетка...).

Интерфейсный слой рисуется дважды — на чёрном и на белом фоне. По разнице двух
картинок видеокарта точно восстанавливает прозрачность каждого пикселя:
    чёрный фон: K = C·a,   белый фон: W = C·a + (1 − a)   ⇒   итог = K + фон·(W − K)
Так сглаженные края, полупрозрачное свечение и т.п. ложатся на туманность без
тёмной каймы — независимо от того, как именно pygame смешивает пиксели.

Если OpenGL недоступен, App работает в обычном программном режиме (см. app.py).
"""
from __future__ import annotations

import sys
import warnings

import pygame

from . import config

try:
    import moderngl
except ImportError:  # библиотека не установлена — будет программный режим
    moderngl = None

_FULLSCREEN_VS = """
#version 330
in vec2 in_pos;
void main() { gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

_STARFIELD_FS = """
#version 330
uniform sampler2D layer0;
uniform sampler2D layer1;
uniform sampler2D layer2;
uniform vec2 off0;
uniform vec2 off1;
uniform vec2 off2;
uniform vec2 res;
uniform float tile;
out vec4 frag;
vec3 at(sampler2D t, vec2 px, vec2 off) {
    return texture(t, mod(px - off, tile) / tile).rgb;
}
void main() {
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
    vec3 c = at(layer0, px, off0) + at(layer1, px, off1) + at(layer2, px, off2);
    frag = vec4(c, 1.0);
}
"""

# Проход 1: фон *= (W − K)   (смешивание ZERO, SRC_COLOR)
# Проход 2: фон += K         (смешивание ONE, ONE)
_OVERLAY_FS = """
#version 330
uniform sampler2D black_tex;
uniform sampler2D white_tex;
uniform vec2 res;
uniform int pass_id;
uniform bool bgra;
out vec4 frag;
vec3 fetch(sampler2D t, vec2 uv) {
    vec4 c = texture(t, uv);
    return bgra ? c.bgr : c.rgb;
}
void main() {
    vec2 uv = vec2(gl_FragCoord.x / res.x, 1.0 - gl_FragCoord.y / res.y);
    vec3 k = fetch(black_tex, uv);
    if (pass_id == 0) {
        vec3 w = fetch(white_tex, uv);
        frag = vec4(clamp(w - k, 0.0, 1.0), 1.0);
    } else {
        frag = vec4(k, 1.0);
    }
}
"""


def available() -> bool:
    if not config.USE_GPU:
        return False
    if moderngl is None:
        print("[gpu] moderngl не установлен — программный режим (pip install -r requirements.txt)")
        return False
    if sys.maxsize <= 2 ** 32:
        # moderngl не работает в 32-битном Python (ошибка «int too large to convert to C unsigned long»)
        print("[gpu] Запущен 32-битный Python — OpenGL недоступен, программный режим. "
              "Используйте 64-битный Python (папка Python312, а не Python312-32).")
        return False
    return True


class GPUDisplay:
    """Окно с OpenGL. Бросает исключение, если OpenGL создать не удалось."""

    def __init__(self) -> None:
        if moderngl is None:
            raise RuntimeError("moderngl не установлен")
        self.ctx = None
        self.size = (0, 0)
        self._resources: list = []
        self._skins_with_gl: list = []

    # --- окно -----------------------------------------------------------------------
    def open(self, size, fullscreen: bool) -> tuple[int, int]:
        """Создаёт (или пересоздаёт) окно и все ресурсы видеокарты. Возвращает размер."""
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
        flags = pygame.OPENGL | pygame.DOUBLEBUF
        if fullscreen:
            flags |= pygame.FULLSCREEN
            size = (0, 0)
        else:
            flags |= pygame.RESIZABLE
        self._release()          # освобождаем старые ресурсы, пока старый контекст ещё жив
        try:
            with warnings.catch_warnings():       # «vsync недоступен» — не страшно
                warnings.simplefilter("ignore")
                pygame.display.set_mode(size, flags, vsync=1)
        except (pygame.error, TypeError):
            pygame.display.set_mode(size, flags)
        if not fullscreen and tuple(pygame.display.get_window_size()) != tuple(size):
            # При выходе из полного экрана в режиме OpenGL окно может остаться
            # «во весь экран» — задаём размер окна явно.
            try:
                from pygame._sdl2.video import Window
                Window.from_display_module().size = size
            except Exception:
                pygame.display.set_mode(size, flags)
        self.ctx = moderngl.create_context(require=330)
        self.size = pygame.display.get_window_size()
        self._build()
        return self.size

    def resize(self, size) -> None:
        """Окно поменяло размер (контекст тот же)."""
        self.size = tuple(size)
        self.ctx.viewport = (0, 0, *self.size)
        self._make_overlay_textures()

    def _release(self) -> None:
        for obj in self._resources:
            try:
                obj.release()
            except Exception:
                pass
        self._resources = []

    def _keep(self, obj):
        self._resources.append(obj)
        return obj

    def _build(self) -> None:
        ctx = self.ctx
        import array
        quad = array.array("f", [-1, -1, 1, -1, -1, 1, 1, 1])
        self.quad_vbo = self._keep(ctx.buffer(quad.tobytes()))
        self.starfield_prog = self._keep(ctx.program(vertex_shader=_FULLSCREEN_VS, fragment_shader=_STARFIELD_FS))
        self.overlay_prog = self._keep(ctx.program(vertex_shader=_FULLSCREEN_VS, fragment_shader=_OVERLAY_FS))
        self.starfield_vao = self._keep(ctx.vertex_array(self.starfield_prog, [(self.quad_vbo, "2f", "in_pos")]))
        self.overlay_vao = self._keep(ctx.vertex_array(self.overlay_prog, [(self.quad_vbo, "2f", "in_pos")]))
        self._star_textures = None
        self._overlay_tex = None
        self.ctx.viewport = (0, 0, *self.size)
        self._make_overlay_textures()

    def fullscreen_program(self, fragment_shader: str):
        """Для скинов: программа «на весь экран» + VAO. Освобождается вместе с окном."""
        prog = self._keep(self.ctx.program(vertex_shader=_FULLSCREEN_VS, fragment_shader=fragment_shader))
        vao = self._keep(self.ctx.vertex_array(prog, [(self.quad_vbo, "2f", "in_pos")]))
        return prog, vao

    def texture(self, *args, **kwargs):
        return self._keep(self.ctx.texture(*args, **kwargs))

    def _make_overlay_textures(self) -> None:
        if getattr(self, "_overlay_tex", None):
            for t in self._overlay_tex:
                try:
                    t.release()
                except Exception:
                    pass
        w, h = self.size
        self._overlay_tex = (self.ctx.texture((w, h), 4), self.ctx.texture((w, h), 4))
        for t in self._overlay_tex:
            t.filter = (moderngl.NEAREST, moderngl.NEAREST)

    # --- кадр -------------------------------------------------------------------------
    def clear(self) -> None:
        r, g, b = (c / 255 for c in config.BG_COLOR)
        self.ctx.clear(r, g, b, 1.0)

    def draw_starfield(self, starfield, cam) -> None:
        """Звёзды фона — те же слои, что в программном режиме (game/render.py)."""
        if self._star_textures is None:
            self._star_textures = []
            for _, layer in starfield.layers:
                data = pygame.image.tobytes(layer, "RGB")
                tex = self.texture(layer.get_size(), 3, data)
                tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
                tex.repeat_x = tex.repeat_y = True
                self._star_textures.append(tex)
        prog = self.starfield_prog
        tile = float(starfield.TILE)
        for i, ((depth, _), tex) in enumerate(zip(starfield.layers, self._star_textures)):
            tex.use(location=i)
            prog[f"layer{i}"] = i
            ox = int(-cam.center_x * cam.zoom * depth) % starfield.TILE
            oy = int(-cam.center_y * cam.zoom * depth) % starfield.TILE
            prog[f"off{i}"] = (float(ox), float(oy))
        prog["res"] = tuple(float(v) for v in self.size)
        prog["tile"] = tile
        self.ctx.enable(moderngl.BLEND)
        self.ctx.blend_func = moderngl.ONE, moderngl.ONE
        self.starfield_vao.render(moderngl.TRIANGLE_STRIP)
        self.ctx.disable(moderngl.BLEND)

    def draw_overlay(self, black: pygame.Surface, white: pygame.Surface) -> None:
        """Накладывает интерфейсный слой (две версии: на чёрном и на белом фоне)."""
        bgra = black.get_masks()[0] == 0xFF0000 or black.get_bytesize() != 4
        for surf, tex in zip((black, white), self._overlay_tex):
            if surf.get_bytesize() == 4 and surf.get_pitch() == surf.get_width() * 4:
                tex.write(surf.get_buffer().raw)
            else:
                tex.write(pygame.image.tobytes(surf, "BGRA"))
        self._overlay_tex[0].use(location=0)
        self._overlay_tex[1].use(location=1)
        prog = self.overlay_prog
        prog["black_tex"] = 0
        prog["white_tex"] = 1
        prog["res"] = tuple(float(v) for v in self.size)
        prog["bgra"] = bool(bgra)
        self.ctx.enable(moderngl.BLEND)
        prog["pass_id"] = 0
        self.ctx.blend_func = moderngl.ZERO, moderngl.SRC_COLOR
        self.overlay_vao.render(moderngl.TRIANGLE_STRIP)
        prog["pass_id"] = 1
        self.ctx.blend_func = moderngl.ONE, moderngl.ONE
        self.overlay_vao.render(moderngl.TRIANGLE_STRIP)
        self.ctx.disable(moderngl.BLEND)

    def read_pixels(self) -> bytes:
        """Скриншот текущего кадра (RGB, строки снизу вверх) — для отладки и тестов."""
        return self.ctx.screen.read(viewport=(0, 0, *self.size), components=3)
