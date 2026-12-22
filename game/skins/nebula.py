"""Скин «Туманность»: живые звёзды и туманности, считаются на видеокарте (шейдер).

Алгоритм тот же, что в отдельном генераторе tools/star_nebula.py: шумовые текстуры +
искажение пространства. Картинка чёткая на любом зуме, анимация зациклена с периодом
config.NEBULA_PERIOD секунд (звезда — за config.STAR_ANIM_PERIOD).

Внешний вид каждого типа звезды задаётся «стилем» в STYLES (ниже):
  * nebula_mode — 0: спиральные вихри, 1: облачная туманность без вихрей, 2: без туманности;
  * star_mode   — 0: обычная звезда с «кипящей» поверхностью, 1: чёрный диск с ореолом,
                  2: раскалённый белый диск, вокруг — чёрный ореол (поглощает свет туманности и звёзд);
  * halo2       — второй, отдельный ореол вокруг звезды (радиус и ширина в радиусах звезды);
  * halo        — кольцевая расплывчатая туманность вокруг звезды (наклонный эллипс);
  * spikes      — лучи-блики через звезду (как от яркого солнца в объективе);
  * палитры поверхности, короны, туманности и кольца.
Яркость туманности = config.NEBULA_BRIGHTNESS × nebula_brightness из config.STAR_TYPES.
"""
from __future__ import annotations

import math

import numpy as np

from .. import config
from .base import Skin

TEX = 512


def _stops(*pairs):
    """Ровно 5 опорных точек градиента (лишние — повтором последней)."""
    pairs = list(pairs)
    while len(pairs) < 5:
        pairs.append(pairs[-1])
    return pairs


STYLES = {
    # Жёлтая (домашняя): как голубая — звезда с короной и облачная туманность без вихрей, —
    # только золотая: тёплый жёлто-белый диск, облака янтаря и мёда с персиковым отливом.
    "home": dict(
        surface=_stops((0.0, (0.95, 0.5, 0.08)), (0.4, (1.3, 0.85, 0.25)), (0.75, (1.7, 1.3, 0.55)),
                       (1.0, (2.0, 1.75, 1.0))),
        rim=(1.0, 0.86, 0.5), corona=(1.0, 0.72, 0.3), bloom=(1.0, 0.62, 0.25),
        nebula=_stops((0.0, (1.0, 0.92, 0.6)), (0.3, (1.0, 0.76, 0.3)), (0.6, (1.0, 0.56, 0.2)),
                      (0.82, (0.95, 0.5, 0.42)), (1.0, (1.0, 0.8, 0.4))),
        nebula_mode=1,
    ),
    # Прежняя домашняя (вихри, переливы от оранжевого к бирюзовому) — на случай, если вернём.
    "home_swirl": dict(
        surface=_stops((0.0, (0.7, 0.18, 0.02)), (0.35, (1.0, 0.5, 0.08)), (0.65, (1.0, 0.78, 0.3)),
                       (1.0, (1.0, 0.93, 0.7))),
        rim=(1.0, 0.82, 0.45), corona=(1.0, 0.62, 0.24), bloom=(1.0, 0.55, 0.28),
        nebula=_stops((0.0, (1.0, 0.62, 0.22)), (0.3, (0.95, 0.3, 0.42)), (0.55, (0.62, 0.24, 0.85)),
                      (0.8, (0.22, 0.42, 0.95)), (1.0, (0.1, 0.7, 0.8))),
        nebula_mode=0,
    ),
    # Белая: как голубая (неоновая звезда, облачная туманность без вихрей), только белая —
    # холодно-белый диск, жемчужно-серебристые облака с лёгким голубым и сиреневым отливом.
    "white": dict(
        surface=_stops((0.0, (0.9, 0.95, 1.1)), (0.4, (1.5, 1.58, 1.75)), (0.75, (2.1, 2.15, 2.3)),
                       (1.0, (2.6, 2.6, 2.7))),
        rim=(0.95, 0.97, 1.0), corona=(0.85, 0.9, 1.0), bloom=(0.7, 0.75, 0.9),
        nebula=_stops((0.0, (0.95, 0.97, 1.0)), (0.3, (0.78, 0.82, 0.92)), (0.6, (0.6, 0.63, 0.75)),
                      (0.82, (0.68, 0.64, 0.8)), (1.0, (0.62, 0.74, 0.82))),
        nebula_mode=1,
    ),
    # Голубая: неоновая звезда и облачная туманность без вихрей.
    "blue": dict(
        surface=_stops((0.0, (0.0, 0.1, 0.55)), (0.4, (0.0, 0.38, 1.0)), (0.75, (0.1, 0.68, 1.0)),
                       (1.0, (0.45, 0.92, 1.0))),
        rim=(0.55, 0.88, 1.0), corona=(0.2, 0.62, 1.0), bloom=(0.12, 0.45, 1.0),
        nebula=_stops((0.0, (0.35, 0.95, 1.0)), (0.3, (0.1, 0.65, 1.0)), (0.6, (0.18, 0.38, 1.0)),
                      (0.82, (0.42, 0.3, 0.95)), (1.0, (0.1, 0.8, 0.85))),
        nebula_mode=1,
    ),
    # Квантовая: насыщенная пурпурная звезда и большое наклонное кольцо.
    "purple": dict(
        surface=_stops((0.0, (0.26, 0.0, 0.4)), (0.4, (0.55, 0.02, 0.82)), (0.75, (0.78, 0.12, 1.0)),
                       (1.0, (0.95, 0.48, 1.0))),
        rim=(0.95, 0.55, 1.0), corona=(0.75, 0.2, 0.98), bloom=(0.6, 0.12, 0.9),
        nebula=_stops((0.0, (0.95, 0.6, 1.0)), (0.3, (0.8, 0.3, 1.0)), (0.6, (0.55, 0.2, 0.92)),
                      (0.82, (0.75, 0.3, 0.75)), (1.0, (0.45, 0.3, 0.95))),
        nebula_mode=1,
        bloom_k=1.0, corona_k=1.0, rim_k=2.3, rim_sharp=9.0,
        spikes=(1.0, 9.0),       # лучи-блики: яркость, длина (в радиусах звезды)
        halo=dict(
            inner=0.74,          # внутренний край полосы — доля внешнего (больше — уже кольцо)
            colors=_stops((0.0, (0.86, 0.72, 1.0)), (0.35, (1.0, 0.55, 1.0)), (0.6, (0.88, 0.36, 1.0)),
                          (0.85, (0.7, 0.25, 0.98)), (1.0, (0.5, 0.15, 0.85))),
            brightness=1.0,
            arcs=0.0,            # тонкие светлые дуги внутри кольца (0 — без них)
            soft=0.0,            # размытость: 0 — чёткие края, 1 — мягкое облако
            texture=0.15,        # облачность полосы: 1 — клочья, 0 — ровная цельная полоса
        ),
    ),
}
STYLE_DEFAULTS = dict(nebula_mode=0, star_mode=0, rim_k=1.5, rim_sharp=7.0, corona_k=0.9,
                      bloom_k=0.55, halo2=(0.0, 1.0, 0.0), halo=None, spikes=(0.0, 1.0),
                      dread=0.0, maw=0.0, prom=0.0, sparkle=0.0, iris=0.0)

NOISE_SPECS = (  # имя в шейдере, seed, наклон спектра
    ("n_big", 8, 3.6),     # крупные облака
    ("n_mid", 9, 3.0),     # средние детали, волокна, пыль
    ("n_warp", 10, 3.8),   # искажение пространства
    ("n_fine", 11, 2.4),   # грануляция поверхности звезды
    ("n_ray", 12, 2.8),    # лучи короны
    ("n_hue", 13, 4.0),    # переливы цвета
)


def style(kind: str) -> dict:
    out = dict(STYLE_DEFAULTS)
    out.update(STYLES.get(kind, STYLES["home"]))
    return out


# Белая звезда по уровням. 1…7 — «светлая» ветка: плавный рост от базового вида ("white") к
# WHITE_HIGH: ярче и шире корона, мягкое размытое сияние вокруг звезды (без чётких колец),
# перламутровые переливы и мерцающая звёздная пыль в туманности, с ~7 — размытое наклонное
# кольцо-туманность. 8–9 — середина между светлой и грозной (WHITE_GRIM) ветками: туманность
# темнее, появляются тёмные щупальца, зарницы, сердцебиение (доля — WHITE_MENACE).
# 10 — отдельный вид WHITE_MAW: «Пожиратель».
WHITE_HIGH = dict(
    surface=_stops((0.0, (0.95, 1.0, 1.2)), (0.4, (1.6, 1.7, 1.95)), (0.75, (2.3, 2.35, 2.6)),
                   (1.0, (3.0, 3.0, 3.1))),
    rim=(0.92, 0.97, 1.0), corona=(0.78, 0.9, 1.0), bloom=(0.72, 0.8, 1.0),
    nebula=_stops((0.0, (1.0, 0.98, 1.0)), (0.28, (0.7, 0.9, 1.0)), (0.55, (0.78, 0.68, 1.0)),
                  (0.8, (1.0, 0.7, 0.88)), (1.0, (1.0, 0.88, 0.62))),
    rim_k=2.0, corona_k=1.6, bloom_k=1.0,
    halo2=(1.9, 1.15, 0.32),         # мягкое сияние: радиус, ширина (в радиусах звезды), яркость
    halo=dict(inner=0.7,
              colors=_stops((0.0, (1.0, 1.0, 1.0)), (0.3, (0.72, 0.92, 1.0)), (0.55, (0.85, 0.72, 1.0)),
                            (0.8, (1.0, 0.74, 0.9)), (1.0, (1.0, 0.9, 0.66))),
              brightness=0.45, arcs=0.0, soft=1.0, texture=0.7),
    halo_size=0.6, halo_inclination=72.0, halo_angle=24.0,
    nebula_boost=1.7,                # множитель яркости туманности на 9 уровне
    nebula_size=1.12,                # множитель размера туманности на 9 уровне
)
WHITE_MENACE = {8: 0.5, 9: 0.5}      # уровень → доля «грозной» ветки (0 — светлая, 1 — грозная)
# Грозная ветка (смешивается на 8–9 уровнях): корона резче и холоднее, тёмные щупальца,
# сердцебиение, туманность из пепла и стали, гуще тёмная пыль, холодные зарницы.
WHITE_GRIM = dict(
    surface=_stops((0.0, (0.8, 0.9, 1.15)), (0.4, (1.5, 1.6, 1.9)), (0.75, (2.3, 2.35, 2.6)),
                   (1.0, (3.0, 3.0, 3.1))),
    rim=(0.9, 0.95, 1.0), corona=(0.62, 0.72, 0.9), bloom=(0.45, 0.52, 0.7),
    nebula=_stops((0.0, (0.88, 0.92, 1.0)), (0.3, (0.48, 0.56, 0.7)), (0.6, (0.36, 0.34, 0.46)),
                  (0.82, (0.42, 0.22, 0.26)), (1.0, (0.22, 0.25, 0.34))),
    rim_k=2.0, corona_k=1.2, bloom_k=0.5,
    halo2=(1.9, 1.15, 0.2),          # мягкое сияние: радиус, ширина (в радиусах звезды), яркость
    nebula_boost=1.25,               # множитель яркости туманности на 9 уровне
    nebula_size=1.12,                # множитель размера туманности на 9 уровне
)
# 10 уровень, «Пожиратель»: слепящий диск, по которому ползут тёмные пятна, вокруг — чёрная
# яма, вокруг — мягкие тёмные щупальца; над диском вздымаются протуберанцы — перламутрово-
# радужные арки, растут и опадают, по ним бегут огоньки; корона бьётся как сердце. Туманность — пепел, сталь и запёкшаяся кровь, её
# затягивает тёмный водоворот, в облаках то и дело вспыхивают холодные молнии.
WHITE_MAW = dict(
    surface=_stops((0.0, (0.45, 0.5, 0.7)), (0.4, (0.95, 1.0, 1.25)), (0.75, (1.5, 1.55, 1.8)),
                   (1.0, (2.0, 2.0, 2.15))),
    rim=(0.95, 0.97, 1.0), corona=(0.7, 0.78, 0.95), bloom=(0.35, 0.38, 0.5),
    nebula=_stops((0.0, (0.92, 0.94, 1.0)), (0.25, (0.5, 0.55, 0.66)), (0.5, (0.3, 0.28, 0.34)),
                  (0.75, (0.55, 0.07, 0.09)), (1.0, (0.14, 0.1, 0.16))),
    nebula_mode=1, rim_k=2.6, corona_k=1.1, bloom_k=0.35,
    halo2=(0.0, 1.0, 0.0), halo=None, spikes=(0.0, 1.0),
    dread=1.0, maw=1.0, prom=1.0,
    nebula_boost=1.5, nebula_size=1.25,
)


def _lerp(a, b, k):
    if isinstance(a, (tuple, list)):
        return type(a)(_lerp(x, y, k) for x, y in zip(a, b))
    return a + (b - a) * k


def _ramp(k: float, lo: float, hi: float) -> float:
    x = max(0.0, min(1.0, (k - lo) / (hi - lo)))
    return x * x * (3 - 2 * x)


def white_grandeur(level: int) -> float:
    """0 (1 уровень) … 1 (9 уровень и выше); 10 уровень — отдельный вид (WHITE_MAW)."""
    top = getattr(config, "WHITE_MAX_LEVEL", 10) - 1
    return max(0.0, min(1.0, (level - 1) / max(1, top - 1)))


def white_is_peak(level: int) -> bool:
    return level >= getattr(config, "WHITE_MAX_LEVEL", 10)


def white_look(level: int) -> tuple[dict, float, float]:
    """(стиль, множитель яркости туманности, множитель её размера) для белой звезды уровня level."""
    if white_is_peak(level):
        st = style("white")
        st.update({k: v for k, v in WHITE_MAW.items() if k not in ("nebula_boost", "nebula_size")})
        return st, WHITE_MAW["nebula_boost"], WHITE_MAW["nebula_size"]
    g = white_grandeur(level)
    m = WHITE_MENACE.get(level, 0.0)
    boost = _lerp(_lerp(1.0, WHITE_HIGH["nebula_boost"], g), _lerp(1.0, WHITE_GRIM["nebula_boost"], g), m)
    size = _lerp(_lerp(1.0, WHITE_HIGH["nebula_size"], g), _lerp(1.0, WHITE_GRIM["nebula_size"], g), m)
    return white_style(level), boost, size


def _branch(P: dict, g: float) -> dict:
    out = style("white")
    for key in ("surface", "nebula"):
        out[key] = [(_lerp(pa, pb, g), _lerp(ca, cb, g)) for (pa, ca), (pb, cb) in zip(out[key], P[key])]
    for key in ("rim", "corona", "bloom", "rim_k", "corona_k", "bloom_k"):
        out[key] = _lerp(out[key], P[key], g)
    r2, w2, k2 = P["halo2"]
    out["halo2"] = (r2, w2, k2 * _ramp(g, 0.15, 1.0))
    return out


def white_style(level: int) -> dict:
    """Вид белой звезды 1…9 уровня: светлая ветка, на 8–9 — смесь с грозной (WHITE_MENACE).
    Для 10 уровня — white_look()."""
    if white_is_peak(level):
        return white_look(level)[0]
    g = white_grandeur(level)
    out = _branch(WHITE_HIGH, g)
    hk = _ramp(g, 0.6, 1.0)
    if hk > 0:
        halo = dict(WHITE_HIGH["halo"])
        halo["brightness"] *= hk
        out["halo"] = halo
    out["sparkle"] = _ramp(g, 0.3, 1.0)
    out["iris"] = _ramp(g, 0.3, 1.0)
    m = WHITE_MENACE.get(level, 0.0)
    if m > 0:
        grim = _branch(WHITE_GRIM, g)
        for key in ("surface", "nebula"):
            out[key] = [(_lerp(pa, pb, m), _lerp(ca, cb, m)) for (pa, ca), (pb, cb) in zip(out[key], grim[key])]
        for key in ("rim", "corona", "bloom", "rim_k", "corona_k", "bloom_k", "halo2"):
            out[key] = _lerp(out[key], grim[key], m)
        out["dread"] = m * (_ramp(g, 0.0, 1.0) * 0.8 + 0.2 * g)
        out["sparkle"] *= 1.0 - m
        out["iris"] *= 1.0 - m
        if out["halo"]:
            out["halo"] = dict(out["halo"], brightness=out["halo"]["brightness"] * (1.0 - m))
    return out


def make_noise(seed: int, beta: float, size: int = TEX) -> np.ndarray:
    """Бесшовная фрактальная текстура (fBm) через фильтрацию белого шума в спектре."""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal((size, size))
    fx = np.fft.fftfreq(size)[:, None]
    fy = np.fft.fftfreq(size)[None, :]
    f = np.sqrt(fx * fx + fy * fy)
    f[0, 0] = 1.0
    spectrum = np.fft.fft2(white) / f ** (beta / 2)
    spectrum[0, 0] = 0
    n = np.real(np.fft.ifft2(spectrum))
    n = (n - n.mean()) / n.std()
    return (0.5 + 0.18 * n).clip(0, 1).astype("f4")


# Общая часть шейдеров: текстуры шума, камера, звезда и кольцо.
COMMON_GLSL = """
#version 330
uniform sampler2D n_big;
uniform sampler2D n_mid;
uniform sampler2D n_warp;
uniform sampler2D n_fine;
uniform sampler2D n_ray;
uniform sampler2D n_hue;

uniform vec2 res;          // размер экрана, px
uniform vec2 center;       // мировая точка в центре экрана
uniform float zoom;        // пикселей на мировую единицу
uniform float t;           // фаза анимации звезды 0..1
uniform float tn;          // фаза движения туманности 0..1 (config.NEBULA_PERIOD)

// звезда
uniform float surf_pos[5];
uniform vec3 surf_col[5];
uniform vec3 rim_col;
uniform vec3 corona_col;
uniform vec3 bloom_col;
uniform int star_mode;     // 0 — обычная, 1 — чёрный диск, 2 — белый диск с чёрным ореолом
uniform float rim_k;
uniform float rim_sharp;
uniform float corona_k;
uniform float bloom_k;
uniform vec3 halo2;        // второй ореол: радиус, ширина (в радиусах звезды), яркость

uniform vec2 spikes;       // лучи-блики: яркость, длина (в радиусах звезды)
uniform float dread;       // грозность белой звезды 0..1: тёмные щупальца, резкие холодные стримеры,
                           // сердцебиение, гуще тёмная пыль и молнии в туманности
uniform float maw;         // 1 — белая звезда 10 уровня «Пожиратель»: чёрная яма вокруг диска,
                           // ползущие тёмные пятна, водоворот тьмы в туманности
uniform float secs;        // время, с (вспышки молний)
uniform float prom;        // протуберанцы: раскалённые арки над диском с бегущими огоньками (10 ур.)

// кольцевая туманность вокруг звезды (наклонный эллипс)
uniform int halo_on;
uniform float halo_outer;  // мировые единицы: внешний радиус (большая полуось)
uniform float halo_inner;  // внутренний край — доля внешнего
uniform float halo_tilt;   // отношение малой оси к большой (cos наклона)
uniform float halo_angle;  // поворот эллипса на экране, радианы
uniform float halo_pos[5];
uniform vec3 halo_col[5];
uniform float halo_k;
uniform float halo_arcs;   // яркость тонких светлых дуг внутри кольца (0 — без них)
uniform float halo_soft;   // размытость кольца: 0 — чёткие края, 1 — мягкое облако
uniform float halo_tex;    // «облачность» полосы: 1 — клочья и рваный край, 0 — ровная цельная полоса

out vec4 frag;

const float TEX = 512.0;
const float TAU = 6.28318530718;

float S(sampler2D tex, vec2 p) { return texture(tex, p / TEX).r; }

vec3 ramp5(float v, float pos[5], vec3 col[5]) {
    v = clamp(v, 0.0, 1.0);
    vec3 c = col[0];
    for (int i = 1; i < 5; i++) {
        float span = max(pos[i] - pos[i - 1], 1e-5);
        float k = clamp((v - pos[i - 1]) / span, 0.0, 1.0);
        c = mix(c, col[i], k);
    }
    return c;
}

vec2 world_pos() {
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
    vec2 w = center + (px - 0.5 * res) / zoom;
    return w;
}

vec3 tonemap(vec3 hdr) { return pow(1.0 - exp(-hdr * 1.25), vec3(1.0 / 1.12)); }

// Сколько света вокруг звезды «съедает» чёрный ореол (star_mode 2): 0 — нет, 1 — полностью.
float STAR_SHADOW = 0.0;

// Звезда: rel — смещение от центра (мир), radius — радиус. disc — покрытие диска 0..1.
vec3 star_hdr(vec2 rel, float radius, out float disc) {
    vec2 q = rel / radius;
    float rr = length(q);
    float ang = atan(q.y, q.x);
    disc = clamp((radius - length(rel)) * zoom + 0.5, 0.0, 1.0);
    vec3 surface = vec3(0.0);
    if (disc > 0.0 && star_mode != 1) {
        float z = sqrt(clamp(1.0 - rr * rr, 0.0, 1.0));
        float bulge = 1.0 / (0.35 + 0.65 * z);
        vec2 uv = q * bulge * 55.0;
        float c = cos(TAU * t), s = sin(TAU * t);
        float g1 = S(n_fine, uv + vec2(18.0 * c, 18.0 * s));
        float g2 = S(n_mid, uv * 0.55 + vec2(-14.0 * s + 300.0, 14.0 * c));
        float gran = 0.6 * g1 + 0.4 * g2;
        float cells = S(n_fine, uv * 2.2 + vec2(-9.0 * s, 9.0 * c));
        gran = 0.75 * gran + 0.25 * cells;
        // крошечная звезда (несколько пикселей) — без мелкой ряби, иначе она мерцает
        gran = mix(0.5, gran, smoothstep(4.0, 24.0, radius * zoom));
        float limb = 0.35 + 0.65 * pow(z, 0.6);
        float temp = clamp(limb * (0.72 + 1.6 * (gran - 0.5)) + 0.06, 0.0, 1.0);
        surface = ramp5(temp, surf_pos, surf_col) * (0.42 + 0.72 * limb);
        if (star_mode == 2) surface = ramp5(0.55 + 0.45 * temp, surf_pos, surf_col);   // почти ровный слепящий диск
        if (maw > 0.0) {       // по диску ползут тёмные пятна, край раскалён добела
            float spots = S(n_mid, uv * 0.35 + vec2(40.0 * c, -40.0 * s) + 900.0);
            surface *= 1.0 - smoothstep(0.56, 0.78, spots) * 0.85 * maw;
            surface += rim_col * pow(1.0 - z, 4.0) * maw * 1.6;
        }
    }
    float out_r = max(rr - 1.0, 0.0);
    float glow_rim = 1.0 / (1.0 + pow(out_r * rim_sharp, 2.0));
    float glow_corona = exp(-out_r / 0.55);
    float glow_bloom = 1.0 / (1.0 + pow(rr / 3.2, 2.0));
    float ray_x = ang / TAU * TEX * 2.0;
    float ray_y = log(max(rr, 0.2)) * 70.0;
    float rays = S(n_ray, vec2(ray_x, ray_y - t * TEX));
    float rays2 = S(n_ray, vec2(ray_x * 0.5 + 101.0, ray_y * 0.6 - t * TEX + 57.0));
    float streak = 0.35 + 1.6 * pow(0.6 * rays + 0.4 * rays2, 3.0);
    float pulse = 1.0 + 0.07 * sin(TAU * t) + 0.04 * sin(2.0 * TAU * t + 1.3);
    vec3 glow = rim_col * glow_rim * rim_k + corona_col * glow_corona * streak * corona_k
              + bloom_col * glow_bloom * bloom_k;
    if (halo2.z > 0.0) {   // второй ореол — отдельное кольцо света чуть поодаль
        float h = exp(-pow((rr - halo2.x) / halo2.y, 2.0));
        glow += rim_col * h * halo2.z * (0.75 + 0.5 * rays);
    }
    if (spikes.x > 0.0) {   // лучи-блики: вертикальный яркий + два слабых диагональных
        float px_r = 1.0 / (zoom * radius);               // пиксель в радиусах звезды
        for (int i = 0; i < 3; i++) {
            float a = 1.5707963 + float(i - 1) * 1.0471976;
            vec2 dir = vec2(cos(a), sin(a));
            float along = abs(dot(q, dir));
            float perp = abs(dot(q, vec2(-dir.y, dir.x)));
            float k = (i == 1) ? 1.0 : 0.28;
            float len = spikes.y * ((i == 1) ? 1.0 : 0.3);
            float width = max(0.045 * (1.0 + along * 0.06), px_r * 0.9);
            float beam = exp(-perp / width) * smoothstep(0.8, 1.3, along) / (1.0 + pow(along / len, 1.6));
            glow += rim_col * beam * k * spikes.x * (0.9 + 0.1 * sin(TAU * t * 3.0 + float(i)));
        }
    }
    if (dread > 0.0 || maw > 0.0) {
        float lr = log(max(rr, 1e-3));
        // тёмные щупальца: из короны тянутся извивающиеся полосы тьмы, гасят туманность и звёзды
        float wig = 0.18 * sin(lr * 4.0 - TAU * t * 3.0 + ang * 2.0);
        float tnz = S(n_ray, vec2((ang + wig) / TAU * TEX * 2.0 + 211.0, lr * 22.0 - t * TEX * 0.6));   // целое — без шва слева
        float reach = 1.2 + 4.0 * dread + 2.5 * maw;
        float tend = smoothstep(0.42, 0.68, tnz) * smoothstep(1.02, 1.4, rr) * exp(-out_r / reach);
        // чёрная яма вокруг диска (только 10 уровень)
        float pit = maw * exp(-pow(max(out_r - 0.1, 0.0) / 0.6, 1.5)) * smoothstep(1.0, 1.12, rr) * (0.8 + 0.2 * rays);
        float sh = clamp(max(tend * (0.85 * dread - 0.3 * maw), pit * 0.95), 0.0, 0.97);   // у 10 — щупальца мягче
        glow *= 1.0 - sh * 0.85;
        // резкие холодные стримеры пронзают тьму
        float spk = S(n_ray, vec2(ang / TAU * TEX * 4.0 + 77.0, lr * 9.0 - t * TEX * 0.3));
        float stream = pow(max(spk - 0.64, 0.0) * 2.8, 4.0) * exp(-out_r / (0.5 + 0.9 * dread)) * step(1.0, rr);
        glow += rim_col * stream * 0.9 * dread * (1.0 - maw) * (1.0 - sh * 0.5);
        // сердцебиение: двойной удар, корона вздрагивает
        float hb = fract(t * 32.0);
        float beat = exp(-pow(hb / 0.035, 2.0)) + 0.6 * exp(-pow((hb - 0.16) / 0.04, 2.0));
        glow *= 1.0 + beat * (0.25 * dread + 0.8 * maw);
        STAR_SHADOW = max(STAR_SHADOW, sh * (1.0 - disc));
    }
    vec3 promg = vec3(0.0);                                // протуберанцы — поверх края диска
    if (prom > 0.0) {
        // протуберанцы: светящиеся арки над поверхностью (перламутрово-радужные), живые —
        // растут и опадают, раскачиваются, ползут по краю, по ним бегут огоньки
        for (int i = 0; i < 8; i++) {
            float fi = float(i);
            float base = fi * 0.785398 + 0.35 * sin(TAU * t + fi * 1.7) + 0.12 * sin(TAU * t * 7.0 + fi * 2.9);
            float a_ = (0.28 + 0.14 * fract(fi * 0.618 + 0.2)) * (0.85 + 0.2 * sin(TAU * t * 5.0 + fi * 1.1));
            float grow = 0.5 + 0.5 * sin(TAU * t * (3.0 + mod(fi, 3.0)) + fi * 2.3);       // растёт и опадает
            float h_ = (0.35 + 0.65 * fract(fi * 0.382 + 0.1)) * (0.55 + 0.6 * grow);
            float lean = 0.35 * sin(TAU * t * 4.0 + fi * 1.9);                               // раскачивается
            vec2 c = vec2(cos(base), sin(base));
            vec2 lp = q - c * 0.98;
            float x = dot(lp, vec2(-c.y, c.x)), y = dot(lp, c);
            x -= lean * y;
            float e = length(vec2(x / a_, y / h_));
            float wl = (0.022 + 0.012 * grow) + 1.2 / (zoom * radius);
            // основания арки уходят в диск — протуберанец растёт прямо из звезды
            float arc = exp(-pow((e - 1.0) * min(a_, h_) / wl, 2.0)) * smoothstep(-0.1, 0.02, y);
            float th = atan(y / h_, x / a_);
            float run = 0.55 + 0.45 * sin(th * 5.0 - TAU * t * 16.0 + fi * 2.0);
            float flick = 0.8 + 0.2 * sin(TAU * t * 23.0 + fi * 5.1);
            vec3 lc = 0.62 + 0.38 * cos(TAU * (fi * 0.13 + th * 0.08 + t * 2.0 + vec3(0.0, 0.33, 0.67)));
            promg += lc * arc * run * flick * 3.2 * prom;
            promg += lc * exp(-pow((e - 1.0) * min(a_, h_) / (wl * 6.0), 2.0)) * smoothstep(-0.05, 0.1, y)
                   * 0.18 * prom;                               // мягкое свечение вокруг арки
            // яркие «корни» на краю диска, откуда арка выходит
            vec2 f1 = vec2(-a_, 0.0), f2 = vec2(a_, 0.0);
            float foot = exp(-dot(vec2(x, y) - f1, vec2(x, y) - f1) / 0.006) + exp(-dot(vec2(x, y) - f2, vec2(x, y) - f2) / 0.006);
            promg += mix(lc, vec3(1.0), 0.5) * foot * (1.0 + 0.6 * grow) * 1.6 * prom;
        }
    }
    glow *= pulse;
    if (star_mode == 2) {
        // чёрный ореол: плотный у края диска, к краю рваный (лучи), медленно «дышит»
        float edge = 3.4 + 0.7 * (rays - 0.5) + 0.35 * (rays2 - 0.5) + 0.12 * sin(TAU * t);
        float core = exp(-pow(out_r / 1.5, 1.4));
        float body = 1.0 - smoothstep(edge * 0.55, edge, rr);
        float tendrils = smoothstep(0.55, 0.9, rays) * exp(-out_r / 2.2) * 0.5;
        STAR_SHADOW = clamp(max(core, body * (0.75 + 0.25 * streak)) * 0.97 + tendrils, 0.0, 0.985)
                    * (1.0 - disc) * step(0.0, out_r + 1e-4);
    }
    // у обычной звезды свечение чуть просвечивает и на диске; у «чёрной» — нет
    glow *= (star_mode == 1) ? (1.0 - disc) : ((1.0 - disc) * 0.95 + 0.05);
    return surface * disc + glow + promg * pulse * (1.0 - 0.35 * disc);
}

// Кольцевая расплывчатая туманность вокруг звезды: наклонный эллипс с облачной полосой,
// рваным внешним краем, тонкими яркими дугами внутри и дымкой в середине. Ярче всего там,
// где ближе к звезде. Всегда позади звезды. cover — насколько закрывает звёзды фона.
vec3 halo_hdr(vec2 rel, out float cover) {
    cover = 0.0;
    float ca = cos(halo_angle), sa = sin(halo_angle);
    vec2 u = vec2(ca * rel.x + sa * rel.y, -sa * rel.x + ca * rel.y);
    vec2 v = vec2(u.x, u.y / halo_tilt);               // координаты в плоскости кольца
    float rn = length(v) / halo_outer;
    if (rn > 1.6) return vec3(0.0);
    float a = atan(v.y, v.x) / TAU * TEX;              // один тайл на оборот — без шва
    float c1 = S(n_big, vec2(a * 2.0 + tn * TEX, rn * 180.0 + 13.0));
    float c2 = S(n_mid, vec2(a * 5.0 - tn * TEX + 71.0, rn * 420.0));
    float c3 = S(n_fine, vec2(a * 9.0 + 33.0, rn * 900.0));
    float wob = (c1 - 0.5) * (0.2 + 0.15 * halo_soft) * halo_tex; // рваный внешний край
    float inner = halo_inner;
    float sw = halo_soft;                              // размытые края — шире переходы
    float band = smoothstep(inner - 0.07 - 0.2 * sw, inner + 0.03 + 0.12 * sw, rn)
               * (1.0 - smoothstep(0.84 + wob - 0.12 * sw, 1.04 + wob + 0.18 * sw, rn));
    float cloud = 0.4 + 0.95 * smoothstep(0.35 - 0.15 * sw, 0.75 + 0.1 * sw, c2) + 0.35 * c3 * (1.0 - 0.6 * sw);
    // цельная полоса: плавно ярче к середине, облачность — лишь лёгкой фактурой
    float across = clamp((rn - inner) / max(1.0 - inner, 1e-3), 0.0, 1.0);
    float prof = 0.55 + 0.65 * pow(sin(3.14159 * across), 0.7);
    cloud = mix(prof * (0.92 + 0.16 * (c2 - 0.5)), cloud, halo_tex);
    // тонкие яркие дуги (концентрические линии) — не толще пикселя-двух на любом зуме
    float px = 1.0 / (zoom * halo_outer * halo_tilt);
    float lw = 0.0035 + px * 0.8;
    float arcs = 1.0 * exp(-pow((rn - inner) / (lw * 1.8), 2.0))
               + 0.55 * exp(-pow((rn - inner - 0.08) / lw, 2.0))
               + 0.45 * exp(-pow((rn - inner - 0.15) / lw, 2.0))
               + 0.35 * exp(-pow((rn - inner - 0.22) / lw, 2.0));
    arcs *= (0.55 + 0.7 * S(n_big, vec2(a * 3.0 + 120.0 - tn * TEX, 5.0))) * halo_arcs;
    float haze = (1.0 - smoothstep(inner - 0.1, inner + 0.02, rn)) * smoothstep(0.0, inner, rn)
               * 0.09 * (0.7 + 0.6 * c1);
    float outer_glow = exp(-max(rn - 1.0, 0.0) / (0.14 + 0.16 * sw)) * smoothstep(0.75, 1.0, rn) * 0.28;
    // свет звезды: кольцо ярче там, где оно к ней ближе
    float d = length(rel) / halo_outer;
    float light = 0.5 + 1.1 / (1.0 + pow(d / 0.42, 2.0));
    vec3 col = ramp5(clamp(rn * 0.9 + (c2 - 0.5) * 0.25, 0.0, 1.0), halo_pos, halo_col);
    vec3 hdr = col * (band * cloud + outer_glow) + mix(col, vec3(1.0), 0.45) * arcs
             + halo_col[0] * haze;
    cover = clamp((band * cloud) * 0.35 + haze, 0.0, 0.6);
    return hdr * light * halo_k;
}
"""

# Главный проход: туманность + звезда системы (+ кольцо).
FRAGMENT_SHADER = COMMON_GLSL + """
uniform float neb_radius;  // мировой радиус «единицы» туманности (≈ радиус системы)
uniform vec2 star_pos;     // мировые координаты звезды
uniform float star_radius; // мировой радиус звезды
uniform vec2 salt;         // сдвиг узора (свой у каждой системы)
uniform float neb_strength;
uniform int neb_mode;      // 0 — вихри, 1 — облака, 2 — нет
uniform float neb_pos[5];
uniform vec3 neb_col[5];
uniform float sparkle;     // мерцающая звёздная пыль в туманности (белая звезда высоких уровней)
uniform float iris;        // перламутровые переливы туманности (0 — нет)

void cloud_density(float x, float y, float s, out float density, out float dust) {
    float cx = 24.0 * cos(TAU * tn + s), cy = 24.0 * sin(TAU * tn + s);
    float qx = S(n_warp, vec2(x + cx + 37.0, y + cy)) - 0.5;
    float qy = S(n_warp, vec2(x - cy, y + cx + 91.0)) - 0.5;
    float rx = S(n_big, vec2(x + qx * 150.0 + 17.0, y + qy * 150.0)) - 0.5;
    float ry = S(n_big, vec2(x + qx * 150.0, y + qy * 150.0 + 53.0)) - 0.5;
    float x2 = x + rx * 120.0, y2 = y + ry * 120.0;
    float clouds = S(n_big, vec2(x2, y2));
    float fil = S(n_mid, vec2(x2 * 2.0 + 11.0, y2 * 2.0 - 7.0));
    float filaments = pow(1.0 - abs(2.0 * fil - 1.0), 4.0);
    // мелкая «рябь» внутри облаков — заметна при сильном приближении
    float detail = S(n_fine, vec2(x2 * 4.0 + 71.0, y2 * 4.0 + 29.0));
    density = smoothstep(0.4, 0.78, clouds) * (0.45 + 1.4 * filaments) * (0.7 + 0.6 * detail);
    dust = smoothstep(0.56, 0.8, S(n_mid, vec2(x2 + 200.0, y2 + 133.0)));
}

// Вихри: спиральные координаты, слой вращается сдвигом ровно на тайл за цикл.
void swirl_layer(vec2 sp, float m, float s, out float density, out float dust) {
    cloud_density(sp.x * m + tn * TEX + s + salt.x, sp.y + s * 1.7 + salt.y, s, density, dust);
}

// Облака: обычные координаты, узор медленно «дышит» по кругу.
void cloud_layer(vec2 p, float s, out float density, out float dust) {
    float dx = 40.0 * cos(TAU * tn + s * 0.01), dy = 40.0 * sin(TAU * tn + s * 0.01);
    cloud_density(p.x + s + salt.x + dx, p.y + s * 1.7 + salt.y + dy, s, density, dust);
}

void main() {
    vec2 rel = world_pos() - star_pos;

    // ---------- туманность ----------
    vec3 nebula = vec3(0.0);
    float dust = 0.0;
    vec2 n = rel / neb_radius;
    float r = length(n);
    float rs = star_radius / neb_radius;
    if (neb_mode != 2) {
        float density = 0.0;
        if (neb_mode == 0) {
            float theta = atan(n.y, n.x);
            float log_r = log(max(r, 0.02));
            vec2 sp = vec2(-(theta + 2.2 * log_r) / TAU * TEX, log_r * 150.0);
            float w_in = exp(-pow(r / 0.28, 2.0));
            float w_out = smoothstep(0.32, 0.75, r);
            float w_mid = max(1.0 - w_in - w_out, 0.0);
            float total = w_in + w_mid + w_out;
            float d1, u1, d2, u2, d3, u3;
            swirl_layer(sp, 3.0, 0.0, d1, u1);
            swirl_layer(sp, 5.0, 211.0, d2, u2);
            swirl_layer(sp, 8.0, 397.0, d3, u3);
            density = (d1 * w_in + d2 * w_mid + d3 * w_out) / total;
            dust = (u1 * w_in + u2 * w_mid + u3 * w_out) / total;
        } else {
            float d1, u1, d2, u2;
            cloud_layer(n * 260.0, 0.0, d1, u1);
            cloud_layer(n * 470.0, 211.0, d2, u2);
            density = 0.7 * d1 + 0.45 * d2;
            dust = max(u1, u2 * 0.7);
        }
        float ox = 60.0 * cos(TAU * tn), oy = 60.0 * sin(TAU * tn);
        vec2 nn = n + salt / 1000.0;
        float hue_n = S(n_hue, nn * 140.0 + vec2(ox, oy));
        float shimmer = S(n_big, nn * 300.0 + vec2(-oy * 0.8, ox * 0.8));
        float hue = clamp(r * 1.15 + (hue_n - 0.5) * 1.3, 0.0, 1.0);
        vec3 neb_color = ramp5(hue, neb_pos, neb_col);
        if (iris > 0.0) {      // перламутр: мягкие радужные переливы, медленно текут
            vec3 rainbow = 0.62 + 0.38 * cos(TAU * (hue_n * 1.7 + r * 0.9 + tn + vec3(0.0, 0.33, 0.67)));
            neb_color = mix(neb_color, neb_color * 0.45 + rainbow * 0.7, iris * 0.5);
        }
        float clumps = smoothstep(0.3, 0.72, S(n_big, nn * 110.0 + vec2(oy * 0.3 + 400.0, -ox * 0.3 + 250.0)));
        float env = exp(-pow(r / 0.82, 2.6)) * smoothstep(rs * 0.6, rs * 2.2, r)
                  + 0.25 * exp(-pow(r / rs / 2.2, 2.0));
        float light = 0.35 + 1.1 / (1.0 + pow(r / 0.22, 2.0));
        float bright = density * env * light * (0.7 + 0.6 * shimmer) * (0.2 + 1.15 * clumps);
        nebula = neb_color * bright * 0.95 * neb_strength;
        dust *= env;
        if (sparkle > 0.0) {   // звёздная пыль: редкие мерцающие точки внутри облаков
            vec2 wp = rel / 7.0 + salt;
            vec2 cell = floor(wp);
            float h = fract(sin(dot(cell, vec2(127.1, 311.7))) * 43758.5453);
            if (h < 0.06 * sparkle) {
                vec2 off = vec2(fract(h * 97.3), fract(h * 41.7)) * 0.8 + 0.1;
                float dpx = length(fract(wp) - off) * 7.0 * zoom;
                float tw = 0.5 + 0.5 * sin(TAU * (tn * 40.0 + h * 13.0));
                float spark = exp(-dpx * dpx / 0.8) * tw * tw;
                vec3 sc = 0.7 + 0.3 * cos(TAU * (h * 5.0 + vec3(0.0, 0.33, 0.67)));
                float inside = smoothstep(0.04, 0.3, density * clumps);
                nebula += sc * spark * sparkle * 1.3 * env * inside * smoothstep(rs * 2.5, rs * 4.0, r);
            }
        }
        if (dread > 0.0 || maw > 0.0) {
            // тёмные провалы гуще
            dust = clamp(dust * (1.0 + 1.3 * dread + 1.0 * maw), 0.0, 1.0);
            // водоворот тьмы: тёмные спиральные рукава затягивают туманность к звезде (10 ур.)
            if (maw > 0.0) {
                float theta = atan(n.y, n.x);
                float wob = (S(n_big, nn * 90.0 + 300.0) - 0.5) * 2.5;      // рваные, неровные рукава
                float lane = 0.5 + 0.5 * cos(3.0 * (theta + 2.2 * log(max(r, 0.02)) + wob) + TAU * tn * 6.0);
                float zone = smoothstep(rs * 2.0, rs * 6.0, r) * env;
                dust = max(dust, smoothstep(0.4, 0.95, lane) * 0.3 * zone * maw);
            }
            // молнии: холодные вспышки внутри облаков (как зарницы)
            for (int i = 0; i < 4; i++) {
                float fi = float(i);
                float w = secs * (0.3 + 0.22 * fi) + fi * 7.31;
                float cell = floor(w);
                float ph = fract(w);
                float hh = fract(sin(cell * 12.9898 + fi * 78.233) * 43758.5453);
                if (hh > 0.15 + 0.55 * max(dread, maw)) continue;     // грознее — чаще
                vec2 fp = (vec2(fract(hh * 91.7), fract(hh * 53.3)) - 0.5) * 1.3;
                float flick = exp(-ph * 8.0) * (0.55 + 0.45 * step(0.45, fract(ph * 19.0)));
                float lit = exp(-length(n - fp) / 0.14) * flick;
                nebula += vec3(0.78, 0.86, 1.0) * lit * (density * 2.2 + 0.05) * env * (1.2 * dread + 1.6 * maw);
            }
        }
    }

    // ---------- звезда и кольцо ----------
    float disc;
    vec3 star = star_hdr(rel, star_radius, disc);
    nebula *= (1.0 - disc) * (1.0 - STAR_SHADOW);   // за диском и в чёрном ореоле туманности не видно
    dust *= 1.0 - disc;
    vec3 ring = vec3(0.0);
    float rcover = 0.0;
    if (halo_on == 1) {
        ring = halo_hdr(rel, rcover) * (1.0 - disc);   // туманность всегда позади звезды
        rcover *= 1.0 - disc;
    }

    // ---------- итог ----------
    vec3 ldr = tonemap(nebula * (1.0 - (0.55 + 0.35 * max(dread, maw)) * dust) + star + ring);
    // alpha — насколько закрываем звёзды фона
    float cover = 1.0 - (1.0 - 0.85 * dust) * (1.0 - disc) * (1.0 - rcover) * (1.0 - STAR_SHADOW);
    frag = vec4(ldr, cover);
}
"""

# Станция-сканер: тёмный шестиугольник с живой звездой своего типа внутри (без туманности).
STATION_SHADER = COMMON_GLSL + """
uniform vec2 st_pos;        // центр станции (мир)
uniform float st_hex_r;     // радиус описанной окружности шестиугольника (мир)
uniform float st_star_r;    // радиус звезды внутри (мир)
uniform vec3 st_fill;       // цвет корпуса
uniform int st_shape;       // 0 — шестиугольник (сканер), 1 — круг (кружок интерфейса)

void main() {
    vec2 rel = world_pos() - st_pos;
    vec2 p = abs(rel);
    // «Лежачий» шестиугольник (вершина справа) или круг: <0 внутри, >0 снаружи
    float d = (st_shape == 1) ? length(rel) - st_hex_r
                              : max(p.y, p.x * 0.8660254 + p.y * 0.5) - st_hex_r * 0.8660254;
    float inside = clamp(-d * zoom + 0.5, 0.0, 1.0);
    if (inside <= 0.0) discard;
    float disc;
    vec3 star = star_hdr(rel, st_star_r, disc);
    if (halo_on == 1) {
        float rcover;
        star += halo_hdr(rel, rcover) * (1.0 - disc);
    }
    vec3 ldr = tonemap(star);
    vec3 col = 1.0 - (1.0 - st_fill * (1.0 - STAR_SHADOW)) * (1.0 - ldr);   // свет звезды поверх корпуса
    frag = vec4(col * inside, inside);                  // предумноженная альфа
}
"""


def _write_stops(prog, pos_name: str, col_name: str, stops) -> None:
    if pos_name in prog:
        prog[pos_name].write(np.array([p for p, _ in stops], "f4").tobytes())
    if col_name in prog:
        prog[col_name].write(np.array([c for _, c in stops], "f4").tobytes())


def _set(prog, name: str, value) -> None:
    if name in prog:          # неиспользуемые переменные компилятор выбрасывает
        prog[name] = value


class NebulaSkin(Skin):
    key = "nebula"
    title = "Туманность"
    needs_gpu = True
    draws_station = True   # станции (корпус + звезду внутри) рисует шейдер, интерфейс — только рамку
    draws_hud_star = True  # звезду в кружке интерфейса тоже рисует шейдер (поверх интерфейса)

    def __init__(self) -> None:
        self._noise = None
        self.prog = None
        self.vao = None
        self._bh = None
        self._display = None

    def _black_hole(self, display):
        """Рендер чёрной дыры (game/blackhole.py) — создаётся при первой нужде."""
        from .. import blackhole
        if self._bh is None:
            self._bh = blackhole.BlackHoleRenderer(display.ctx, display.size,
                                                   config.BLACK_HOLE.get("render_scale", 1.0), keep=display._keep)
        elif tuple(self._bh.out_size) != tuple(display.size):
            self._bh.resize(display.size)
        return self._bh

    def init_gl(self, display) -> None:
        import moderngl
        self._bh = None            # окно пересоздано — старые ресурсы освобождены вместе с ним
        self._display = display
        if self._noise is None:   # текстуры шума считаем один раз (~0.2 с)
            self._noise = [(name, make_noise(seed, beta)) for name, seed, beta in NOISE_SPECS]
        self.prog, self.vao = display.fullscreen_program(FRAGMENT_SHADER)
        self.st_prog, self.st_vao = display.fullscreen_program(STATION_SHADER)
        self.textures = []
        for i, (name, data) in enumerate(self._noise):
            tex = display.texture((TEX, TEX), 1, data.tobytes(), dtype="f4")
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = True
            self.textures.append((i, name, tex))

    def _set_common(self, prog, display, cam, time_s: float) -> None:
        """Текстуры, камера и время — общее для обоих шейдеров."""
        for i, name, tex in self.textures:
            if name in prog:
                tex.use(location=i)
                prog[name] = i
        _set(prog, "res", (float(display.size[0]), float(display.size[1])))
        _set(prog, "center", (float(cam.center_x), float(cam.center_y)))
        _set(prog, "zoom", float(cam.zoom))
        _set(prog, "t", (time_s / getattr(config, "STAR_ANIM_PERIOD", 50.0)) % 1.0)
        _set(prog, "tn", (time_s / config.NEBULA_PERIOD) % 1.0)
        _set(prog, "secs", float(time_s % 3600.0))

    def _set_star_style(self, prog, st: dict, halo_outer: float, geom: dict,
                        spikes_len_mul: float = 1.0) -> None:
        """Палитра и вид звезды + кольцевая туманность (halo_outer — её мировой радиус,
        0 — нет; geom — наклон и угол из config.STAR_TYPES)."""
        _write_stops(prog, "surf_pos", "surf_col", st["surface"])
        _set(prog, "rim_col", st["rim"])
        _set(prog, "corona_col", st["corona"])
        _set(prog, "bloom_col", st["bloom"])
        _set(prog, "star_mode", int(st["star_mode"]))
        _set(prog, "rim_k", float(st["rim_k"]))
        _set(prog, "rim_sharp", float(st["rim_sharp"]))
        _set(prog, "corona_k", float(st["corona_k"]))
        _set(prog, "bloom_k", float(st["bloom_k"]))
        _set(prog, "halo2", tuple(float(v) for v in st["halo2"]))
        sk, sl = st["spikes"]
        _set(prog, "spikes", (float(sk), float(sl * spikes_len_mul)))
        _set(prog, "dread", float(st.get("dread", 0.0)))
        _set(prog, "maw", float(st.get("maw", 0.0)))
        _set(prog, "prom", float(st.get("prom", 0.0)))
        halo = st["halo"]
        if halo and halo_outer > 0:
            _set(prog, "halo_on", 1)
            _set(prog, "halo_outer", float(halo_outer))
            _set(prog, "halo_inner", float(halo["inner"]))
            _set(prog, "halo_tilt", float(math.cos(math.radians(geom.get("halo_inclination", 65.0)))))
            _set(prog, "halo_angle", float(math.radians(geom.get("halo_angle", -38.0))))
            _set(prog, "halo_k", float(halo["brightness"]))
            _set(prog, "halo_arcs", float(halo.get("arcs", 1.0)))
            _set(prog, "halo_soft", float(halo.get("soft", 0.0)))
            _set(prog, "halo_tex", float(halo.get("texture", 1.0)))
            _write_stops(prog, "halo_pos", "halo_col", halo["colors"])
        else:
            _set(prog, "halo_on", 0)

    def draw_gl(self, display, system, cam, time_s: float) -> None:
        import moderngl
        if system.kind == "black":                 # чёрная дыра — свой рендер целиком
            self._black_hole(display).render(cam, time_s, system.radius)
            return
        prog = self.prog
        spec = dict(config.STAR_TYPES.get(system.kind, {}))
        level = getattr(system, "level", 0)
        if system.kind == "white" and level:       # белая звезда: чем выше уровень, тем грознее
            st, boost, neb_size = white_look(level)
            if st["halo"]:
                spec.update(halo_size=WHITE_HIGH["halo_size"], halo_inclination=WHITE_HIGH["halo_inclination"],
                            halo_angle=WHITE_HIGH["halo_angle"])
            spec["nebula_brightness"] = spec.get("nebula_brightness", 1.0) * boost
        else:
            st = style(system.kind)
            neb_size = 1.0
        self._set_common(prog, display, cam, time_s)
        self._set_star_style(prog, st, system.radius * spec.get("halo_size", 0.0), spec)
        _write_stops(prog, "neb_pos", "neb_col", st["nebula"])
        _set(prog, "neb_mode", int(st["nebula_mode"]))
        _set(prog, "sparkle", float(st.get("sparkle", 0.0)))
        _set(prog, "iris", float(st.get("iris", 0.0)))
        star = system.star
        _set(prog, "neb_radius", float(system.radius * config.NEBULA_SIZE * neb_size))
        _set(prog, "star_pos", (float(star.x), float(star.y)))
        _set(prog, "star_radius", float(star.radius))
        seed = system.seed
        _set(prog, "salt", (float((seed * 7919) % 4096), float((seed * 104729) % 4096)))
        k = config.HOME_NEBULA_BRIGHTNESS if system.kind == "home" else spec.get("nebula_brightness", 1.0)
        _set(prog, "neb_strength", float(config.NEBULA_BRIGHTNESS * k))
        ctx = display.ctx
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        self.vao.render(moderngl.TRIANGLE_STRIP)
        for station in system.visible_stations:
            if station.ready and station.kind not in ("research", "srscan", "lrscan", "shipyard"):
                # строящиеся и станции со своими значками (исследовательская, сканеры секторов,
                # верфь) рисует интерфейс
                self._draw_station(display, station, cam, time_s)
        ctx.disable(moderngl.BLEND)

    def _draw_station(self, display, station, cam, time_s: float) -> None:
        r_px = station.radius * cam.zoom
        sx, sy = cam.world_to_screen(station.x, station.y)
        w, h = display.size
        if sx + r_px < 0 or sx - r_px > w or sy + r_px < 0 or sy - r_px > h:
            return
        self._render_station(display, cam, station.target, station.x, station.y, station.radius, time_s)

    def draw_station_icon(self, display, target: str, cx: float, cy: float, r: float, time_s: float) -> None:
        """Та же станция, но в интерфейсе: (cx, cy) и r — в пикселях экрана."""
        import moderngl
        from types import SimpleNamespace
        w, h = display.size
        screen_cam = SimpleNamespace(center_x=w / 2, center_y=h / 2, zoom=1.0)   # мир = пиксели
        ctx = display.ctx
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        self._render_station(display, screen_cam, target, cx, cy, r, time_s)
        ctx.disable(moderngl.BLEND)

    def _render_station(self, display, cam, target: str, x: float, y: float, radius: float, time_s: float) -> None:
        import moderngl
        if target == "black":                      # миниатюра дыры: тень, кольцо, диск (без джетов)
            w, h = display.size
            if hasattr(cam, "world_to_screen"):
                sx, sy = cam.world_to_screen(x, y)
            else:
                sx = (x - cam.center_x) * cam.zoom + w / 2
                sy = (y - cam.center_y) * cam.zoom + h / 2
            self._black_hole(display).draw_icon(display.size, sx, sy, radius * cam.zoom, 0,
                                                config.STATION_FILL, time_s)
            return
        prog = self.st_prog
        star_r = radius * config.STATION_STAR_SIZE
        self._set_common(prog, display, cam, time_s)
        # мини-туманность квантовой звезды — внутри корпуса станции, лучи покороче
        self._set_star_style(prog, style(target), radius * 0.8,
                             config.STAR_TYPES.get(target, {}), spikes_len_mul=0.4)
        _set(prog, "st_pos", (float(x), float(y)))
        _set(prog, "st_hex_r", float(radius))
        _set(prog, "st_star_r", float(star_r))
        _set(prog, "st_fill", tuple(c / 255 for c in config.STATION_FILL))
        _set(prog, "st_shape", 0)
        self.st_vao.render(moderngl.TRIANGLE_STRIP)

    # Размер звезды в кружке интерфейса (доля радиуса кружка): у белой и квантовой
    # вокруг есть ореол/кольцо — им нужно место.
    HUD_STAR_SIZE = {"purple": 0.34}

    def draw_hud_star(self, display, kind: str, cx: float, cy: float, r: float, time_s: float) -> None:
        """Мини-звезда в кружке интерфейса (экранные координаты, поверх интерфейса)."""
        import moderngl
        if kind == "black":            # диск вылезает за рамку кружка
            k = config.BLACK_HOLE.get("hud_overflow", 1.0)
            self._black_hole(display).draw_icon(display.size, cx, cy, r * k, 2 if k > 1 else 1,
                                                config.UI_CIRCLE_FILL, time_s, fill_r=r)
            display.ctx.disable(moderngl.BLEND)
            return
        from types import SimpleNamespace
        w, h = display.size
        screen_cam = SimpleNamespace(center_x=w / 2, center_y=h / 2, zoom=1.0)   # мир = пиксели
        prog = self.st_prog
        self._set_common(prog, display, screen_cam, time_s)
        self._set_star_style(prog, style(kind), r * 0.92, config.STAR_TYPES.get(kind, {}),
                             spikes_len_mul=0.3)
        _set(prog, "st_pos", (float(cx), float(cy)))
        _set(prog, "st_hex_r", float(r))
        _set(prog, "st_star_r", float(r * self.HUD_STAR_SIZE.get(kind, 0.68)))
        _set(prog, "st_fill", tuple(c / 255 for c in config.UI_CIRCLE_FILL))
        _set(prog, "st_shape", 1)
        ctx = display.ctx
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        self.st_vao.render(moderngl.TRIANGLE_STRIP)
        ctx.disable(moderngl.BLEND)
