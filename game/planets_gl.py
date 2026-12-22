"""Планеты и астероиды на видеокарте: процедурные шейдеры (без картинок).

Каждая планета — квадрат-«экземпляр», шейдер рисует в нём шар: поверхность по виду планеты
(пустыня, лава, океан, газ, зеркало, пояс осколков...), освещение со стороны звезды (день, ночь,
терминатор), атмосферу, кольца газовых планет. У каждой планеты свой вариант палитры и
рисунка — от её зерна. Астероиды — фиолетовые светящиеся глыбы (источник водорода).

Используется игрой (App) поверх слоя скина и под интерфейсом, и демо tools/planets_demo.py.
"""
from __future__ import annotations

import math
import random
import zlib

import numpy as np

from . import config

# id вида в шейдере (часть — только в демо, про запас)
DESERT, FIRE, WATER, TERRAN, ICE, GAS, ICE_GIANT, ROCKY, TOXIC, CRYSTAL, TIDAL = range(11)
MOLTEN, JUNGLE, STORM, BIOLUM, METAL, SHATTERED, DIAMOND, MIRROR, BELT = range(11, 20)
ASTEROID = 20                     # астероид с водородом (фиолетовый, светится)
ICE_CRUMBLE = 21                  # разрушающаяся ледяная планета с хвостом сухого льда (белая звезда)
ROCK = 22                         # обычный астероид (голубой, без водорода)
RELIC = 23                        # реликвия: жёлтая светящаяся двойная пирамида (у планеты БЗ)

# Вид планеты в игре (starsystem.PLANET_KINDS) → вид в шейдере
KIND_TO_TYPE = {
    "Small Desert": DESERT, "Large Desert": DESERT, "Small Fire": FIRE, "Large Fire": FIRE,
    "Small Water": WATER, "Large Water": WATER, "Small Terran": TERRAN, "Large Terran": TERRAN,
    "Gas Planet": GAS, "Large Gas": GAS, "Small Rocky": ROCKY, "Toxic": TOXIC, "Small Crystal": CRYSTAL,
    "Molten": MOLTEN, "Jungle": JUNGLE, "Bioluminescent": BIOLUM, "Mirror": MIRROR, "Belt": BELT,
    "Small Ice": ICE, "Large Ice": ICE, "Crumbling Ice": ICE_CRUMBLE,
}
SAME_LOOK = {ICE_CRUMBLE: 0.37}         # виды, у которых все планеты выглядят одинаково (фиксированное зерно)
RING_TILT = math.radians(72)      # наклон колец газовых планет (кольца — у всех газовых)
BELT_TILT = math.radians(68)      # наклон пояса осколков
BELT_SPAN = 2.3                   # радиус планеты-пояса = внешний край пояса; шар в шейдере в 2.3 раза меньше
ASTEROID_SCALE = 1.25             # астероид рисуется чуть крупнее (неровный край «съедает» размер)
TAIL_LENGTH = 4.6                 # длина хвоста сухого льда, в радиусах планеты (см. margin в VS)
RELIC_SIZE = 0.26                 # реликвия: размер (полувысота) относительно радиуса планеты
RELIC_DISTANCE = 1.9              # реликвии висят на таком расстоянии от центра планеты (в её радиусах)
RELIC_ANGLES = (-90.0, 30.0, 150.0)   # где висят (градусы на экране: -90 — сверху), вокруг не вращаются
RELIC_SPIN = 0.6                  # вращение реликвии вокруг своей оси, рад/с
MAX_ITEMS = 4096


def seed01(*v) -> float:
    """Зерно 0…1 из любых значений — одинаковое при каждом запуске."""
    return random.Random(zlib.crc32(repr(v).encode())).random()


VS = """
#version 330
in vec2 in_pos;          // -1…1 — угол квадрата
in vec4 a_geo;           // центр (пиксели), радиус (пиксели), угол собственного вращения
in vec4 a_kind;          // тип, зерно, направление на звезду (рад, экран), кольца (наклон, 0 — нет)
in float a_lz;           // 3D: z направления на звезду (к камере); 2 — плоская 2D-карта
uniform vec2 res;
out vec2 v_p;
flat out vec4 v_geo;
flat out vec4 v_kind;
flat out float v_lz;
void main() {
    // запас квадрата вокруг шара: кольца/пояс, ореол астероида, широкая дымка токсичной
    float t = a_kind.x;
    float margin = a_kind.w > 0.0 ? 2.45
                 : abs(t - 20.0) < 0.5 ? 2.0       // ореол астероида с водородом
                 : abs(t - 21.0) < 0.5 ? 5.4       // обломки и хвост сухого льда
                 : abs(t - 23.0) < 0.5 ? 3.2       // свечение реликвии
                 : abs(t - 8.0) < 0.5 ? 1.75       // дымка токсичной
                 : 1.3;
    float half_px = max(a_geo.z * margin, 2.5);             // мелочь — хотя бы точка в пару пикселей
    vec2 px = a_geo.xy + in_pos * half_px;
    v_p = in_pos * half_px / max(a_geo.z, 1e-3);
    v_geo = a_geo;
    v_kind = a_kind;
    v_lz = a_lz;
    gl_Position = vec4(px.x / res.x * 2.0 - 1.0, 1.0 - px.y / res.y * 2.0, 0.0, 1.0);
}
"""

FS = """
#version 330
in vec2 v_p;
flat in vec4 v_geo;
flat in vec4 v_kind;
flat in float v_lz;
uniform float time;
uniform float debris_speed;  // скорость обломков разрушающейся планеты (config.CRUMBLING_DEBRIS_SPEED)
uniform float tail_len;      // длина хвоста сухого льда (в радиусах)
uniform sampler2D bg;        // копия кадра под планетами — её отражает зеркальная планета
uniform vec2 res;
out vec4 frag;

const float PI = 3.14159265;
float hash13(vec3 p) { p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32); return fract((p.x + p.y) * p.z); }
vec3 hash33(vec3 p) {
    p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
    return fract(sin(p) * 43758.5453);
}
float vnoise3(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    vec3 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(hash13(i), hash13(i + vec3(1,0,0)), u.x), mix(hash13(i + vec3(0,1,0)), hash13(i + vec3(1,1,0)), u.x), u.y),
               mix(mix(hash13(i + vec3(0,0,1)), hash13(i + vec3(1,0,1)), u.x), mix(hash13(i + vec3(0,1,1)), hash13(i + vec3(1,1,1)), u.x), u.y), u.z);
}
float fbm3(vec3 p, int oct) {
    float s = 0.0, a = 0.5, n = 0.0;
    for (int i = 0; i < 7; i++) { if (i >= oct) break; s += a * vnoise3(p); n += a; p = p * 2.03 + vec3(1.7, 9.2, 3.1); a *= 0.5; }
    return s / n;
}
float ridged(vec3 p, int oct) { return 1.0 - abs(2.0 * fbm3(p, oct) - 1.0); }
// клетки Ворони: расстояние до ближайшей точки (F1), до второй (F2), «номер» клетки
vec3 worley(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    float d1 = 9.0, d2 = 9.0, id = 0.0;
    for (int z = -1; z <= 1; z++) for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
        vec3 g = vec3(x, y, z);
        vec3 o = hash33(i + g);
        float d = length(g + o - f);
        if (d < d1) { d2 = d1; d1 = d; id = hash13(i + g + 7.0); } else if (d < d2) d2 = d;
    }
    return vec3(d1, d2, id);
}
mat3 rotY(float a) { float c = cos(a), s = sin(a); return mat3(c, 0, -s, 0, 1, 0, s, 0, c); }
mat3 rotX(float a) { float c = cos(a), s = sin(a); return mat3(1, 0, 0, 0, c, s, 0, -s, c); }
vec3 pal(float t, vec3 a, vec3 b, vec3 c, vec3 d) { return a + b * cos(6.28318 * (c * t + d)); }

// Поверхность: альбедо, свечение (видно и ночью), блеск, облака, цвет атмосферы.
// v — «вариант» планеты из зерна: у планет одного типа разные палитры и рисунок.
vec3 pick3(float v, vec3 a, vec3 b, vec3 c) { return v < 0.34 ? a : (v < 0.67 ? b : c); }

// Палитры газовых планет (и колец к ним): основа, светлый тон, акцент.
void gas_palette(int type, float seed, out vec3 c1, out vec3 c2, out vec3 c3) {
    float pv = floor(fract(seed * 7.31) * 6.0);
    if (type == 6)     { c1 = vec3(0.08, 0.25, 0.5);  c2 = vec3(0.5, 0.8, 0.95);  c3 = vec3(0.2, 0.6, 0.7); }
    else if (pv < 1.0) { c1 = vec3(0.3, 0.42, 0.6);   c2 = vec3(0.9, 0.92, 0.96); c3 = vec3(0.7, 0.55, 0.85); } // жемчуг и лаванда
    else if (pv < 2.0) { c1 = vec3(0.55, 0.3, 0.18);  c2 = vec3(0.98, 0.86, 0.66); c3 = vec3(0.9, 0.5, 0.45); } // янтарь и роза
    else if (pv < 3.0) { c1 = vec3(0.06, 0.3, 0.35);  c2 = vec3(0.6, 0.95, 0.85); c3 = vec3(0.15, 0.45, 0.75); } // мята и бирюза
    else if (pv < 4.0) { c1 = vec3(0.45, 0.08, 0.12); c2 = vec3(1.0, 0.75, 0.55); c3 = vec3(0.95, 0.65, 0.2); }  // гранат и персик
    else if (pv < 5.0) { c1 = vec3(0.2, 0.1, 0.4);    c2 = vec3(0.95, 0.7, 0.9);  c3 = vec3(0.45, 0.3, 0.85); } // фиалка
    else               { c1 = vec3(0.25, 0.32, 0.25); c2 = vec3(0.88, 0.85, 0.7); c3 = vec3(0.5, 0.65, 0.6); }  // шалфей и песок
}

void surface(int type, vec3 sp, vec3 nw, vec3 L, float seed,
             out vec3 alb, out vec3 emi, out float spec, out float cloud, out vec3 atmo) {
    vec3 q = sp * 2.0 + seed * 3.7;
    float lat = asin(clamp(sp.y, -1.0, 1.0));
    float v = fract(seed * 7.31), v2 = fract(seed * 13.7);
    emi = vec3(0.0); spec = 0.0; cloud = 0.0; atmo = vec3(0.0);
    if (type == 0) {                                        // пустынная: золотая / марсианская / пепельная
        float n = fbm3(q * 1.3, 6);
        vec3 lo = pick3(v, vec3(0.78, 0.55, 0.32), vec3(0.6, 0.24, 0.12), vec3(0.6, 0.56, 0.5));
        vec3 hi = pick3(v, vec3(0.95, 0.78, 0.52), vec3(0.85, 0.45, 0.25), vec3(0.85, 0.82, 0.76));
        float dunes = 0.5 + 0.5 * sin(dot(sp, vec3(30.0, 8.0, 14.0) * (0.7 + v2)) + n * 9.0);
        float canyon = smoothstep(0.9, 0.98, ridged(q * 1.6 + 4.0, 5)) * 0.6;
        float mesa = smoothstep(0.58, 0.62, fbm3(q * 0.9 + 9.0, 5));
        alb = mix(lo, hi, n) * (0.9 + 0.12 * dunes);
        alb = mix(alb, lo * 0.75, mesa * 0.5);
        alb = mix(alb, lo * 0.5, canyon);
        alb = mix(alb, vec3(0.95, 0.92, 0.88), smoothstep(1.25, 1.45, abs(lat)) * 0.6);
        atmo = hi * 0.55;
    } else if (type == 1) {                                 // огненная: оранжевая / жёлто-белая / синяя (сера)
        float n = fbm3(q * 1.6, 6);
        float cr = ridged(q * 2.4 + vec3(0.0, time * 0.02, 0.0), 6);
        float lava = smoothstep(0.9, 0.985, cr) * smoothstep(0.35, 0.6, fbm3(q * 0.9 + 21.0, 4));
        alb = mix(vec3(0.09, 0.06, 0.05), vec3(0.22, 0.13, 0.09), n);
        float pulse = 0.8 + 0.2 * sin(time * 1.3 + seed * 10.0 + n * 6.0);
        vec3 hot = pick3(v, vec3(1.0, 0.25, 0.03), vec3(1.0, 0.55, 0.1), vec3(0.2, 0.45, 1.0));
        vec3 core = pick3(v, vec3(1.0, 0.7, 0.25), vec3(1.0, 0.92, 0.6), vec3(0.6, 0.85, 1.0));
        emi = mix(hot, core, lava) * lava * 1.8 * pulse + hot * smoothstep(0.78, 0.9, cr) * 0.12;
        atmo = hot * 0.6;
    } else if (type == 2) {                                 // водная: синяя / бирюзовая / изумрудная
        float n = fbm3(q * 1.2, 6);
        vec3 deep = pick3(v, vec3(0.02, 0.09, 0.28), vec3(0.01, 0.16, 0.24), vec3(0.01, 0.15, 0.13));
        vec3 shal = pick3(v, vec3(0.05, 0.32, 0.55), vec3(0.08, 0.55, 0.6), vec3(0.1, 0.5, 0.38));
        alb = mix(deep, shal, n);
        float isl = smoothstep(0.66, 0.7, fbm3(q * 1.8 + 11.0, 6));
        alb = mix(alb, mix(vec3(0.75, 0.68, 0.5), vec3(0.2, 0.45, 0.2), 0.6), isl);
        spec = 1.0 - isl;
        alb = mix(alb, vec3(0.92, 0.96, 1.0), smoothstep(1.2, 1.4, abs(lat)));
        // облака закручиваются в циклоны
        vec3 cs = rotY(time * 0.012 + seed) * sp;
        float sw = fbm3(cs * 1.5 + seed, 3);
        cloud = smoothstep(0.52, 0.76, fbm3(cs * 3.0 + vec3(sw * 1.5), 6));
        atmo = vec3(0.35, 0.6, 1.0);
    } else if (type == 3) {                                 // землеподобная: зелёная / осенняя / «чужая» лиловая
        float h = fbm3(q * 1.1, 7);
        float land = smoothstep(0.5, 0.53, h);
        float dry = fbm3(q * 2.0 + 5.0, 5);
        vec3 flora = pick3(v, vec3(0.15, 0.38, 0.12), vec3(0.5, 0.3, 0.1), vec3(0.28, 0.12, 0.3));
        vec3 landc = mix(flora, vec3(0.6, 0.5, 0.3), smoothstep(0.45, 0.7, dry));
        landc = mix(landc, vec3(0.45, 0.42, 0.4), smoothstep(0.62, 0.72, h));
        vec3 sea = mix(vec3(0.02, 0.1, 0.3), vec3(0.06, 0.3, 0.5), smoothstep(0.35, 0.5, h));
        alb = mix(sea, landc, land);
        spec = 1.0 - land;
        float caps = smoothstep(1.05, 1.25, abs(lat) + (h - 0.5) * 0.4);
        alb = mix(alb, vec3(0.95, 0.97, 1.0), caps);
        vec3 cs = rotY(time * 0.015 + seed) * sp;
        float sw = fbm3(cs * 1.4 + seed + 5.0, 3);
        cloud = smoothstep(0.5, 0.78, fbm3(cs * 2.6 + vec3(sw * 1.8) + 3.0, 6));
        float city = step(0.86, hash13(floor(sp * 70.0))) * land * (1.0 - caps);
        emi = vec3(1.0, 0.75, 0.35) * city * 0.9 * smoothstep(0.05, -0.25, dot(nw, L));
        atmo = vec3(0.4, 0.65, 1.0);
    } else if (type == 4) {                                 // ледяная: белая / голубая / розовая (азот)
        float n = fbm3(q * 1.4, 6);
        float cr = smoothstep(0.9, 0.98, ridged(q * 2.6, 6));
        vec3 ice = pick3(v, vec3(0.92, 0.96, 1.0), vec3(0.7, 0.85, 0.98), vec3(0.97, 0.86, 0.9));
        vec3 crack = pick3(v, vec3(0.25, 0.5, 0.75), vec3(0.1, 0.3, 0.65), vec3(0.7, 0.35, 0.5));
        alb = mix(ice * 0.8, ice, n);
        alb = mix(alb, crack, cr * 0.85);
        spec = 0.5;
        atmo = ice * 0.7;
    } else if (type == 5 || type == 6) {                    // газовая: завихрённый «мрамор» без полос
        vec3 c1, c2, c3;
        gas_palette(type, seed, c1, c2, c3);
        vec3 p0 = rotY(time * 0.02 + sin(lat * 2.0 + seed * 5.0) * 0.35) * sp;   // слабый сдвиг по широте
        // 2–3 вихря: закручиваем газ вокруг их центров
        for (int k = 0; k < 3; k++) {
            float sl = -0.9 + 1.8 * fract(seed * (2.7 + float(k) * 1.9));
            float so = seed * 9.0 + float(k) * 2.1;
            vec3 cc = normalize(vec3(cos(so) * cos(sl), sin(sl), sin(so) * cos(sl)));
            float d = length(p0 - cc);
            float rr = 0.35 + 0.25 * fract(seed * (5.3 + float(k)));
            float tw = (k == 1 ? -1.0 : 1.0) * (3.2 + time * 0.08) * exp(-d * d / (rr * rr));
            float c = cos(tw), s = sin(tw);
            p0 = p0 * c + cross(cc, p0) * s + cc * dot(cc, p0) * (1.0 - c);   // поворот вокруг оси вихря
        }
        // двойное искажение пространства — газ течёт и перемешивается
        vec3 q1 = p0 * 1.5 + seed * 3.0;
        vec3 w1 = vec3(fbm3(q1, 4), fbm3(q1 + 5.2, 4), fbm3(q1 + 9.7, 4));
        vec3 q2 = p0 * 1.8 + w1 * 2.4;
        vec3 w2 = vec3(fbm3(q2 + 1.7, 4), fbm3(q2 + 8.3, 4), fbm3(q2 + 3.1, 4));
        float f = fbm3(p0 * 2.2 + w2 * 2.6, 5);
        float wisp = smoothstep(0.75, 0.95, ridged(p0 * 3.0 + w2 * 2.0, 4));      // светлые прожилки
        alb = mix(c1, c2, smoothstep(0.3, 0.72, f));
        alb = mix(alb, c3, smoothstep(0.45, 0.85, w2.x) * 0.75);
        alb = mix(alb, mix(c2, vec3(1.0), 0.4), wisp * 0.45);
        alb *= 0.88 + 0.24 * fbm3(p0 * 9.0 + w1, 3);                                 // мелкая фактура
        atmo = mix(c2, c3, 0.4) * 0.7;
    } else if (type == 7) {                                 // каменистая, кратеры
        float n = fbm3(q * 1.5, 6);
        vec3 r1 = pick3(v, vec3(0.32, 0.3, 0.29), vec3(0.35, 0.28, 0.24), vec3(0.28, 0.3, 0.33));
        alb = mix(r1, r1 * 1.7, n);
        for (int k = 0; k < 2; k++) {
            vec3 w = worley(q * (2.0 + float(k) * 2.5) + float(k) * 13.0);
            float r = 0.32 + 0.2 * w.z;
            float bowl = smoothstep(r, r * 0.6, w.x);
            float rim = smoothstep(r * 0.75, r, w.x) * smoothstep(r * 1.25, r, w.x);
            alb *= 1.0 - 0.3 * bowl;
            alb += vec3(0.12) * rim;
        }
    } else if (type == 8) {                                 // ядовитая
        float warp = fbm3(sp * 2.5 + seed + vec3(time * 0.01), 5);
        float band = 0.5 + 0.5 * sin(lat * 6.0 + warp * 4.0);
        vec3 a1 = pick3(v, vec3(0.42, 0.5, 0.08), vec3(0.55, 0.35, 0.05), vec3(0.3, 0.45, 0.15));
        vec3 a2 = pick3(v, vec3(0.85, 0.82, 0.2), vec3(0.9, 0.7, 0.2), vec3(0.6, 0.85, 0.3));
        alb = mix(a1, a2, band * 0.7 + warp * 0.3);
        emi = a1 * smoothstep(0.6, 0.85, fbm3(sp * 4.0 + seed + 2.0, 5)) * 0.35;
        atmo = a2 * 1.3;
    } else if (type == 9) {                                 // кристаллическая
        vec3 w = worley(q * 3.0);
        float edge = smoothstep(0.06, 0.0, w.y - w.x);
        vec3 facet = mix(vec3(0.35, 0.9, 0.85), vec3(0.6, 0.4, 1.0), w.z);
        alb = mix(vec3(0.08, 0.06, 0.12), facet * 0.6, 0.55);
        float glint = pow(0.5 + 0.5 * sin(time * 2.0 + w.z * 40.0), 18.0);
        emi = facet * (edge * 0.45 + glint * 0.9 * step(0.6, w.z));
        spec = 0.8;
        atmo = vec3(0.5, 0.8, 1.0) * 0.4;
    } else if (type == 10) {                                // «око» (приливный захват)
        float s = dot(nw, L);                               // не вращается: всегда к звезде
        float n = fbm3(nw * 3.0 + seed, 6);
        vec3 hot = mix(vec3(0.75, 0.32, 0.1), vec3(1.0, 0.6, 0.25), n);
        vec3 ring = mix(vec3(0.08, 0.35, 0.45), vec3(0.2, 0.5, 0.18), smoothstep(0.45, 0.6, n));
        vec3 cold = mix(vec3(0.75, 0.85, 0.95), vec3(0.95, 0.98, 1.0), n);
        alb = mix(cold, ring, smoothstep(-0.15, 0.05, s + (n - 0.5) * 0.2));
        alb = mix(alb, hot, smoothstep(0.35, 0.55, s + (n - 0.5) * 0.25));
        emi = vec3(1.0, 0.35, 0.08) * smoothstep(0.75, 0.95, s) * smoothstep(0.55, 0.8, n) * 0.6;
        spec = smoothstep(0.05, -0.05, abs(s - 0.2) - 0.15) * 0.6;
        atmo = vec3(0.6, 0.8, 1.0) * 0.5;
    } else if (type == 11) {                                // расплавленная: океан лавы, течения, острова корки
        vec3 fq = q * 1.2 + vec3(time * 0.012, 0.0, 0.0);
        float n = fbm3(fq, 6);
        float crust = smoothstep(0.52, 0.58, n);
        // течения: яркие жилы, медленно текущие по поверхности
        float flow = ridged(q * 2.2 + vec3(0.0, time * 0.025, 0.0) + fbm3(q * 1.5, 3) * 1.5, 5);
        float vein = smoothstep(0.9, 0.99, flow);
        float heat = 0.35 + 0.65 * fbm3(q * 3.5 - vec3(time * 0.02), 4);
        vec3 lava = mix(vec3(0.3, 0.03, 0.01), vec3(0.85, 0.22, 0.02), heat * heat);
        lava = mix(lava, vec3(1.0, 0.82, 0.4), vein);
        // корка: тёмный камень с раскалёнными трещинами и светящейся кромкой
        float cr = smoothstep(0.88, 0.97, ridged(q * 5.0 + 3.0, 4));
        float rim = smoothstep(0.52, 0.56, n) * smoothstep(0.6, 0.55, n);
        alb = mix(vec3(0.0), vec3(0.11, 0.08, 0.07) * (0.7 + 0.6 * fbm3(q * 6.0, 4)), crust);
        emi = lava * (1.0 - crust) * 1.05 + vec3(1.0, 0.4, 0.08) * (cr * 0.6 + rim * 1.2) * crust;
        atmo = vec3(1.0, 0.4, 0.1) * 0.9;
    } else if (type == 12) {                                // джунгли: сплошной лес, реки, туман
        float h = fbm3(q * 1.3, 6);
        float canopy = fbm3(sp * 22.0 + seed * 3.0, 4);         // кроны: мелкая «зернистость»
        float river = smoothstep(0.988, 0.998, ridged(q * 1.6 + 3.0, 4));
        vec3 fl = pick3(v, vec3(0.3, 0.07, 0.36), vec3(0.04, 0.26, 0.12), vec3(0.03, 0.2, 0.24));
        vec3 fl2 = pick3(v, vec3(0.55, 0.22, 0.6), vec3(0.22, 0.5, 0.18), vec3(0.15, 0.5, 0.45));
        alb = mix(fl, fl2, smoothstep(0.3, 0.75, h)) * (0.7 + 0.6 * canopy);
        alb = mix(alb, fl * 0.5, smoothstep(0.6, 0.75, fbm3(q * 2.5 + 8.0, 4)));   // тёмные низины
        alb = mix(alb, vec3(0.04, 0.16, 0.3), river);
        spec = river;
        vec3 cs = rotY(time * 0.01 + seed) * sp;
        cloud = smoothstep(0.58, 0.85, fbm3(cs * 4.0 + seed, 5)) * 0.55;    // туман над лесом
        emi = fl2 * 1.4 * step(0.988, hash13(floor(sp * 60.0))) * smoothstep(0.05, -0.25, dot(nw, L)) * 0.6;
        atmo = mix(fl2, vec3(0.8, 0.9, 1.0), 0.5);
    } else if (type == 13) {                                // штормовая: гигантский ураган во всё полушарие
        vec3 c = normalize(vec3(0.3, 0.25, 0.92));
        vec3 dd = sp - c;
        float dist = length(dd);
        vec3 tA = normalize(cross(c, vec3(0.0, 1.0, 0.0)));
        vec3 tB = cross(c, tA);
        float ang = atan(dot(dd, tB), dot(dd, tA));
        float arms = 0.5 + 0.5 * sin(ang * 2.0 + log(dist + 0.03) * 7.0 + time * 0.4);
        float cl = fbm3(sp * 4.0 + vec3(arms * 1.5) + seed, 5);
        float eye = smoothstep(0.06, 0.12, dist);
        float bandz = 0.5 + 0.5 * sin(asin(clamp(sp.y, -1.0, 1.0)) * 8.0 + cl * 3.0);
        float hur = smoothstep(0.9, 0.3, dist);
        float wh = mix(bandz * 0.6, smoothstep(0.45, 0.75, arms * 0.7 + cl * 0.45), hur);
        alb = mix(vec3(0.12, 0.16, 0.28), vec3(0.85, 0.9, 0.97), wh) * eye;
        alb += vec3(0.1, 0.12, 0.18) * (1.0 - eye);
        float flash = step(0.985, hash13(floor(sp * 25.0) + floor(time * 6.0))) * smoothstep(0.7, 0.2, dist);
        emi = vec3(0.7, 0.8, 1.0) * flash * 1.5;
        atmo = vec3(0.55, 0.7, 1.0) * 0.8;
    } else if (type == 14) {                                // биолюминесцентный океан
        float n = fbm3(q * 1.2, 6);
        alb = mix(vec3(0.01, 0.04, 0.12), vec3(0.03, 0.12, 0.3), n);
        spec = 1.0;
        float sw = fbm3(q * 1.5 + vec3(time * 0.02), 3);
        float glow = pow(1.0 - abs(2.0 * fbm3(q * 2.5 + vec3(sw * 2.0), 5) - 1.0), 6.0);
        vec3 gc = pick3(v, vec3(0.1, 0.9, 1.0), vec3(0.3, 1.0, 0.6), vec3(0.6, 0.4, 1.0));
        emi = gc * glow * (0.15 + 1.1 * smoothstep(0.1, -0.3, dot(nw, L)));  // ярче ночью
        atmo = gc * 0.5;
    } else if (type == 15) {                                // металлическая (искусственная?)
        float plates = step(0.5, fract(lat * 9.0)) * 0.1;
        vec3 w = worley(vec3(atan(sp.z, sp.x) * 3.0, lat * 6.0, seed * 4.0));
        float seam = smoothstep(0.04, 0.0, w.y - w.x);
        alb = vec3(0.45, 0.47, 0.5) * (0.8 + plates + 0.25 * w.z) * (1.0 - seam * 0.6);
        spec = 1.0;
        emi = vec3(0.3, 0.8, 1.0) * seam * step(0.75, w.z) * (0.6 + 0.4 * sin(time * 3.0 + w.z * 20.0));
        atmo = vec3(0.6, 0.8, 1.0) * 0.25;
    } else if (type == 16) {                                // расколотая: плиты коры над раскалённым ядром
        vec3 w = worley(q * 1.6);
        float gap = smoothstep(0.08, 0.02, w.y - w.x);
        float hole = step(w.z, 0.12);
        alb = mix(vec3(0.18, 0.16, 0.15), vec3(0.35, 0.3, 0.28), fbm3(q * 3.0, 5)) * (1.0 - max(gap, hole));
        vec3 corec = vec3(1.0, 0.45, 0.1) * (0.8 + 0.2 * sin(time * 2.0 + seed * 7.0));
        emi = corec * max(gap * 1.4, hole * 1.8);
        atmo = vec3(1.0, 0.45, 0.15) * 0.5;
    } else if (type == 17) {                                // алмазная (углеродная): чёрная с искрами
        float n = fbm3(q * 2.0, 5);
        alb = mix(vec3(0.07, 0.07, 0.09), vec3(0.24, 0.24, 0.3), n);
        spec = 0.9;
        float sp1 = hash13(floor(sp * 90.0));
        float tw = 0.5 + 0.5 * sin(time * 4.0 + sp1 * 60.0);
        emi = mix(vec3(0.85, 0.92, 1.0), vec3(1.0, 0.8, 0.95), fract(sp1 * 17.0)) * step(0.9, sp1) * pow(tw, 4.0) * 2.0;
        atmo = vec3(0.7, 0.75, 0.9) * 0.2;
    } else {                                                // зеркальная — шейдер отдельный (shade_mirror)
        alb = vec3(0.6);
        atmo = vec3(0.6, 0.65, 0.75) * 0.12;
    }
}

vec4 shade_planet(vec2 p, float rpx, int type, float seed, vec3 L, float spin) {
    float d2 = dot(p, p);
    float aa = 1.5 / rpx;
    vec4 outc = vec4(0.0);
    vec3 alb, emi, atmo; float spec, cloud;
    if (d2 < 1.0) {
        vec3 nw = vec3(p.x, -p.y, sqrt(1.0 - d2));          // нормаль (вид спереди, y вверх)
        float tilt = (seed - 0.5) * 0.7;
        vec3 sp = rotY(spin) * rotX(tilt) * nw;             // точка на сфере в системе планеты
        surface(type, sp, nw, L, seed, alb, emi, spec, cloud, atmo);
        float ndl = dot(nw, L);
        float day = smoothstep(-0.12, 0.35, ndl);
        vec3 col = alb * (0.025 + 1.05 * day);
        vec3 h = normalize(L + vec3(0.0, 0.0, 1.0));
        col += vec3(1.0, 0.95, 0.85) * pow(max(dot(nw, h), 0.0), 40.0) * spec * day * 0.6;
        col = mix(col, vec3(1.0) * (0.03 + 1.0 * day), cloud * 0.85);
        col += emi * (1.0 - cloud * 0.7);
        // атмосфера у края диска (на освещённой стороне)
        float fres = pow(1.0 - nw.z, 3.0);
        col += atmo * fres * smoothstep(-0.25, 0.4, ndl) * 0.9;
        float a = clamp((1.0 - sqrt(d2)) / aa, 0.0, 1.0);
        outc = vec4(col * a, a);
    }
    // ореол атмосферы за краем диска
    float r = sqrt(d2);
    if (r >= 1.0 - aa && type != 7) {
        vec3 nw2 = vec3(p / max(r, 1e-4) * vec2(1.0, -1.0), 0.0);
        surface(type, nw2, nw2, L, seed, alb, emi, spec, cloud, atmo);
        float lit = smoothstep(-0.3, 0.5, dot(nw2, L));
        float lim = type == 8 ? 1.75 : 1.3;                 // край квадрата (см. margin в VS)
        float halo = exp(-(r - 1.0) * (type == 8 ? 9.0 : 16.0)) * lit * step(1.0, r + aa)
                   * smoothstep(lim, 1.0 + (lim - 1.0) * 0.55, r);   // плавно в ноль до края — без обреза
        outc.rgb += atmo * halo * 0.45 * (1.0 - outc.a);
        outc.a = max(outc.a, 0.0);
    }
    return outc;
}

vec4 shade_rings(vec2 p, float tilt, float seed, vec3 L, out float front) {
    // кольца в наклонённой плоскости: на экране — эллипс, верхняя половина за планетой
    float ra = -0.35 + (seed - 0.5) * 0.5;                  // кольца почти горизонтальные
    float ca = cos(ra), sa = sin(ra);
    vec2 q = vec2(ca * p.x + sa * p.y, -sa * p.x + ca * p.y);
    float k = max(cos(tilt), 0.08);                      // насколько эллипс «сплюснут»
    float rr = length(vec2(q.x, q.y / k));
    front = q.y > 0.0 ? 1.0 : 0.0;
    if (rr < 1.35 || rr > 2.35) return vec4(0.0);
    float bands = 0.55 + 0.45 * sin(rr * 46.0 + seed * 9.0) * (0.6 + 0.4 * sin(rr * 13.0));
    float gap = smoothstep(0.02, 0.05, abs(rr - 1.92));
    float edge = smoothstep(1.35, 1.45, rr) * smoothstep(2.35, 2.2, rr);
    float dens = bands * gap * edge * 0.75;
    vec3 c1, c2, c3;
    gas_palette(5, seed, c1, c2, c3);
    vec3 col = mix(mix(c2, c3, 0.35) * 0.75, mix(c2, vec3(1.0), 0.3), bands) * 0.85;   // в тон планете
    // тень планеты на кольцах — полоса за планетой со стороны, противоположной звезде
    // мягкая: полутень по краям полосы и плавное начало у самой планеты
    vec2 Ls = normalize(vec2(L.x, -L.y) + 1e-5);
    float t = dot(p, -Ls);
    float dperp = length(p - (-Ls) * t);
    float inside = smoothstep(1.12, 0.78, dperp) * smoothstep(-0.25, 0.35, t);
    float sh = 1.0 - 0.82 * inside;
    // освещение колец плавно спадает к ночной стороне планеты (свет падает под углом)
    sh *= 0.7 + 0.3 * smoothstep(-1.5, 1.0, dot(p, Ls));
    return vec4(col * dens * sh, dens);
}

// Зеркальная планета отражает то, что вокруг неё на самом деле: туманность, звёзды, звезду
// системы. Выпуклое зеркало «видит» широко — смещение выборки до ~6 радиусов планеты.
vec3 reflect_bg(vec3 R, float rpx) {
    // в центре шара — то, что рядом, у края — всё дальше и дальше (как в ёлочной игрушке)
    float m = dot(R.xy, R.xy);
    vec2 uv = (gl_FragCoord.xy + R.xy * rpx * 7.0 * (1.0 + 5.0 * m * m)) / res;
    vec3 c = texture(bg, clamp(uv, vec2(0.001), vec2(0.999))).rgb;
    return c * 2.0 + vec3(0.02, 0.025, 0.035);                  // зеркало чуть ярче фона — иначе шар теряется
}

// металл сам по себе: серебро, светлее со стороны звезды
vec3 silver(vec3 R, vec3 L) {
    float t = dot(R, L);
    return mix(vec3(0.05, 0.055, 0.07), vec3(0.32, 0.35, 0.42), smoothstep(-0.6, 0.9, t));
}

vec3 sun_glint(vec3 R, vec3 L, float sharp) {
    float d = max(dot(R, L), 0.0);
    return vec3(1.0, 0.96, 0.9) * (smoothstep(sharp, sharp + 0.008, d) * 3.0 + pow(d, 24.0) * 0.5);
}

vec4 shade_mirror(vec2 p, float rpx, float seed, vec3 L, float spin) {
    float d2 = dot(p, p);
    float aa = 1.5 / rpx;
    float r = sqrt(d2);
    vec4 outc = vec4(0.0);
    if (d2 < 1.0) {
        vec3 nw = vec3(p.x, -p.y, sqrt(1.0 - d2));
        vec3 col;
        // идеально гладкий шар-зеркало
        vec3 R = reflect(vec3(0.0, 0.0, -1.0), nw);
        col = reflect_bg(R, rpx) + silver(R, L) * 0.8 + sun_glint(R, L, 0.982);
        float fres = pow(1.0 - nw.z, 3.0);
        col = mix(col, col * 1.4 + vec3(0.12, 0.14, 0.18), fres);   // края светлее (Френель)
        float a = clamp((1.0 - r) / aa, 0.0, 1.0);
        outc = vec4(col * a, a);
    }
    // тонкий светлый ободок — граница зеркала видна даже на тёмном фоне
    float rim = exp(-abs(r - 1.0) * rpx * 0.9) * 0.35;
    float lit = 0.55 + 0.45 * smoothstep(-0.6, 0.6, dot(normalize(vec2(p.x, -p.y) + 1e-4), normalize(L.xy + 1e-4)));
    outc.rgb += vec3(0.75, 0.82, 0.95) * rim * lit * (1.0 - outc.a * 0.5);
    outc.a = max(outc.a, rim * lit * 0.6);
    return outc;
}

// Кристаллический пояс: разрушенная планета — остаток ядра и кольцо из светящихся осколков.
vec4 over(vec4 top, vec4 under) { return top + under * (1.0 - top.a); }

vec4 shade_belt(vec2 p, float rpx, float tilt, float seed, vec3 L, float spin) {
    float ra = -0.3 + (seed - 0.5) * 0.6;
    float ca = cos(ra), sa = sin(ra);
    vec2 q = vec2(ca * p.x + sa * p.y, -sa * p.x + ca * p.y);
    float k = clamp(cos(tilt) * 1.35, 0.15, 1.0);
    vec2 qq = vec2(q.x, q.y / k);
    float rr = length(qq);
    float ang = atan(qq.y, qq.x);
    float pulse = 0.8 + 0.2 * sin(time * 1.1 + seed * 13.0);
    vec3 c1 = vec3(0.35, 0.95, 1.0), c2 = vec3(0.75, 0.55, 1.0);
    vec4 back = vec4(0.0), front = vec4(0.0);
    // пыль и мелкие обломки: внутренние орбиты быстрее
    float om = 0.3 / pow(max(rr, 0.6), 1.5);
    float a2 = ang - om * time;
    float band = smoothstep(0.8, 1.05, rr) * smoothstep(2.4, 2.0, rr);
    float dn = fbm3(vec3(cos(a2) * rr * 3.0, sin(a2) * rr * 3.0, rr * 7.0 + seed * 5.0), 5);
    float stripes = 0.6 + 0.4 * sin(rr * 34.0 + seed * 7.0);
    float dust = band * smoothstep(0.3, 0.75, dn) * stripes;
    float grit = step(0.93, hash13(vec3(floor(a2 * 60.0 * rr), floor(rr * 40.0), seed * 3.0))) * band;
    vec4 dc = vec4(mix(c1, c2, dn) * (dust * 0.5 + grit * 0.7) * pulse, dust * 0.4 + grit * 0.3);
    if (q.y > 0.0) front = dc; else back = dc;
    // осколки — кристаллы в ячейках полярной сетки
    const float R0 = 0.95, RW = 0.14;
    float row = floor((rr - R0) / RW);
    float minpx = 1.3 / rpx;
    for (int dr = -1; dr <= 1; dr++) {
        float ri = row + float(dr);
        if (ri < 0.0 || ri > 9.0) continue;
        float rc = R0 + (ri + 0.5) * RW;
        float nA = floor(6.2831 * rc / 0.15);
        float cell = 6.2831 / nA;
        float omr = 0.3 / pow(rc, 1.5);
        float ar = ang - omr * time;
        for (int da = -1; da <= 1; da++) {
            float ci = floor(ar / cell) + float(da);
            float cw = mod(ci, nA);
            vec3 h = hash33(vec3(cw, ri, seed * 17.0));
            if (h.x < 0.3 + 0.4 * abs(rc - 1.6)) continue;      // гуще в середине пояса
            float sa2 = (ci + 0.2 + 0.6 * h.y) * cell + omr * time;
            float sr = rc + (h.z - 0.5) * RW * 0.6;
            vec2 cq = vec2(cos(sa2) * sr, sin(sa2) * sr * k);
            vec2 d = q - cq;
            float rot = h.y * 6.2831 + time * (h.z - 0.5) * 1.2;
            float cr = cos(rot), sr2 = sin(rot);
            vec2 e = vec2(cr * d.x + sr2 * d.y, -sr2 * d.x + cr * d.y);
            float sz = max(0.02 + 0.055 * pow(h.z * h.x, 2.0), minpx);
            float el = 1.5 + 1.2 * h.z;
            float dia = abs(e.x) / sz + abs(e.y) / (sz * el);
            if (dia >= 1.0 + 1.5 / (sz * rpx)) continue;
            // грани: у каждой своя «нормаль», свет — от звезды
            vec2 fs = vec2(e.x >= 0.0 ? 1.0 : -1.0, e.y >= 0.0 ? 1.0 : -1.0);
            vec2 fn2 = vec2(cr * fs.x - sr2 * fs.y, sr2 * fs.x + cr * fs.y);
            vec2 fn = vec2(ca * fn2.x - sa * fn2.y, sa * fn2.x + ca * fn2.y);
            vec3 nrm = normalize(vec3(fn.x * 0.7, -fn.y * 0.7, 0.75));
            float lit = max(dot(nrm, L), 0.0);
            vec3 cc = mix(c1, c2, h.y);
            float glint = pow(0.5 + 0.5 * sin(time * 2.2 + h.x * 50.0), 24.0);
            float rim = smoothstep(0.6, 1.0, dia);
            vec3 col = cc * (0.35 + 1.0 * lit) + cc * rim * 0.6 + vec3(1.0) * glint * 1.4 * lit;
            col *= pulse;
            float a = clamp((1.0 - dia) * sz * rpx / 1.5, 0.0, 1.0);
            vec4 sc = vec4(col * a, a);
            if (cq.y > 0.0) front = over(sc, front); else back = over(sc, back);
        }
    }
    // мягкое свечение пояса
    float glow = exp(-abs(rr - 1.55) * 2.2) * 0.2 * pulse * smoothstep(0.7, 1.0, rr);
    vec4 gl = vec4(mix(c1, c2, 0.4) * glow, glow * 0.6);
    return over(front, over(back, gl));                    // только пояс, без ядра
}

// Разрушающаяся ледяная планета (белая звезда): ледяная кора расколота на плиты, в трещинах и
// на месте выпавших плит — светящийся голубым глубинный лёд, край «обкусан», вокруг дрейфуют
// ледяные обломки. Сухой лёд испаряется и уходит хвостом от звезды — его несёт звёздный ветер.
vec4 shade_ice_crumble(vec2 p, float rpx, float seed, vec3 L, float spin) {
    float aa = 1.5 / rpx;
    vec3 glow = vec3(0.35, 0.78, 1.0), glow2 = vec3(0.75, 0.95, 1.0);
    vec2 Ls = normalize(vec2(L.x, -L.y) + 1e-4);          // к звезде на экране (y вниз)
    vec2 W = -Ls;                                          // звёздный ветер — от звезды
    vec2 Wp = vec2(-W.y, W.x);
    float r = length(p);
    float ang = atan(p.y, p.x);
    // выбитые куски по краю
    float bite = smoothstep(0.55, 0.8, fbm3(vec3(cos(ang - spin * 0.3) * 2.0, sin(ang - spin * 0.3) * 2.0, seed * 5.0), 4));
    float rad = 1.0 - 0.15 * bite;
    vec4 body = vec4(0.0);
    if (r < rad + aa) {
        float d2 = min(dot(p, p), 0.999);
        vec3 nw = vec3(p.x, -p.y, sqrt(1.0 - d2));
        vec3 sp = rotY(spin) * rotX(0.3) * nw;
        vec3 wq = sp * 2.2 + seed * 7.0 + (vec3(fbm3(sp * 2.0, 3), fbm3(sp * 2.0 + 4.0, 3), 0.0) - 0.5) * 0.9;
        vec3 w = worley(wq);                                // ледяные плиты
        float gap = smoothstep(0.06, 0.012, w.y - w.x);     // трещины между плитами
        float lost = step(w.z, 0.12);                       // выпавшие плиты — видно глубину
        float rift = smoothstep(0.93, 0.988, ridged(sp * 1.4 + seed * 3.0, 4));
        float n = fbm3(sp * 4.0 + seed, 5);
        float frost = fbm3(sp * 9.0 + seed * 2.0, 4);       // иней и наледь
        vec3 ice = mix(vec3(0.55, 0.68, 0.8), vec3(0.88, 0.95, 1.0), n) * (0.8 + 0.35 * w.z);
        ice = mix(ice, vec3(0.97, 0.99, 1.0), smoothstep(0.55, 0.8, frost) * 0.6);
        float ndl = dot(nw, L);
        float day = smoothstep(-0.12, 0.35, ndl);
        float open_ = max(max(gap, lost), rift);
        vec3 col = ice * (0.04 + day) * (1.0 - open_);
        // блик на льду
        vec3 hv = normalize(L + vec3(0.0, 0.0, 1.0));
        col += vec3(0.9, 0.96, 1.0) * pow(max(dot(nw, hv), 0.0), 40.0) * 0.6 * (1.0 - open_);
        // глубинный лёд светится голубым (сильнее в тени)
        float pulse = 0.8 + 0.2 * sin(time * 1.7 + w.z * 30.0);
        vec3 deep = mix(vec3(0.03, 0.12, 0.3), glow, 0.35 + 0.65 * n);
        col += deep * (gap * 0.9 + lost * 0.7 + rift * 1.3) * pulse * (0.55 + 0.45 * (1.0 - day));
        col += glow2 * smoothstep(rad - 0.12, rad, r) * bite * 0.5;      // скол по краю
        col += vec3(0.6, 0.8, 1.0) * pow(1.0 - nw.z, 3.0) * 0.22 * (0.4 + day);  // атмосферная дымка
        float a = clamp((rad - r) / aa, 0.0, 1.0);
        body = vec4(col * a, a);
    }
    // хвост сухого льда: широкая газовая струя от звезды + тонкие прожилки
    float u = dot(p, W);
    float v = dot(p, Wp);
    float bend = 0.06 * u * u;                              // слегка загибается (планета движется)
    v -= bend;
    float wid = 0.85 + 0.4 * max(u, 0.0);
    float lenk = tail_len;
    float along = smoothstep(-0.4, 0.7, u) * exp(-max(u, 0.0) / (lenk * 0.6)) * smoothstep(lenk, lenk * 0.5, u);
    float across = exp(-pow(v / wid, 2.0) * 1.6);
    float flow = fbm3(vec3(v / wid * 3.0, u * 0.7 - time * 0.35 * debris_speed, seed * 3.0), 4);
    float streak = fbm3(vec3(v / wid * 11.0, u * 0.25 - time * 0.5 * debris_speed, seed * 5.0 + 2.0), 3);
    float gas = along * across * (0.45 + 0.75 * flow) * (0.75 + 0.6 * smoothstep(0.55, 0.85, streak));
    // кома: дымка вокруг планеты, плотнее с подветренной стороны
    float coma = exp(-max(r - 0.95, 0.0) * 3.2) * (0.35 + 0.65 * smoothstep(-0.8, 0.8, u)) * step(rad - aa, r);
    vec3 gc = mix(vec3(0.92, 0.97, 1.0), vec3(0.5, 0.72, 1.0), smoothstep(0.0, lenk, u));
    float ga = clamp(gas * 0.8 + coma * 0.4, 0.0, 1.0);
    vec4 tail = vec4(gc * (gas * 1.25 + coma * 0.6), ga * 0.7);
    // снежинки в хвосте — уносятся ветром
    vec4 fl = vec4(0.0);
    for (int i = 0; i < 16; i++) {
        float fi = float(i);
        vec3 h = hash33(vec3(fi, seed * 17.0, 1.3));
        float ph = fract(time * debris_speed * (0.05 + 0.04 * h.x) + h.y);
        float fu = 0.6 + ph * lenk * 0.9;
        float fv = (h.z - 0.5) * (0.8 + 0.33 * fu) * 1.1 + 0.06 * fu * fu;
        vec2 c = W * fu + Wp * fv;
        float sz = (0.035 + 0.035 * h.x) * (1.0 - 0.5 * ph);
        float d = length(p - c) / max(sz, 1.2 / rpx);
        float fa = exp(-d * d * 1.5) * smoothstep(1.0, 0.6, ph) * smoothstep(0.0, 0.1, ph);
        fl = over(vec4(vec3(0.9, 0.97, 1.0) * fa, fa), fl);
    }
    // ледяные обломки: отходят от планеты, ветер сносит их в сторону хвоста
    vec4 fr = vec4(0.0);
    for (int i = 0; i < 22; i++) {
        float fi = float(i);
        vec3 h = hash33(vec3(fi, seed * 13.0, 3.7));
        float jet = floor(h.x * 3.0);
        float dirA = seed * 6.28 + jet * 2.1 + (h.y - 0.5) * 0.9 + spin * 0.3;
        bool slab = fi < 5.0;                               // крупные льдины
        float life = slab ? 10.0 + 4.0 * h.z : 4.0 + 3.0 * h.z;
        float ph = fract(time * debris_speed / life + h.y * 7.0);
        float dist = slab ? 0.92 + ph * 0.7 : 0.88 + ph * (1.1 + 0.4 * h.x);
        if (slab) dirA = seed * 4.0 + fi * 1.25 + (h.y - 0.5) * 0.5;
        vec2 dir = vec2(cos(dirA), sin(dirA));
        vec2 c = dir * dist + W * ph * ph * (slab ? 0.5 : 1.6);   // снос ветром
        float sz = slab ? (0.13 + 0.07 * h.z) * (1.0 - 0.3 * ph) : (0.04 + 0.07 * h.z) * (1.0 - 0.45 * ph);
        float fade = smoothstep(1.0, 0.7, ph) * smoothstep(0.0, 0.06, ph);
        vec2 d = p - c;
        // испарение с обломка — тонкая струйка по ветру
        float al = dot(d, W);
        float pe = abs(dot(d, Wp));
        float tl = 0.25 + 0.5 * ph;
        float trail = step(0.0, al) * smoothstep(tl, 0.0, al) * exp(-pe / max(sz * 0.6, 1.0 / rpx));
        fr = over(vec4(vec3(0.75, 0.9, 1.0) * trail * 0.35 * fade, trail * 0.18 * fade), fr);
        float rot = h.x * 6.28 + time * (h.y - 0.5) * 2.0;
        float cr = cos(rot), sr = sin(rot);
        vec2 e = vec2(cr * d.x + sr * d.y, -sr * d.x + cr * d.y);
        float ea = atan(e.y, e.x);
        float lump = 0.55 + 0.6 * fbm3(vec3(cos(ea) * 1.4, sin(ea) * 1.4, h.x * 9.0 + fi), 3);  // угловатая льдина
        float q = length(e) / (sz * lump);
        if (q < 1.0 + 1.5 / (sz * rpx)) {
            float a = clamp((1.0 - q) * sz * rpx / 1.5, 0.0, 1.0) * fade;
            vec2 nn = normalize(d + 1e-5);
            float lit = 0.15 + 0.85 * max(dot(nn, Ls), 0.0);
            vec3 col = vec3(0.78, 0.88, 0.98) * lit + glow * 0.25 * smoothstep(0.3, 1.0, q);
            fr = over(vec4(col * a, a), fr);
        }
    }
    return over(fr, over(body, over(fl, tail)));
}

// Реликвия: золотая двойная пирамида (тетраэдр сверху и его зеркало снизу), медленно
// вращается вокруг своей вертикальной оси, светится. p — в полувысотах реликвии.
vec4 shade_relic(vec2 p, float rpx, float seed, vec3 L, float spin) {
    vec3 gold = vec3(1.0, 0.78, 0.25), hot = vec3(1.0, 0.93, 0.62);
    mat3 R = rotX(0.32) * rotY(spin);                   // лёгкий наклон к зрителю + вращение
    vec3 T = R * vec3(0.0, 1.0, 0.0), B = R * vec3(0.0, -1.0, 0.0);
    vec3 E[3];
    for (int i = 0; i < 3; i++) {
        float a = float(i) * 2.0943951;
        E[i] = R * vec3(0.62 * cos(a), 0.0, 0.62 * sin(a));
    }
    vec2 q = vec2(p.x, -p.y);
    float pulse = 0.8 + 0.2 * sin(time * 2.2 + seed * 20.0);
    vec4 face = vec4(0.0);
    float best = -1e9;
    for (int f = 0; f < 6; f++) {
        int i = f % 3;
        int j = (i + 1) % 3;
        vec3 a = f < 3 ? T : B;
        vec3 b = E[i], c = E[j];
        vec3 n = normalize(cross(b - a, c - a));
        if (dot(n, a + b + c) < 0.0) n = -n;               // наружу (фигура вокруг начала координат)
        if (n.z <= 0.0) continue;                           // грань смотрит от нас
        vec2 A = a.xy, Bv = b.xy, C = c.xy;
        float o = sign((Bv.x - A.x) * (C.y - A.y) - (Bv.y - A.y) * (C.x - A.x));
        float e0 = o * ((Bv.x - A.x) * (q.y - A.y) - (Bv.y - A.y) * (q.x - A.x)) / max(length(Bv - A), 1e-4);
        float e1 = o * ((C.x - Bv.x) * (q.y - Bv.y) - (C.y - Bv.y) * (q.x - Bv.x)) / max(length(C - Bv), 1e-4);
        float e2 = o * ((A.x - C.x) * (q.y - C.y) - (A.y - C.y) * (q.x - C.x)) / max(length(A - C), 1e-4);
        float m = min(e0, min(e1, e2));
        if (m > best) {
            best = m;
            float lit = 0.25 + 0.75 * max(dot(n, L), 0.0);
            float edge = exp(-max(m, 0.0) * rpx / 1.4);      // светящиеся рёбра
            vec3 col = gold * lit * 0.9 + hot * edge * 0.85 + gold * 0.22 * pulse;
            if (f >= 3) col *= 0.8;                          // нижняя половина чуть темнее
            float al = clamp(m * rpx / 1.2 + 0.5, 0.0, 1.0);
            face = vec4(col * al, al);
        }
    }
    float r = length(p * vec2(1.5, 1.0));
    float halo = (exp(-r * 1.3) * 0.7 + exp(-r * 3.5) * 0.6) * pulse;
    vec4 g = vec4(vec3(1.0, 0.7, 0.2) * halo, halo * 0.5);
    return over(face, g);
}

vec4 shade_asteroid(vec2 p, float rpx, float seed, vec3 L, float spin, bool hyd) {
    // hyd: источник водорода — тёмная фиолетовая глыба со светящимися прожилками и ореолом;
    // иначе — обычный голубоватый камень без свечения
    vec3 glowc = vec3(0.62, 0.38, 1.0);                         // в тон значку водорода
    float pulse = hyd ? 0.75 + 0.25 * sin(time * 1.6 + seed * 20.0) : 0.0;
    float c = cos(spin), s = sin(spin);
    vec2 q = vec2(c * p.x - s * p.y, s * p.x + c * p.y);           // кувыркается
    float ang = atan(q.y, q.x);
    vec3 dir = vec3(cos(ang), sin(ang), seed * 7.0);
    float rad = 0.55 + 0.45 * smoothstep(0.2, 0.8, fbm3(dir * 1.2 + seed * 5.0, 4));  // неровная глыба
    float r = length(q);
    if (rpx < 3.0) {
        // издалека — крошечный камень того же цвета, что и вблизи (освещённая сторона + тень),
        // а не светящаяся точка; у водородного — слабый фиолетовый ореол
        float dpx = length(p) * rpx;
        float rr = max(rpx * 0.85, 0.9);
        float core = clamp(rr - dpx + 0.5, 0.0, 1.0);
        vec2 l2 = normalize(vec2(L.x, -L.y) + 1e-4);
        float lit = 0.35 + 0.65 * clamp(0.5 + 0.5 * dot(normalize(p + 1e-4), l2) * smoothstep(0.3, 1.5, dpx), 0.0, 1.0);
        vec3 alb = hyd ? vec3(0.34, 0.27, 0.45) : vec3(0.36, 0.46, 0.6);
        float halo = hyd ? exp(-dpx / 2.0) * 0.3 * pulse : 0.0;
        vec3 col = alb * lit * core + glowc * halo * (1.0 - core);
        return vec4(col, clamp(core + halo * 0.8, 0.0, 1.0));
    }
    float aa = 1.5 / rpx;
    float halo = exp(-max(r - rad, 0.0) * 3.5) * 0.35 * pulse * step(rad, r + aa);
    if (r > rad + aa) return vec4(glowc * halo, halo * 0.8);
    float a = clamp((rad - r) / aa, 0.0, 1.0);
    vec2 u = q / rad;
    float z = sqrt(max(1.0 - dot(u, u), 0.0));
    vec3 n = normalize(vec3(u, z * 0.9));
    float e = 0.04;
    float h0 = fbm3(vec3(u * 2.6, seed * 3.0), 5);
    float hx = fbm3(vec3((u + vec2(e, 0.0)) * 2.6, seed * 3.0), 5);
    float hy = fbm3(vec3((u + vec2(0.0, e)) * 2.6, seed * 3.0), 5);
    n = normalize(n + vec3(h0 - hx, h0 - hy, 0.0) * 6.0);
    vec2 l2 = vec2(c * L.x + s * L.y, -s * L.x + c * L.y);
    vec3 Lr = normalize(vec3(l2.x, -l2.y, L.z));
    float ndl = max(dot(vec3(n.x, -n.y, n.z), Lr), 0.0);
    vec3 alb = hyd ? mix(vec3(0.2, 0.15, 0.28), vec3(0.42, 0.34, 0.52), h0)
                   : mix(vec3(0.24, 0.32, 0.44), vec3(0.5, 0.62, 0.78), h0);
    vec3 col = alb * (0.08 + 1.0 * ndl);
    if (!hyd) return vec4(col * a, a);
    // светящиеся прожилки и кристаллы водорода
    float vein = smoothstep(0.93, 0.985, 1.0 - abs(2.0 * fbm3(vec3(u * 2.2, seed * 9.0), 4) - 1.0));
    vec3 w = worley(vec3(u * 3.5, seed * 5.0));
    float cryst = smoothstep(0.16, 0.03, w.x) * step(0.75, w.z);
    col += glowc * (vein * 1.3 + cryst * 1.1) * pulse;
    col += glowc * 0.18 * pulse * (1.0 - ndl) * smoothstep(0.0, 0.9, length(u));  // свечение по краю (ночная сторона)
    return vec4(col * a + glowc * halo * (1.0 - a), max(a, halo * 0.8));
}

void main() {
    float rpx = v_geo.z;
    int type = int(v_kind.x + 0.5);
    float seed = v_kind.y;
    vec2 ld = vec2(cos(v_kind.z), sin(v_kind.z));                  // к звезде, экран (y вниз)
    // 2D: свет чуть со стороны зрителя; 3D: настоящее направление (за планетой — ночная сторона)
    vec3 L = v_lz > 1.5 ? normalize(vec3(ld.x, -ld.y, 0.45))
                        : vec3(vec2(ld.x, -ld.y) * sqrt(max(1.0 - v_lz * v_lz, 0.0)), v_lz);
    if (type == 20 || type == 22) { frag = shade_asteroid(v_p, rpx, seed, L, v_geo.w, type == 20); return; }
    if (type == 21) { frag = shade_ice_crumble(v_p, rpx, seed, L, v_geo.w); return; }
    if (type == 23) { frag = shade_relic(v_p, rpx, seed, L, v_geo.w); return; }
    if (type == 18) { frag = shade_mirror(v_p, rpx, seed, L, v_geo.w); return; }
    if (type == 19) { frag = shade_belt(v_p, rpx, max(v_kind.w, 1.1), seed, L, v_geo.w); return; }
    float spin = v_geo.w;
    vec4 pl = shade_planet(v_p, rpx, type, seed, L, spin);
    if (v_kind.w > 0.0) {
        float front;
        vec4 rg = shade_rings(v_p, v_kind.w, seed, L, front);
        if (front > 0.5) pl = rg + pl * (1.0 - rg.a);               // кольца перед планетой
        else pl = pl + rg * (1.0 - pl.a);                           // за планетой
    }
    frag = pl;
}
"""


class PlanetRenderer:
    """Рисует все планеты и астероиды одним вызовом (по экземпляру на объект).

    keep — функция, которой отдаются ресурсы видеокарты (GPUDisplay._keep: освобождаются при
    пересоздании окна). Без неё ресурсы живут, пока жив объект."""

    def __init__(self, ctx, keep=None) -> None:
        import moderngl
        keep = keep or (lambda o: o)
        self.ctx = ctx
        self.mgl = moderngl
        self.keep = keep
        self.prog = keep(ctx.program(vertex_shader=VS, fragment_shader=FS))
        quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4")
        self.quad = keep(ctx.buffer(quad.tobytes()))
        self.inst = keep(ctx.buffer(reserve=9 * 4 * MAX_ITEMS, dynamic=True))
        self.vao = keep(ctx.vertex_array(self.prog, [(self.quad, "2f", "in_pos"),
                                                     (self.inst, "4f 4f 1f/i", "a_geo", "a_kind", "a_lz")]))
        self.bg_tex = None

    def _background(self, size) -> None:
        """Копия уже нарисованного (туманность, звёзды, звезда) — её отражает зеркальная планета."""
        size = (int(size[0]), int(size[1]))
        if self.bg_tex is None or self.bg_tex.size != size:
            if self.bg_tex is not None:
                self.bg_tex.release()
            self.bg_tex = self.ctx.texture(size, 3)
            self.bg_tex.filter = (self.mgl.LINEAR, self.mgl.LINEAR)
        self.ctx.copy_framebuffer(self.bg_tex, self.ctx.screen)
        self.bg_tex.use(location=0)

    def draw(self, items, size, time_s: float) -> None:
        """items: [(cx, cy, r_px, spin, вид, зерно, угол на звезду, наклон колец[, z света]), ...] (пиксели)."""
        if not items:
            return
        if any(int(it[4]) == MIRROR for it in items):
            self._background(size)
        # 8 чисел — 2D-карта; 9-е (z направления на звезду) передаёт только 3D
        data = np.array([it if len(it) == 9 else (*it, 2.0) for it in items[:MAX_ITEMS]], dtype="f4")
        self.inst.write(data.tobytes())
        prog = self.prog
        prog["res"] = (float(size[0]), float(size[1]))
        if "time" in prog:
            prog["time"] = float(time_s % 3600.0)          # без потери точности за долгую игру
        if "bg" in prog:
            prog["bg"] = 0
        if "debris_speed" in prog:
            prog["debris_speed"] = float(config.CRUMBLING_DEBRIS_SPEED)
        if "tail_len" in prog:
            prog["tail_len"] = float(TAIL_LENGTH)
        ctx = self.ctx
        ctx.screen.use()
        ctx.viewport = (0, 0, int(size[0]), int(size[1]))
        ctx.enable(self.mgl.BLEND)
        ctx.blend_func = self.mgl.ONE, self.mgl.ONE_MINUS_SRC_ALPHA
        self.vao.render(self.mgl.TRIANGLE_STRIP, instances=len(data))
        ctx.disable(self.mgl.BLEND)


def planet_item(system, index: int, planet, cam, star_screen, time_s: float):
    """Экземпляр шейдера для планеты игры (или None, если вид неизвестен)."""
    typ = KIND_TO_TYPE.get(planet.kind.name)
    if typ is None:
        return None
    sx, sy = cam.world_to_screen(planet.x, planet.y)
    sd = SAME_LOOK.get(typ, seed01("planet", index, system.seed))
    r = planet.radius * cam.zoom
    tilt = 0.0
    if typ == GAS:
        tilt = RING_TILT
    elif typ == BELT:
        r /= BELT_SPAN
        tilt = BELT_TILT
    light = math.atan2(star_screen[1] - sy, star_screen[0] - sx)
    return (sx, sy, r, time_s * (0.1 + 0.15 * sd), typ, sd, light, tilt)


def asteroid_item(system, asteroid, cam, star_screen, time_s: float):
    typ = ASTEROID if system.kind in config.HYDROGEN_ASTEROID_SYSTEMS else ROCK
    sx, sy = cam.world_to_screen(asteroid.x, asteroid.y)
    sd = seed01("ast", asteroid.index, system.seed)
    light = math.atan2(star_screen[1] - sy, star_screen[0] - sx)
    return (sx, sy, asteroid.radius * cam.zoom * ASTEROID_SCALE, time_s * (sd - 0.5) * 1.2 + sd * 6.0,
            typ, sd, light, 0.0)


def system_items(system, cam, size, time_s: float) -> list:
    """Все видимые (в открытых секторах и на экране) планеты и астероиды системы."""
    w, h = size
    star_screen = cam.world_to_screen(system.star.x, system.star.y)
    index = {id(p): i for i, p in enumerate(system.planets)}
    items = []
    for a in system.visible_asteroids:
        it = asteroid_item(system, a, cam, star_screen, time_s)
        m = it[2] * 2.2 + 3
        if -m < it[0] < w + m and -m < it[1] < h + m:
            items.append(it)
    for p in system.visible_planets:
        it = planet_item(system, index[id(p)], p, cam, star_screen, time_s)
        if it is None:
            continue
        m = it[2] * (5.5 if it[4] == ICE_CRUMBLE else 3.0) + 3
        if -m < it[0] < w + m and -m < it[1] < h + m:
            back, front = relic_items(system, index[id(p)], p, cam, star_screen, time_s)
            items.extend(back)                  # реликвии за планетой (верхняя половина орбиты)
            items.append(it)
            items.extend(front)
    return items


def relic_items(system, index: int, planet, cam, star_screen, time_s: float):
    """Реликвии планеты — двойные пирамиды, висят у планеты на своих местах (RELIC_ANGLES), вокруг
    не вращаются: только кружатся вокруг своей оси и чуть покачиваются. (за планетой, перед ней)."""
    front = []
    n = len(getattr(planet, "relics", ()) or ())
    if not n:
        return [], front
    sx0, sy0 = cam.world_to_screen(planet.x, planet.y)
    dist = planet.radius * RELIC_DISTANCE * cam.zoom
    size = planet.radius * RELIC_SIZE * cam.zoom
    for i in range(n):
        ang = math.radians(RELIC_ANGLES[i % len(RELIC_ANGLES)] + 360.0 * (i // len(RELIC_ANGLES)) / n)
        sd = seed01("relic", index, i, system.seed)
        bob = math.sin(time_s * 1.1 + sd * 6.28) * size * 0.18
        sx, sy = sx0 + math.cos(ang) * dist, sy0 + math.sin(ang) * dist + bob
        light = math.atan2(star_screen[1] - sy, star_screen[0] - sx)
        front.append((sx, sy, size, time_s * RELIC_SPIN + sd * 6.28, RELIC, sd, light, 0.0))
    return [], front


class Bodies:
    """Планеты и астероиды текущей системы на видеокарте (создаётся вместе с окном)."""

    def __init__(self, display) -> None:
        self.display = display
        self.renderer = PlanetRenderer(display.ctx, display._keep)

    def draw(self, system, cam, time_s: float) -> None:
        size = self.display.size
        self.renderer.draw(system_items(system, cam, size, time_s), size, time_s)
