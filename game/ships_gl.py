"""Корабли на видеокарте в стиле оригинальных спрайтов: 2.5D, один цвет, различие только тонами.

Из спрайта корабля (assets/ships/*.png) при запуске «выпекаются» карты: высота корпуса (скос к
краям силуэта и ярусы панелей по яркости спрайта), нормали, затенение в углах и сам тон каждой
точки. Шейдер красит корабль одним цветом по шкале «тёмный → средний → светлый» (палитра),
тона берёт из спрайта, а объём добавляет мягкий свет со стороны звезды, лёгкий блик и тени
рельефа. У сопел — свечение того же цвета, при полёте — короткий факел.

Палитры: "steel" (сталь/титан) и "ice" (как исходные голубые спрайты). Нужны только numpy и moderngl.
"""
from __future__ import annotations

import os

import numpy as np

# Сопла: (x, y, радиус) в долях ширины/высоты спрайта (нос вверх) — по нижнему краю спрайтов.
ENGINES = {
    "battleship.png": ((0.40, 0.965, 0.05), (0.60, 0.965, 0.05)),
    "transport.png": ((0.49, 0.97, 0.07),),
    "miner.png": ((0.40, 0.955, 0.045), (0.60, 0.955, 0.045)),
    # новые корабли (tools/ship_gen.py --export)
    "battleship2.png": ((0.4974, 0.9841, 0.0238), (0.5556, 0.9841, 0.0212), (0.4392, 0.9841, 0.0212), (0.6243, 0.9618, 0.0159), (0.3704, 0.9618, 0.0159)),   # 231x384
    "transport2.png": ((0.5843, 0.971, 0.0476), (0.4157, 0.971, 0.0476), (0.7108, 0.971, 0.0476), (0.2892, 0.971, 0.0476)),   # 119x256
    "miner2.png": ((0.6612, 0.9737, 0.0563), (0.3388, 0.9737, 0.0563)),   # 108x256
}
MAX_ENGINES = 6
PLUME = 0.35          # квадрат продлён назад под свечение сопел (в длинах корабля)
SIDE = 0.06           # запас по бокам и спереди

PALETTES = {          # тёмный, средний, светлый тон
    "steel": ((0.06, 0.07, 0.08), (0.36, 0.39, 0.43), (0.80, 0.83, 0.86)),
    "ice": ((0.03, 0.09, 0.17), (0.32, 0.58, 0.78), (0.82, 0.95, 1.0)),
    # Abaddon: обсидиан и пепел, сопла — красные (4-й цвет — свечение сопел)
    "abyss": ((0.0, 0.0, 0.0), (0.09, 0.075, 0.085), (0.50, 0.38, 0.38), (1.0, 0.22, 0.12)),
    # Abaddon, «реалистичный»: тёмный оружейный металл с едва тёплым оттенком
    "gunmetal": ((0.0, 0.0, 0.0), (0.07, 0.07, 0.08), (0.43, 0.41, 0.43), (1.0, 0.30, 0.16)),
}


# --- выпечка карт ------------------------------------------------------------------------------
def _shift(a, dy, dx, fill=0.0):
    out = np.full_like(a, fill)
    h, w = a.shape
    ys, yd = (slice(dy, h), slice(0, h - dy)) if dy >= 0 else (slice(0, h + dy), slice(-dy, h))
    xs, xd = (slice(dx, w), slice(0, w - dx)) if dx >= 0 else (slice(0, w + dx), slice(-dx, w))
    out[ys, xs] = a[yd, xd]
    return out


def _blur(a, sigma):
    r = max(1, int(sigma * 2.5))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    out = sum(k[i + r] * _shift(a, 0, i) for i in range(-r, r + 1))
    return sum(k[i + r] * _shift(out, i, 0) for i in range(-r, r + 1))


def _distance(mask, limit=40):
    """Сколько пикселей до края маски (приближённо, по сужениям)."""
    d = np.zeros(mask.shape, np.float32)
    cur = mask.copy()
    for _ in range(limit):
        if not cur.any():
            break
        d += cur
        n = cur.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n &= _shift(cur.astype(np.float32), dy, dx) > 0.5
        cur = n
    return d


def bake(rgba: np.ndarray, sprite_name: str = "") -> dict:
    """rgba: (H, W, 4) uint8 → карты для шейдера (две RGBA8) и сопла."""
    a = rgba.astype(np.float32) / 255.0
    al = a[..., 3]
    m = al > 0.5
    lum = a[..., 0] * 0.3 + a[..., 1] * 0.59 + a[..., 2] * 0.11
    h, w = m.shape
    dist = _distance(m)
    tone = np.clip((lum - 0.05) / 0.92, 0.0, 1.0)
    bevel = np.clip(dist / 5.0, 0.0, 1.0) ** 0.7
    height = bevel * (0.25 + 0.75 * tone)
    height = _blur(height * m, 1.0)
    gy, gx = np.gradient(height)
    k = 5.0
    nx, ny, nz = -gx * k, -gy * k, np.ones_like(gx)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    nx, ny = nx / ln, ny / ln
    ao = np.clip(1.0 - (_blur(height, 5.0) - height) * 4.0, 0.45, 1.0)
    tex0 = np.stack([nx * 0.5 + 0.5, ny * 0.5 + 0.5, height / max(height.max(), 1e-3), al], -1)
    tex1 = np.stack([tone, ao, np.zeros_like(ao), np.zeros_like(ao)], -1)
    to8 = lambda t: np.clip(t * 255.0 + 0.5, 0, 255).astype(np.uint8)   # noqa: E731
    return dict(tex0=to8(tex0), tex1=to8(tex1), size=(w, h),
                engines=ENGINES.get(sprite_name, ((0.5, 0.97, 0.05),)))


def load_sprite(path: str) -> np.ndarray:
    import pygame
    surf = pygame.image.load(path)
    rgb = pygame.surfarray.array3d(surf).transpose(1, 0, 2)
    try:
        alpha = pygame.surfarray.array_alpha(surf).T
    except (ValueError, pygame.error):
        alpha = np.full(rgb.shape[:2], 255, np.uint8)
    return np.dstack([rgb, alpha]).astype(np.uint8)


# --- шейдер ------------------------------------------------------------------------------------
VS = """
#version 330
in vec2 in_pos;                 // 0..1 по квадрату
in vec4 a_geo;                  // центр x, y (px), длина корабля (px), курс (рад, по часовой от «носом вверх»)
in vec4 a_par;                  // угол на звезду (рад, экран), тяга 0..1, -, зерно
uniform vec2 res;
uniform vec2 aspect;            // ширина/высота спрайта, PLUME
uniform float side;
out vec2 v_uv;                  // координаты спрайта: 0..1 (нос вверху), за пределами — запас
out vec4 v_par;
out float v_len;
out float v_ang;
void main() {
    float ar = aspect.x;
    vec2 lo = vec2(-side / ar, -side);
    vec2 hi = vec2(1.0 + side / ar, 1.0 + aspect.y);
    vec2 uv = mix(lo, hi, in_pos);
    vec2 local = vec2((uv.x - 0.5) * ar, uv.y - 0.5) * a_geo.z;
    float c = cos(a_geo.w), s = sin(a_geo.w);
    vec2 p = vec2(c * local.x - s * local.y, s * local.x + c * local.y) + a_geo.xy;
    gl_Position = vec4(p.x / res.x * 2.0 - 1.0, 1.0 - p.y / res.y * 2.0, 0.0, 1.0);
    v_uv = uv;
    v_par = a_par;
    v_len = a_geo.z;
    v_ang = a_geo.w;
}
"""

FS = """
#version 330
in vec2 v_uv;
in vec4 v_par;
in float v_len;
in float v_ang;
uniform sampler2D tex0;         // нормаль xy, высота, покрытие
uniform sampler2D tex1;         // тон, затенение
uniform vec2 aspect;
uniform float side;
uniform vec2 texel;
uniform vec4 engines[6];        // x, y, радиус, есть ли
uniform float time;
uniform vec3 tone0, tone1, tone2;   // палитра: тёмный, средний, светлый
uniform float relief;           // насколько сильно свет звезды лепит объём (0 — плоско, как спрайт)
uniform vec3 glow_col;          // цвет свечения сопел
out vec4 frag;

vec3 ramp(float t) {
    return t < 0.5 ? mix(tone0, tone1, t * 2.0) : mix(tone1, tone2, t * 2.0 - 1.0);
}

void main() {
    float thrust = v_par.y;
    float seed = v_par.w;
    float la = v_par.x - v_ang;
    vec2 L2 = vec2(cos(la), sin(la));               // к звезде, в координатах спрайта (y вниз)
    vec3 L = normalize(vec3(L2.x, -L2.y, 1.1));
    vec4 col = vec4(0.0);
    vec2 uv = v_uv;
    if (uv.x >= 0.0 && uv.x <= 1.0 && uv.y >= 0.0 && uv.y <= 1.0) {
        vec4 t0 = texture(tex0, uv);
        vec4 t1 = texture(tex1, uv);
        float a = t0.a;
        if (a > 0.003) {
            vec3 n = vec3(t0.xy * 2.0 - 1.0, 0.0);
            n.z = sqrt(max(1.0 - dot(n.xy, n.xy), 0.05));
            n = normalize(vec3(n.x, -n.y, n.z));
            float h = t0.z;
            float sh = 1.0;                                     // тени рельефа
            vec2 stepv = L2 * texel * 2.5;
            for (int i = 1; i <= 6; i++) {
                float hs = texture(tex0, uv + stepv * float(i)).z;
                sh = min(sh, clamp(1.0 - (hs - h - 0.02 * float(i)) * 6.0, 0.55, 1.0));
            }
            float flat_ = dot(vec3(0.0, 0.0, 1.0), L);                   // свет на плоскость
            float lit = (max(dot(n, L), 0.0) - flat_) * 2.2 + 1.0;        // 1 — как в спрайте
            lit = mix(1.0, lit * sh, relief);
            float tone = t1.x;
            vec3 c = ramp(clamp(tone * (0.82 + 0.18 * t1.y), 0.0, 1.0)) * lit;
            vec3 Hh = normalize(L + vec3(0.0, 0.0, 1.0));
            c += tone2 * pow(max(dot(n, Hh), 0.0), 40.0) * 0.35 * relief * sh * tone;   // лёгкий блик
            col = vec4(c * a, a);
        }
    }
    // сопла: свечение светлым тоном, при полёте — короткий факел (аддитивно)
    vec2 lo = vec2(-side / aspect.x, -side), hi = vec2(1.0 + side / aspect.x, 1.0 + aspect.y);
    vec2 dd = min(uv - lo, hi - uv) / (hi - lo);
    float edge = smoothstep(0.0, 0.08, min(dd.x, dd.y));
    vec2 pxs = vec2(aspect.x, 1.0) * v_len;
    for (int k = 0; k < 6; k++) {
        vec4 e = engines[k];
        if (e.w < 0.5) continue;
        vec2 d = (uv - e.xy) * pxs;
        float r = e.z * aspect.x * v_len;
        float flick = 0.92 + 0.08 * sin(time * 31.0 + float(k) * 2.3 + seed * 9.0);
        float len = r * (0.8 + 4.5 * thrust) * flick;
        float along = d.y;
        float body = exp(-pow(d.x / (r * 0.9), 2.0)) * exp(-max(along, 0.0) / max(len, 1.0))
                   * smoothstep(-r * 0.5, r * 0.3, along);
        float halo = exp(-length(d) / (r * 1.3)) * (0.15 + 0.25 * thrust);
        col.rgb += glow_col * (body * (0.35 + 0.65 * thrust) + halo) * edge
                 * (1.0 - 0.5 * col.a * step(along, 0.0));
    }
    frag = col;
}
"""


class ShipRenderer:
    """Корабли по типам (по вызову на тип — у каждого свои карты)."""

    def __init__(self, ctx, sprite_dir: str, sprites: dict, keep=None, palette: str = "steel") -> None:
        import moderngl
        keep = keep or (lambda o: o)
        self.mgl = moderngl
        self.ctx = ctx
        self.prog = keep(ctx.program(vertex_shader=VS, fragment_shader=FS))
        quad = np.array([0, 0, 1, 0, 0, 1, 1, 1], dtype="f4")
        self.quad = keep(ctx.buffer(quad.tobytes()))
        self.inst = keep(ctx.buffer(reserve=32 * 512, dynamic=True))
        self.vao = keep(ctx.vertex_array(self.prog, [(self.quad, "2f", "in_pos"),
                                                     (self.inst, "4f 4f/i", "a_geo", "a_par")]))
        self.types = {}
        for kind, name in sprites.items():
            if isinstance(name, str):                         # файл спрайта
                data = bake(load_sprite(os.path.join(sprite_dir, name)), name)
            else:                                             # (картинка RGBA, сопла) — нарисовано кодом
                rgba, engines = name
                data = bake(rgba)
                data["engines"] = engines
            w, h = data["size"]
            texs = []
            for key in ("tex0", "tex1"):
                t = keep(ctx.texture((w, h), 4, np.ascontiguousarray(data[key]).tobytes()))
                t.build_mipmaps()
                t.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
                t.repeat_x = t.repeat_y = False
                texs.append(t)
            eng = list(data["engines"])[:MAX_ENGINES]
            eng = [(x, y, r, 1.0) for x, y, r in eng] + [(0.0, 0.0, 0.0, 0.0)] * (MAX_ENGINES - len(eng))
            self.types[kind] = dict(tex=texs, size=(w, h), engines=eng)
        self.palette = palette
        self.relief = 1.0

    def draw(self, kind: str, items, size, time_s: float) -> None:
        """items: [(cx, cy, длина px, курс рад, угол на звезду, тяга, 0, зерно), ...]"""
        if not items:
            return
        t = self.types[kind]
        w, h = t["size"]
        data = np.array(items[:512], dtype="f4")
        self.inst.write(data.tobytes())
        prog = self.prog
        pal = PALETTES.get(self.palette, PALETTES["steel"])
        p0, p1, p2 = pal[:3]
        glow = pal[3] if len(pal) > 3 else tuple(a + (b - a) * 0.6 for a, b in zip(p1, p2))
        vals = {"glow_col": glow, "res": (float(size[0]), float(size[1])), "aspect": (w / h, PLUME), "side": SIDE,
                "texel": (1.0 / w, 1.0 / h), "time": float(time_s % 3600.0), "tone0": p0, "tone1": p1,
                "tone2": p2, "relief": float(self.relief), "tex0": 0, "tex1": 1}
        for k, v in vals.items():
            if k in prog:
                prog[k] = v
        if "engines" in prog:
            prog["engines"].write(np.array(t["engines"], dtype="f4").tobytes())
        t["tex"][0].use(0)
        t["tex"][1].use(1)
        ctx = self.ctx
        ctx.enable(self.mgl.BLEND)
        ctx.blend_func = self.mgl.ONE, self.mgl.ONE_MINUS_SRC_ALPHA
        self.vao.render(self.mgl.TRIANGLE_STRIP, instances=len(data))
        ctx.disable(self.mgl.BLEND)
