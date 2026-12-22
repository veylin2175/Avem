"""Демо: двойная звезда — эллиптическая система с двумя центрами.

Раньше у системы был один центр — сектор со звездой. Здесь звёзд две, они стоят через один
сектор друг от друга, и у каждой свои пояса секторов: сетка — объединение двух «кругов»,
поэтому система вытянутая, эллиптическая. Сектор между звёздами — мост.

Связь звёзд — светящийся эллипс вокруг обеих (как кольцевая туманность квантовой звезды,
только с двумя фокусами — в звёздах). Он «вытекает» из звёзд: от каждой к эллипсу идут
волокна вещества, по эллипсу оно течёт по кругу и перемешивается. Цвета — «полярное
сияние»: изумрудная звезда и малиново-розовая, эллипс переливается от изумруда к малине
через бледно-лиловый там, где их вещество смешивается.

Управление: колёсико — зум, тянуть мышью — сдвиг, G — границы секторов, Esc — выход.

Запуск (из папки проекта):
    py tools\\binary_star_demo.py
    py tools\\binary_star_demo.py --record binary.mp4     # видео (нужен ffmpeg)
    py tools\\binary_star_demo.py --shot binary.png       # один кадр
"""
from __future__ import annotations

import argparse
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pygame  # noqa: E402

from game import config  # noqa: E402
from game.hexgrid import Hex, HexLayout  # noqa: E402

# --- Настройки ----------------------------------------------------------------------------
STAR_A = Hex(-1, 1)        # изумрудная звезда
STAR_B = Hex(1, -1)        # малиновая звезда; между ними — один сектор (0, 0)
RINGS = 3                  # поясов секторов у каждой звезды
RADIUS_A = 30.0            # радиус изумрудной звезды, мир
RADIUS_B = 22.0            # радиус малиновой звезды
MASS_A, MASS_B = 1.0, 0.75  # массы (центр масс системы)
RING_A = 1.55              # большая полуось эллипса — доля расстояния между звёздами
RING_B = 0.8               # малая полуось эллипса (поперёк оси звёзд)
RING_INNER = 0.7           # внутренний край полосы — доля внешнего (как inner у квантовой)
PLANETS = 7
EXPOSURE = 1.0

_VS = """
#version 330
in vec2 in_pos;
void main() { gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

FS = """
#version 330
uniform vec2 res;
uniform vec2 center;
uniform float zoom;
uniform float time;
uniform vec2 pa, pb, pc;           // звёзды и центр масс (мир)
uniform float ra, rb;               // радиусы звёзд
uniform float sep;                  // расстояние между звёздами
uniform float ring_a, ring_b, ring_in;   // эллипс: полуоси (доли sep), внутренний край полосы
uniform float hex_size;
uniform float sys_r;
uniform vec2 ha, hb;                // осевые координаты секторов звёзд
uniform int rings;
uniform float grid, exposure;
uniform vec4 planets[12];           // x, y, радиус, оттенок
uniform int n_planets;
out vec4 frag;

const float TAU = 6.28318530718;
float hash12(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33);
                       return fract((p3.x + p3.y) * p3.z); }
float vnoise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash12(i), hash12(i + vec2(1, 0)), u.x), mix(hash12(i + vec2(0, 1)), hash12(i + vec2(1, 1)), u.x), u.y);
}
float fbm(vec2 p, int oct) {
    float s = 0.0, a = 0.5, n = 0.0;
    for (int i = 0; i < 7; i++) { if (i >= oct) break; s += a * vnoise(p); n += a;
        p = mat2(0.8, -0.6, 0.6, 0.8) * p * 2.03 + 11.7; a *= 0.5; }
    return s / n;
}
vec3 aces(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }

// --- звёзды фона: три слоя с параллаксом, как в игре ---
vec3 stars(vec2 s) {
    vec3 c = vec3(0.0);
    for (int l = 0; l < 3; l++) {
        float depth = l == 0 ? 0.015 : (l == 1 ? 0.04 : 0.08);
        vec2 sl = s + center * zoom * depth + float(l) * 517.0;
        float cell = 6.0 + float(l) * 11.0;
        vec2 g = floor(sl / cell), f = sl / cell - g;
        float h = hash12(g + float(l) * 17.31);
        if (h > 0.965 - float(l) * 0.02) {
            vec2 pos = vec2(hash12(g + 3.1), hash12(g + 7.7)) * 0.8 + 0.1;
            float d = length((f - pos) * cell);
            float br = pow(hash12(g + 11.3), 5.0) * (0.9 + float(l) * 1.2) + 0.05;
            c += mix(vec3(1.0, 0.8, 0.65), vec3(0.7, 0.8, 1.0), hash12(g + 5.5)) * br * exp(-d * d * (1.4 - float(l) * 0.35));
        }
    }
    return c;
}

// --- поверхность звезды: грануляция, потемнение к краю, корона ---
vec3 star(vec2 w, vec2 p, float r, vec3 hot, vec3 cool, float seed, float gran, float k) {
    vec2 d = w - p;
    float dist = length(d);
    vec3 col = vec3(0.0);
    if (dist < r) {
        float mu = sqrt(1.0 - dist * dist / (r * r));          // косинус угла к лучу зрения
        vec2 sp = d / r;
        float g = fbm(sp * gran + seed + vec2(time * 0.05, -time * 0.04), 5);
        float spots = smoothstep(0.62, 0.8, fbm(sp * 2.5 + seed * 3.0 + time * 0.01, 4));
        vec3 surf = mix(cool, hot, 0.35 + 0.65 * mu) * (0.75 + 0.5 * g) * (1.0 - 0.45 * spots);
        col = surf * (0.35 + 0.65 * pow(mu, 0.6)) * k;
    }
    float h = max(dist - r, 0.0);
    col += hot * (exp(-h / (r * 0.18)) * 1.4 + exp(-h / (r * 0.9)) * 0.35 + exp(-h / (r * 3.5)) * 0.08)
         * (dist < r ? 0.0 : 1.0);
    return col;
}

float hex_line(vec2 w, out float inside) {
    float s = hex_size;
    float q = (2.0 / 3.0 * w.x) / s;
    float r = (-1.0 / 3.0 * w.x + sqrt(3.0) / 3.0 * w.y) / s;
    vec3 c = vec3(q, r, -q - r);
    vec3 rc = floor(c + 0.5);
    vec3 d = abs(rc - c);
    if (d.x > d.y && d.x > d.z) rc.x = -rc.y - rc.z; else if (d.y > d.z) rc.y = -rc.x - rc.z; else rc.z = -rc.x - rc.y;
    vec2 h = rc.xy;
    float da = (abs(h.x - ha.x) + abs(h.y - ha.y) + abs(h.x + h.y - ha.x - ha.y)) * 0.5;
    float db = (abs(h.x - hb.x) + abs(h.y - hb.y) + abs(h.x + h.y - hb.x - hb.y)) * 0.5;
    inside = min(da, db) <= float(rings) ? 1.0 : 0.0;
    vec2 hc = vec2(s * 1.5 * h.x, s * (sqrt(3.0) / 2.0 * h.x + sqrt(3.0) * h.y));
    vec2 p = abs(w - hc);
    float e = max(p.y, max(abs(0.8660254 * p.x + 0.5 * p.y), abs(0.8660254 * p.x - 0.5 * p.y)));
    return (1.0 - smoothstep(0.35, 1.15, abs(e - s * 0.8660254) * zoom)) * inside;
}

void main() {
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
    vec2 w = center + (px - 0.5 * res) / zoom;
    vec3 col = stars(px) * 0.9;

    float da = length(w - pa), db = length(w - pb);
    vec2 mid = (pa + pb) * 0.5;
    vec2 axis = normalize(pb - pa);
    vec2 perp = vec2(-axis.y, axis.x);
    float t = time;

    // цвета «полярного сияния»
    vec3 emerald = vec3(0.15, 1.0, 0.55), mint = vec3(0.55, 1.0, 0.82);
    vec3 crimson = vec3(1.0, 0.18, 0.45), rose = vec3(1.0, 0.55, 0.78);
    vec3 lilac = vec3(0.78, 0.68, 1.0);
    float wa = 1.0 / max(da * da, 1.0), wb = 1.0 / max(db * db, 1.0);
    float side = wa / (wa + wb);                       // 1 — у изумрудной, 0 — у малиновой
    float mixz = 1.0 - abs(2.0 * side - 1.0);          // 1 — там, где вещество смешивается
    vec3 tone = mix(mix(crimson, emerald, smoothstep(0.2, 0.8, side)), lilac, 0.55 * mixz * mixz);

    // эллипс вдоль оси звёзд (как наклонное кольцо квантовой звезды, но вокруг двух звёзд)
    float se = (da + db) * 0.5;                        // для формы фонового марева
    vec2 q = w - mid;
    vec2 qe = vec2(dot(q, axis) / (ring_a * sep), dot(q, perp) / (ring_b * sep));
    float u = length(qe);                              // 1 — внешний край полосы
    float ang = atan(qe.y, qe.x);                      // угол вокруг центра эллипса

    // ---------- фоновое марево вокруг всей системы ----------
    vec2 p0 = q / sep * 1.8;
    vec2 warp = vec2(fbm(p0 * 0.8 + 3.0 + t * 0.01, 4), fbm(p0 * 0.8 - 5.0 - t * 0.012, 4)) - 0.5;
    float haze = fbm(p0 * 1.5 + warp * 2.0, 5);
    float env = smoothstep(sys_r * 1.05, sys_r * 0.25, se + (haze - 0.5) * sys_r * 0.4);
    col += mix(vec3(0.05, 0.18, 0.16), vec3(0.16, 0.06, 0.2), 1.0 - side) * haze * haze * env * 0.9;

    // ---------- эллипс: полоса вещества, текущая по кругу ----------
    // текстура в координатах (угол, положение поперёк полосы); течёт по кругу — две встречные
    // струи: от изумрудной к малиновой по одной стороне эллипса и обратно по другой
    float half_w = (1.0 - ring_in) * 0.5;
    float across = (u - (1.0 - half_w)) / half_w;                        // −1…1 поперёк полосы
    float flow = ang - t * 0.12;
    float n1 = fbm(vec2(cos(flow), sin(flow)) * 3.0 + vec2(across * 1.4, 0.0) + warp * 0.8, 6);
    float n2 = fbm(vec2(cos(flow * 2.0 + 1.0), sin(flow * 2.0 + 1.0)) * 4.5 + vec2(across * 3.0, 7.0), 5);
    // полоса: внутрь угасает мягко (вещество приходит от звёзд), наружу — рваный край
    float band = across < 0.0 ? exp(-pow(across / (1.1 + 0.5 * (n1 - 0.5)), 2.0))
                              : exp(-pow(across / (0.75 + 0.5 * (n1 - 0.5)), 2.0));
    float strands = pow(1.0 - abs(2.0 * n2 - 1.0), 5.0);               // тонкие волокна вдоль полосы
    // ярче там, где эллипс проходит у звёзд — вещество «выходит» из них
    float source = exp(-max(da - ra, 0.0) / (sep * 0.32)) + exp(-max(db - rb, 0.0) / (sep * 0.32));
    float ring = band * (0.35 + 0.9 * n1 * n1 + 0.6 * strands) * (0.45 + 0.9 * source);
    col += tone * ring * 0.85;
    col += mix(mint, rose, 1.0 - side) * strands * band * 0.35;

    // ---------- волокна от звёзд к эллипсу (обмен веществом и энергией) ----------
    for (int k = 0; k < 2; k++) {
        vec2 sp = k == 0 ? pa : pb;
        float sr = k == 0 ? ra : rb;
        vec2 d = w - sp;
        float dist = length(d);
        // волокна закручиваются по ходу течения эллипса (не прямые лучи)
        float a2 = atan(d.y, d.x) - (dist / sep) * 1.3 + 0.4 * (fbm(d / sep * 2.0 + float(k) * 3.0, 3) - 0.5);
        // вдоль лучей: шум растянут по радиусу и «бежит» наружу
        float rn = fbm(vec2(cos(a2), sin(a2)) * 5.0 + vec2(dist / sep * 1.0 - t * 0.2, float(k) * 9.0), 5);
        float fil = pow(1.0 - abs(2.0 * rn - 1.0), 7.0);
        float soft = fbm(vec2(cos(a2), sin(a2)) * 2.0 + vec2(dist / sep * 0.8 - t * 0.12, float(k) * 4.0), 4);
        float reach = smoothstep(sr * 1.05, sr * 2.5, dist) * smoothstep(1.0, ring_in * 0.9, u);
        float fade = exp(-max(dist - sr, 0.0) / (sep * 0.6));
        vec3 fc = k == 0 ? mix(emerald, mint, 0.4) : mix(crimson, rose, 0.4);
        col += fc * (fil * 0.16 + soft * soft * 0.16) * reach * fade;
    }

    // ---------- перемычка между звёздами: тёплое смешанное свечение (без линий) ----------
    float along = clamp(dot(w - pa, axis) / sep, 0.0, 1.0);
    float off = length(w - (pa + axis * along * sep));
    float bridge = exp(-pow(off / (sep * 0.12), 2.0)) * smoothstep(0.0, 0.25, along) * smoothstep(1.0, 0.75, along);
    float bn = fbm(vec2(along * 6.0 - t * 0.4, off / sep * 6.0), 4);
    col += mix(lilac, vec3(1.0), 0.2) * bridge * (0.15 + 0.35 * bn);

    // ---------- звёзды ----------
    col += star(w, pa, ra, vec3(0.45, 1.0, 0.68), vec3(0.04, 0.45, 0.25), 1.7, 6.0, 1.6);
    col += star(w, pb, rb, vec3(1.0, 0.5, 0.72), vec3(0.55, 0.05, 0.22), 9.1, 6.0, 1.6);

    // ---------- планеты ----------
    for (int i = 0; i < 12; i++) {
        if (i >= n_planets) break;
        vec4 pl = planets[i];
        float d = length(w - pl.xy);
        if (d < pl.z + 1.5 / zoom) {
            vec3 base = mix(vec3(0.55), 0.5 + 0.5 * cos(TAU * (pl.w + vec3(0.0, 0.33, 0.67))), 0.4);
            vec2 n2 = (w - pl.xy) / pl.z;
            vec3 n = vec3(n2, sqrt(max(1.0 - dot(n2, n2), 0.0)));
            vec3 la = normalize(vec3(pa - pl.xy, length(pa - pl.xy) * 0.3));
            vec3 lb = normalize(vec3(pb - pl.xy, length(pb - pl.xy) * 0.3));
            vec3 lit = vec3(0.5, 1.0, 0.7) * max(dot(n, la), 0.0) + vec3(1.0, 0.55, 0.75) * max(dot(n, lb), 0.0);
            col = mix(col, base * (0.1 + lit * 0.9), clamp((pl.z - d) * zoom, 0.0, 1.0));
        }
    }

    col = pow(aces(col * exposure), vec3(1.0 / 2.2));
    if (grid > 0.0) {
        float inside;
        float l = hex_line(w, inside);
        col = mix(col, vec3(46.0, 48.0, 53.0) / 255.0 * 1.6, l * 0.85 * grid);
    }
    frag = vec4(col, 1.0);
}
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Демо двойной звезды")
    ap.add_argument("--size", default="1600x900")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--record", help="записать видео (mp4, нужен ffmpeg)")
    ap.add_argument("--seconds", type=float, default=16.0)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--shot", help="сохранить один кадр в PNG и выйти")
    ap.add_argument("--shot-zoom", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    w, h = (int(v) for v in args.size.lower().split("x"))

    import moderngl
    from game.camera import Camera
    from game.gpu import GPUDisplay

    layout = HexLayout(config.HEX_SIZE)
    pa, pb = layout.hex_to_world(STAR_A), layout.hex_to_world(STAR_B)
    sep = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
    pc = ((pa[0] * MASS_A + pb[0] * MASS_B) / (MASS_A + MASS_B), (pa[1] * MASS_A + pb[1] * MASS_B) / (MASS_A + MASS_B))
    mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)

    # сектора — объединение поясов обеих звёзд
    cells = set()
    for star in (STAR_A, STAR_B):
        for dq in range(-RINGS, RINGS + 1):
            for dr in range(-RINGS, RINGS + 1):
                hh = Hex(star.q + dq, star.r + dr)
                if hh.distance(star) <= RINGS:
                    cells.add(hh)
    radius = max(math.hypot(x, y) for c in cells for x, y in layout.corners(c))

    # планеты — в центрах случайных секторов (не звёздных и не моста)
    rng = random.Random(args.seed)
    free = [c for c in cells if c.distance(STAR_A) > 1 and c.distance(STAR_B) > 1]
    planets = []
    for c in rng.sample(sorted(free, key=lambda c: (c.q, c.r)), PLANETS):
        x, y = layout.hex_to_world(c)
        ang, d = rng.uniform(0, math.tau), rng.uniform(0, config.HEX_SIZE * 0.35)
        planets.append((x + d * math.cos(ang), y + d * math.sin(ang), rng.uniform(7, 14), rng.random()))

    pygame.display.init()
    pygame.display.set_caption("Hades' Star — двойная звезда (демо)")
    display = GPUDisplay()
    size = display.open((w, h), args.fullscreen)
    ctx = display.ctx
    prog, vao = display.fullscreen_program(FS)
    cam = Camera(size, radius)
    cam.zoom = cam.target_zoom = cam.fit_zoom * 1.05
    cam.center_x, cam.center_y = 0.0, 0.0

    def set_uniforms(t, grid):
        vals = dict(res=(float(size[0]), float(size[1])), center=(float(cam.center_x), float(cam.center_y)),
                    zoom=float(cam.zoom), time=float(t), pa=pa, pb=pb, pc=pc, ra=RADIUS_A, rb=RADIUS_B,
                    sep=float(sep), ring_a=RING_A, ring_b=RING_B, ring_in=RING_INNER,
                    hex_size=float(config.HEX_SIZE), sys_r=float(radius), ha=(float(STAR_A.q), float(STAR_A.r)),
                    hb=(float(STAR_B.q), float(STAR_B.r)), rings=RINGS, grid=1.0 if grid else 0.0,
                    exposure=EXPOSURE, n_planets=len(planets))
        for k, v in vals.items():
            if k in prog:
                prog[k] = v
        if "planets" in prog:
            data = [v for p in planets for v in p] + [0.0] * 4 * (12 - len(planets))
            prog["planets"].value = [tuple(data[i:i + 4]) for i in range(0, 48, 4)]

    def render(t, grid):
        ctx.screen.use()
        ctx.viewport = (0, 0, *size)
        set_uniforms(t, grid)
        vao.render(moderngl.TRIANGLE_STRIP)

    def grab(path):
        from PIL import Image
        Image.frombytes("RGB", size, ctx.screen.read(components=3)).transpose(Image.FLIP_TOP_BOTTOM).save(path)

    if args.shot:
        cam.zoom = cam.target_zoom = cam.fit_zoom * args.shot_zoom
        cam.center_x, cam.center_y = mid
        render(8.0, True)
        grab(args.shot)
        print("кадр:", args.shot)
        return

    frames_dir = tempfile.mkdtemp() if args.record else None
    clock = pygame.time.Clock()
    t, frame, running = 0.0, 0, True
    grid = True
    while running:
        dt = 1.0 / args.fps if args.record else min(clock.tick(60) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE):
                running = False
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_g:
                grid = not grid
            elif e.type == pygame.MOUSEWHEEL:
                cam.zoom_at(pygame.mouse.get_pos(), getattr(e, "precise_y", 0.0) or e.y)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
                cam.begin_drag(e.pos)
            elif e.type == pygame.MOUSEBUTTONUP and e.button in (1, 2, 3):
                cam.end_drag()
            elif e.type == pygame.MOUSEMOTION and cam.dragging:
                cam.drag_to(e.pos)
        if args.record:
            k = min(1.0, t / args.seconds)
            e_ = k * k * (3 - 2 * k)
            cam.zoom = cam.target_zoom = cam.fit_zoom * (1.05 + 1.2 * e_)
            cam.center_x, cam.center_y = mid[0] * e_, mid[1] * e_
        else:
            cam.update(dt)
        t += dt
        render(t, grid)
        pygame.display.flip()
        if frames_dir:
            grab(os.path.join(frames_dir, f"f_{frame:05d}.png"))
            frame += 1
            if t >= args.seconds:
                running = False
    pygame.quit()

    if frames_dir:
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(args.fps),
                            "-i", os.path.join(frames_dir, "f_%05d.png"), "-c:v", "libx264",
                            "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", args.record], check=True)
            print("видео:", args.record)
        else:
            print("ffmpeg не найден, кадры лежат здесь:", frames_dir)


if __name__ == "__main__":
    main()
