"""Чёрная дыра: рендер системы (туманность + дыра с честной трассировкой лучей + свечение)
и миниатюра дыры для сканера и кружка интерфейса. Нужен moderngl (видеокарта).

Используется скином «Туманность» (game/skins/nebula.py) и демо tools/black_hole_demo.py.
Все настройки — config.BLACK_HOLE.

Что считается:
  * тень, фотонное кольцо, аккреционный диск (виден и сверху, и снизу дыры — свет огибает её),
    допплеровское усиление: сторона диска, летящая к нам, ярче и горячее;
  * гравитационная линза — туманность и звёзды за дырой изгибаются в кольцо Эйнштейна;
  * облачная кроваво-пепельная туманность с грозовыми вспышками кровавого света;
  * релятивистские джеты вдоль оси вращения;
  * свечение ярких мест (пирамида уменьшений), тонмаппинг ACES.
"""
from __future__ import annotations

import math

from . import config


def params() -> dict:
    return config.BLACK_HOLE


_VS = """
#version 330
in vec2 in_pos;
void main() { gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

_COMMON = """
#version 330
const float PI = 3.14159265359;
const float TAU = 6.28318530718;
float hash12(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33);
                       return fract((p3.x + p3.y) * p3.z); }
float hash13(vec3 p) { p = fract(p * 0.1031); p += dot(p, p.zyx + 31.32);
                       return fract((p.x + p.y) * p.z); }
float vnoise2(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    float a = hash12(i), b = hash12(i + vec2(1, 0)), c = hash12(i + vec2(0, 1)), d = hash12(i + vec2(1, 1));
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}
float vnoise3(vec3 p) {
    vec3 i = floor(p), f = fract(p);
    vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
    float n000 = hash13(i), n100 = hash13(i + vec3(1,0,0)), n010 = hash13(i + vec3(0,1,0)), n110 = hash13(i + vec3(1,1,0));
    float n001 = hash13(i + vec3(0,0,1)), n101 = hash13(i + vec3(1,0,1)), n011 = hash13(i + vec3(0,1,1)), n111 = hash13(i + vec3(1,1,1));
    return mix(mix(mix(n000, n100, u.x), mix(n010, n110, u.x), u.y),
               mix(mix(n001, n101, u.x), mix(n011, n111, u.x), u.y), u.z);
}
const mat2 ROT = mat2(0.8, -0.6, 0.6, 0.8);
float fbm2(vec2 p, int oct) {
    float s = 0.0, a = 0.5, n = 0.0;
    for (int i = 0; i < 8; i++) { if (i >= oct) break; s += a * vnoise2(p); n += a; p = ROT * p * 2.03 + 17.1; a *= 0.5; }
    return s / n;
}
float fbm3(vec3 p, int oct) {
    float s = 0.0, a = 0.5, n = 0.0;
    for (int i = 0; i < 8; i++) { if (i >= oct) break; s += a * vnoise3(p); n += a; p = p * 2.02 + vec3(17.1, 3.7, 9.2); a *= 0.5; }
    return s / n;
}
"""

DISK_GLSL = """
// --- диск -----------------------------------------------------------------------------
vec3 blackbody(float T) {               // цвет абсолютно чёрного тела (приближение)
    T = clamp(T, 1000.0, 40000.0) / 100.0;
    vec3 c;
    c.r = T <= 66.0 ? 1.0 : clamp(1.2929 * pow(T - 60.0, -0.1332), 0.0, 1.0);
    c.g = T <= 66.0 ? clamp(0.3901 * log(T) - 0.6318, 0.0, 1.0) : clamp(1.1299 * pow(T - 60.0, -0.0755), 0.0, 1.0);
    c.b = T >= 66.0 ? 1.0 : (T <= 19.0 ? 0.0 : clamp(0.5432 * log(T - 10.0) - 1.1963, 0.0, 1.0));
    return c * c;                       // в линейное пространство
}

float disk_density(float r, float ang) {
    // узор вращается дифференциально (внутри быстрее); две фазы с плавной сменой, чтобы
    // узор не закручивался бесконечно в тонкие кольца
    float P = 24.0;
    float tt = time * disk_speed;
    float d = 0.0;
    for (int k = 0; k < 2; k++) {
        float ph = fract(tt / P + float(k) * 0.5);
        float wgt = 1.0 - abs(2.0 * ph - 1.0);
        float rot = ang - 2.4 * pow(r, -1.5) * ph * P + float(k) * 2.1;
        float n = fbm3(vec3(cos(rot) * 2.2, sin(rot) * 2.2, r * 3.1 + float(k) * 7.0), 5);
        float streak = fbm3(vec3(cos(rot) * 9.0, sin(rot) * 9.0, r * 11.0), 3);
        d += wgt * (0.25 + 1.3 * n * n + 0.5 * streak * streak);
    }
    float edge = smoothstep(disk_in, disk_in + 0.5, r) * smoothstep(disk_out, disk_out * 0.62, r);
    return d * edge;
}
"""

SCENE_FS = _COMMON + """
uniform vec2 res;          // размер кадра (пиксели расчёта)
uniform vec2 center;       // центр камеры (мир)
uniform float zoom;        // пикселей расчёта на мировую единицу
uniform float time;
uniform float rs;
uniform float sys_r;
uniform float incl;        // радианы
uniform float roll;        // радианы
uniform float disk_in, disk_out, lens_d, trace_b, disk_temp, disk_speed;
uniform float neb_k, neb_speed, jets;
uniform float flash_k, flash_rate;
uniform float px_k;        // пикселей расчёта на пиксель экрана (render_scale)
uniform int flash_count;
uniform int steps;
out vec4 frag;

// --- туманность (плоскость системы, за дырой) ---------------------------------------
// Облачная, как у голубой звезды (без вихрей), но кроваво-красная и пепельная, с грозовыми
// вспышками кровавого света внутри облаков. Возвращает (свечение, пропускание): пыль
// не только тёмная сама, но и закрывает звёзды за собой.
float clouds_at(vec2 p, vec2 drift) {
    float d1 = fbm2(p * 2.4 + drift, 6);
    float d2 = fbm2(p * 4.6 - drift * 1.3 + vec2(21.0, 7.0), 6);
    return 0.62 * d1 + 0.45 * d2 - 0.07;
}

// Вспышка №k: где она сейчас, какого размера и насколько яркая (0 — темно).
vec4 flash_slot(int k, float t) {
    float fk = float(k);
    float period = 4.5 + 5.0 * hash12(vec2(fk, 3.7));
    float tt = t + hash12(vec2(fk, 9.1)) * period;
    float cyc = floor(tt / period);
    float lt = tt - cyc * period;                         // время внутри цикла
    vec2 hs = vec2(fk * 13.7, cyc);
    if (hash12(hs + 1.3) > flash_rate) return vec4(0.0);  // в этом цикле вспышки нет
    float start = hash12(hs + 2.9) * (period - 2.0);
    float x = lt - start;
    if (x < 0.0 || x > 2.0) return vec4(0.0);
    // мерцание: 2–4 коротких импульса с затухающим «послесвечением»
    float e = 0.0;
    float off = 0.0;
    for (int i = 0; i < 4; i++) {
        float amp = (i == 0 ? 1.0 : 0.35 + 0.65 * hash12(hs + float(i) * 5.3));
        if (i > 0 && hash12(hs + float(i) * 7.1) < 0.35) break;
        float xi = x - off;
        if (xi > 0.0) e += amp * exp(-xi / 0.075) * smoothstep(0.0, 0.02, xi);
        off += 0.07 + 0.22 * hash12(hs + float(i) * 3.3);
    }
    e += 0.22 * exp(-x / 0.7) * smoothstep(0.0, 0.05, x);
    float ang = hash12(hs + 4.4) * TAU;
    float rr = (0.1 + 0.75 * sqrt(hash12(hs + 6.6))) * sys_r;
    float size = (0.07 + 0.11 * hash12(hs + 8.8)) * sys_r;
    return vec4(rr * cos(ang), rr * sin(ang), size, e);
}

vec4 nebula(vec2 w) {
    float r = length(w);
    float rn = r / sys_r;
    if (rn > 1.6) return vec4(0.0, 0.0, 0.0, 1.0);
    float t = time * neb_speed;
    vec2 p = w / sys_r * 2.0;
    vec2 drift = vec2(cos(t * 0.02), sin(t * 0.017)) * 0.35;    // облака медленно клубятся
    float dens = clouds_at(p, drift);
    // подсветка со стороны дыры: край облака, обращённый к центру, светлее — объём
    float dens_in = clouds_at(p - normalize(w + 1e-4) * 0.035, drift);
    float rim = clamp((dens - dens_in) * 7.0, 0.0, 1.0) * smoothstep(0.3, 0.55, dens);
    float cloud = smoothstep(0.28, 0.8, dens);
    float clumps = smoothstep(0.3, 0.72, fbm2(p * 1.1 + vec2(40.0, 25.0) - drift * 0.5, 4));
    // пыль: тёмные прожилки и клубы
    float dust = smoothstep(0.5, 0.7, fbm2(p * 3.3 + drift * 0.8 + vec2(13.0, 7.0), 6))
               * smoothstep(1.4, 0.2, rn);
    // огибающая и освещённость (как у голубой звезды)
    float env = exp(-pow(rn / 0.95, 2.6));
    float light = 0.45 + 1.0 / (1.0 + pow(rn / 0.2, 2.0));
    float inner_gap = smoothstep(rs * 2.0, rs * 9.0, r);
    // цвет: кровь у дыры → тёмный багрянец → пепел → уголь
    vec3 c0 = vec3(0.70, 0.035, 0.03), c1 = vec3(0.34, 0.03, 0.035),
         c2 = vec3(0.21, 0.17, 0.18), c3 = vec3(0.12, 0.115, 0.13);
    float hue = clamp(rn * 1.7 + (fbm2(p * 1.6 + 7.0, 4) - 0.5) * 1.1, 0.0, 1.0);
    vec3 pal = hue < 0.25 ? mix(c0, c1, hue / 0.25)
             : (hue < 0.6 ? mix(c1, c2, (hue - 0.25) / 0.35) : mix(c2, c3, (hue - 0.6) / 0.4));
    vec3 col = pal * (cloud * cloud * 0.9 + rim * 0.9) * env * light * (0.35 + 0.95 * clumps) * 0.9;
    float detail = fbm2(p * 9.0 - drift * 2.0 + vec2(3.0, 31.0), 4);
    // грозовые вспышки: свет загорается внутри облака и высвечивает его клубы
    vec3 fl = vec3(0.0);
    for (int k = 0; k < 8; k++) {
        if (k >= flash_count) break;
        vec4 f = flash_slot(k, time);
        if (f.w <= 0.001) continue;
        float d = length(w - f.xy) / f.z;
        if (d > 3.0) continue;
        float reach = exp(-d * d * 1.6);
        float core = exp(-d * d * 9.0);
        // светятся именно облака: видно их клубы и рваные края, тёмные провалы остаются тёмными
        float body = pow(cloud, 1.4) * (0.45 + 1.1 * detail) * 1.8 + rim * 1.6 + 0.03;
        fl += (vec3(1.0, 0.045, 0.035) * reach * body + vec3(1.0, 0.2, 0.15) * core * pow(cloud, 1.2) * 1.2)
              * f.w * flash_k;
    }
    col += fl * env;
    float trans = 1.0 - 0.92 * dust;
    col *= trans;
    vec3 heat = vec3(1.0, 0.25, 0.05) * exp(-r / (rs * 3.0)) * 0.16;   // жар у самой дыры
    return vec4((col * inner_gap + heat) * neb_k, mix(1.0, trans, inner_gap));
}

// --- звёзды фона ----------------------------------------------------------------------
// s — пиксели экрана (с поправкой на линзу). Три слоя с параллаксом, как фон в игре:
// дальние звёзды почти не сдвигаются при движении камеры и не растут при зуме.
vec3 stars(vec2 s) {
    vec3 c = vec3(0.0);
    float zoom_out = zoom / px_k;
    for (int l = 0; l < 3; l++) {
        float depth = l == 0 ? 0.015 : (l == 1 ? 0.04 : 0.08);
        vec2 sl = s + center * zoom_out * depth + float(l) * 517.0;
        float cell = 6.0 + float(l) * 11.0;
        vec2 g = floor(sl / cell);
        vec2 f = sl / cell - g;
        float h = hash12(g + float(l) * 17.31);
        if (h > 0.965 - float(l) * 0.02) {
            vec2 pos = vec2(hash12(g + 3.1), hash12(g + 7.7)) * 0.8 + 0.1;
            float d = length((f - pos) * cell);
            float b = pow(hash12(g + 11.3), 5.0) * (0.9 + float(l) * 1.2) + 0.05;
            vec3 tint = mix(vec3(1.0, 0.75, 0.6), vec3(0.65, 0.78, 1.0), hash12(g + 5.5));
            c += tint * b * exp(-d * d * (1.4 - float(l) * 0.35));
        }
    }
    return c;
}

// Всё, что «за» дырой: туманность в мировой точке w и звёзды в точке экрана sky (пиксели).
vec3 background(vec2 w, vec2 sky) {
    vec4 n = nebula(w);
    return n.rgb + stars(sky) * n.a;                     // пыль закрывает звёзды
}
""" + DISK_GLSL + """
void main() {
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
    vec2 w = center + (px - 0.5 * res) / zoom;            // мир; дыра — в (0, 0)
    float cr = cos(roll), sr = sin(roll);
    vec2 bw = vec2(cr * w.x + sr * w.y, -sr * w.x + cr * w.y);   // в осях дыры
    vec2 b = bw / rs;                                     // прицельный параметр, в RS
    float bl = length(b);
    vec3 col = vec3(0.0);

    if (bl > trace_b) {
        // далеко — слабая линза: α = 2/b
        vec2 src = w - w / (bl * bl) * 2.0 * lens_d;
        col = background(src, (px + (src - w) * zoom) / px_k);
    } else {
        // честная трассировка (единицы: RS = 1)
        vec3 fwd = normalize(vec3(0.0, -cos(incl), sin(incl)));
        vec3 right = vec3(1.0, 0.0, 0.0);
        vec3 up = vec3(0.0, -sin(incl), -cos(incl));
        vec3 pos = -fwd * 34.0 + right * b.x - up * b.y;
        vec3 vel = fwd;
        float h2 = dot(cross(pos, vel), cross(pos, vel));
        vec3 acc_col = vec3(0.0);
        float A = 0.0;
        bool captured = false;
        for (int i = 0; i < 400; i++) {
            if (i >= steps) break;
            float r = length(pos);
            if (r < 1.0) { captured = true; break; }
            if (r > 42.0 && dot(pos, vel) > 0.0) break;
            float dt = clamp(0.065 * (r - 0.9) * r, 0.012, 1.6);
            vec3 acc = -1.5 * h2 * pos / pow(r, 5.0);
            vec3 npos = pos + vel * dt;
            vec3 nvel = vel + acc * dt;
            if (pos.y * npos.y < 0.0) {                   // пересекли плоскость диска
                float f = pos.y / (pos.y - npos.y);
                vec3 hit = mix(pos, npos, f);
                float hr = length(hit.xz);
                if (hr > disk_in * 0.98 && hr < disk_out) {
                    float ang = atan(hit.z, hit.x);
                    float dens = disk_density(hr, ang);
                    vec3 vdir = normalize(vec3(-hit.z, 0.0, hit.x));
                    float v = clamp(sqrt(0.5 / max(hr - 1.0, 0.05)), 0.0, 0.95);
                    vec3 to_obs = -normalize(mix(vel, nvel, f));
                    float g = sqrt(1.0 - v * v) / (1.0 - v * dot(vdir, to_obs));
                    g *= sqrt(max(1.0 - 1.0 / hr, 0.0));
                    float T = disk_temp * pow(hr / disk_in, -0.75) * g;
                    float I = pow(disk_in / hr, 1.8) * pow(g, 2.4) * 3.2;
                    float a = clamp(dens * 0.75, 0.0, 0.97);
                    acc_col += (1.0 - A) * a * blackbody(T) * I * (0.35 + dens);
                    A += (1.0 - A) * a;
                    if (A > 0.995) break;
                }
            }
            pos = npos;
            vel = normalize(nvel);
        }
        vec3 bg = vec3(0.0);
        if (!captured) {
            // куда ушёл луч → где на плоскости за дырой его «источник»
            vec3 d = normalize(vel) - fwd;
            vec2 defl = vec2(dot(d, right), -dot(d, up));
            vec2 src_b = b + defl * lens_d;                // в осях дыры, RS
            // смягчаем шов со «слабой линзой» у края области трассировки
            vec2 weak_b = b - b / (bl * bl) * 2.0 * lens_d;
            src_b = mix(src_b, weak_b, smoothstep(trace_b * 0.7, trace_b, bl));
            vec2 sb = src_b * rs;
            vec2 src = vec2(cr * sb.x - sr * sb.y, sr * sb.x + cr * sb.y);
            bg = background(src, (px + (src - w) * zoom) / px_k);
        }
        col = acc_col + (1.0 - A) * bg;
    }

    // джеты вдоль оси вращения (не линзируются, просто светятся)
    if (jets > 0.0) {
        float along = abs(b.y) / max(sin(incl), 0.2);
        float across = abs(b.x);
        float width = 0.55 + along * 0.075;
        float flow = fbm2(vec2(across * 1.5, along * 0.35 - time * 2.4 * sign(b.y)), 4);
        float jet = exp(-pow(across / width, 2.0)) * exp(-along / 20.0) * smoothstep(2.8, 6.0, along);
        jet *= 0.45 + 0.9 * flow * flow;
        float core = exp(-pow(across / (width * 0.22), 2.0)) * exp(-along / 14.0) * smoothstep(2.8, 5.0, along);
        col += (vec3(0.30, 0.36, 0.75) * jet * 0.22 + vec3(0.7, 0.75, 0.95) * core * 0.35) * jets
               * smoothstep(2.4, 3.2, bl);
    }
    frag = vec4(col, 1.0);
}
"""

ICON_FS = _COMMON + """
uniform vec2 res;           // размер экрана, пиксели
uniform vec2 c_px;          // центр значка (пиксели, ось y вниз)
uniform float r_px;         // радиус области рисования (пиксели)
uniform float fill_r;       // радиус подложки (круг; 0 — как r_px)
uniform int shape;          // 0 — шестиугольник (станция), 1 — круг, 2 — круг, диск вылезает за рамку
uniform float glow_k;
uniform vec3 fill;          // цвет подложки
uniform float time, incl, roll, disk_in, disk_out, disk_temp, disk_speed, icon_scale, exposure;
uniform int steps;
out vec4 frag;
""" + DISK_GLSL + """
vec3 aces(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }

void main() {
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
    vec2 d = px - c_px;
    float m;
    if (shape == 0) {          // шестиугольник с плоским верхом (как станции на карте)
        vec2 p = abs(d);
        float e = max(p.y, max(abs(0.8660254 * p.x + 0.5 * p.y), abs(0.8660254 * p.x - 0.5 * p.y)));
        m = clamp(r_px * 0.8660254 - e + 0.5, 0.0, 1.0);
    } else {
        m = clamp(r_px - length(d) + 0.5, 0.0, 1.0);
    }
    if (m <= 0.0) discard;
    float inside = shape == 2 ? clamp(fill_r - length(d) + 0.5, 0.0, 1.0) : 1.0;   // под подложкой
    float rs_px = r_px * icon_scale;
    float cr = cos(roll), sr = sin(roll);
    vec2 bw = vec2(cr * d.x + sr * d.y, -sr * d.x + cr * d.y);
    vec2 b = bw / rs_px;
    vec3 fwd = normalize(vec3(0.0, -cos(incl), sin(incl)));
    vec3 right = vec3(1.0, 0.0, 0.0);
    vec3 up = vec3(0.0, -sin(incl), -cos(incl));
    vec3 pos = -fwd * 34.0 + right * b.x - up * b.y;
    vec3 vel = fwd;
    float h2 = dot(cross(pos, vel), cross(pos, vel));
    vec3 acc_col = vec3(0.0);
    float A = 0.0;
    bool captured = false;
    for (int i = 0; i < 300; i++) {
        if (i >= steps) break;
        float r = length(pos);
        if (r < 1.0) { captured = true; break; }
        if (r > 42.0 && dot(pos, vel) > 0.0) break;
        float dt = clamp(0.065 * (r - 0.9) * r, 0.012, 1.6);
        vec3 acc = -1.5 * h2 * pos / pow(r, 5.0);
        vec3 npos = pos + vel * dt;
        vec3 nvel = vel + acc * dt;
        if (pos.y * npos.y < 0.0) {
            float f = pos.y / (pos.y - npos.y);
            vec3 hit = mix(pos, npos, f);
            float hr = length(hit.xz);
            if (hr > disk_in * 0.98 && hr < disk_out) {
                float dens = disk_density(hr, atan(hit.z, hit.x));
                vec3 vdir = normalize(vec3(-hit.z, 0.0, hit.x));
                float v = clamp(sqrt(0.5 / max(hr - 1.0, 0.05)), 0.0, 0.95);
                vec3 to_obs = -normalize(mix(vel, nvel, f));
                float g = sqrt(1.0 - v * v) / (1.0 - v * dot(vdir, to_obs));
                g *= sqrt(max(1.0 - 1.0 / hr, 0.0));
                float T = disk_temp * pow(hr / disk_in, -0.75) * g;
                float I = pow(disk_in / hr, 1.8) * pow(g, 2.4) * 3.2;
                float a = clamp(dens * 0.75, 0.0, 0.97);
                acc_col += (1.0 - A) * a * blackbody(T) * I * (0.35 + dens);
                A += (1.0 - A) * a;
                if (A > 0.995) break;
            }
        }
        pos = npos;
        vel = normalize(nvel);
    }
    // свечение вместо пирамиды (значок маленький): ореол вокруг тени и вдоль диска
    float bl = length(b);
    float ring_glow = exp(-abs(bl - 3.6) / 1.4);
    vec2 e = vec2(b.x / disk_out, b.y / max(disk_out * cos(incl), 0.6));       // проекция диска — эллипс
    float disk_glow = exp(-max(length(e) - 0.55, 0.0) * 3.0) * smoothstep(1.6, 2.6, bl);
    vec3 glow = (vec3(1.0, 0.55, 0.2) * ring_glow * 0.3 + vec3(1.0, 0.45, 0.15) * disk_glow * 0.25)
                * glow_k * (1.0 - A) * (captured ? 0.0 : 1.0);        // тень — абсолютно чёрная
    vec3 col = pow(aces((acc_col + glow) * exposure), vec3(1.0 / 2.2));
    vec3 base = captured ? vec3(0.0) : fill;
    float a = m;
    if (shape == 2) {
        // за рамкой — только сама дыра и её свет (без подложки)
        vec3 bare = pow(aces(acc_col * exposure), vec3(1.0 / 2.2));    // без ореола — чистый край
        float lum = clamp(max(bare.r, max(bare.g, bare.b)) * 1.3, 0.0, 1.0);
        a = m * mix(captured ? 1.0 : lum, 1.0, inside);
        col = mix(captured ? vec3(0.0) : bare, base * (1.0 - A) + col, inside);
        frag = vec4(col * m, a);
        return;
    }
    col = base * (1.0 - A) + col;
    frag = vec4(col * m, a);
}
"""

DOWN_FS = """
#version 330
uniform sampler2D src;
uniform vec2 texel;          // размер пикселя источника
uniform int prefilter;
uniform float threshold;
out vec4 frag;
vec3 q(vec2 uv) { return texture(src, uv).rgb; }
void main() {
    vec2 uv = gl_FragCoord.xy * 2.0 * texel;      // цель вдвое меньше источника
    vec3 a = q(uv + texel * vec2(-1, -1)), b = q(uv + texel * vec2(1, -1));
    vec3 c = q(uv + texel * vec2(-1, 1)), d = q(uv + texel * vec2(1, 1));
    vec3 e = q(uv);
    vec3 col = (a + b + c + d) * 0.125 + e * 0.5;
    if (prefilter == 1) {
        float br = max(col.r, max(col.g, col.b));
        float k = max(br - threshold, 0.0) / max(br, 1e-4);
        col *= k;
    }
    frag = vec4(col, 1.0);
}
"""

UP_FS = """
#version 330
uniform sampler2D src;       // меньший уровень
uniform vec2 texel;
uniform float radius;
out vec4 frag;
void main() {
    vec2 uv = gl_FragCoord.xy * texel * 0.5;     // цель вдвое больше
    vec2 o = texel * radius;
    vec3 s = texture(src, uv).rgb * 4.0;
    s += (texture(src, uv + vec2(o.x, 0)).rgb + texture(src, uv - vec2(o.x, 0)).rgb
        + texture(src, uv + vec2(0, o.y)).rgb + texture(src, uv - vec2(0, o.y)).rgb) * 2.0;
    s += texture(src, uv + o).rgb + texture(src, uv - o).rgb
       + texture(src, uv + vec2(o.x, -o.y)).rgb + texture(src, uv + vec2(-o.x, o.y)).rgb;
    frag = vec4(s / 16.0, 1.0);
}
"""

FINAL_FS = _COMMON + """
uniform sampler2D scene;
uniform sampler2D bloom;
uniform vec2 out_res;
uniform vec2 center;
uniform float zoom;          // пикселей вывода на мировую единицу
uniform float hex_size;
uniform int rings;
uniform float grid;
uniform float bloom_k, exposure, time;
uniform float vignette, grain;
out vec4 frag;

vec3 aces(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }

float hex_line(vec2 w) {     // 1 на границе сектора (шестиугольники с плоским верхом)
    float s = hex_size;
    float q = (2.0 / 3.0 * w.x) / s;
    float r = (-1.0 / 3.0 * w.x + sqrt(3.0) / 3.0 * w.y) / s;
    vec3 c = vec3(q, r, -q - r);
    vec3 rc = floor(c + 0.5);
    vec3 d = abs(rc - c);
    if (d.x > d.y && d.x > d.z) rc.x = -rc.y - rc.z; else if (d.y > d.z) rc.y = -rc.x - rc.z; else rc.z = -rc.x - rc.y;
    float ring = max(abs(rc.x), max(abs(rc.y), abs(rc.z)));
    vec2 hc = vec2(s * 1.5 * rc.x, s * sqrt(3.0) * (rc.y + rc.x * 0.5));
    vec2 p = abs(w - hc);
    float e = max(p.y, max(abs(0.8660254 * p.x + 0.5 * p.y), abs(0.8660254 * p.x - 0.5 * p.y)));
    float dist = abs(e - s * 0.8660254) * zoom;           // до границы, пиксели
    float line = 1.0 - smoothstep(0.35, 1.15, dist);
    return ring <= float(rings) ? line : 0.0;
}

void main() {
    vec2 uv = gl_FragCoord.xy / out_res;
    vec3 hdr = texture(scene, uv).rgb + texture(bloom, uv).rgb * bloom_k;
    vec3 col = aces(hdr * exposure);
    col = pow(col, vec3(1.0 / 2.2));
    // виньетка и лёгкое зерно — кинематографичнее
    vec2 c = uv - 0.5;
    col *= 1.0 - 0.35 * dot(c, c) * 1.6 * vignette;
    col += (hash12(gl_FragCoord.xy + fract(time) * 100.0) - 0.5) * 0.012 * grain;
    if (grid > 0.0) {
        vec2 px = vec2(gl_FragCoord.x, out_res.y - gl_FragCoord.y);
        vec2 w = center + (px - 0.5 * out_res) / zoom;
        float l = hex_line(w);
        col = mix(col, vec3(46.0, 48.0, 53.0) / 255.0 * 1.6, l * 0.85 * grid);
    }
    frag = vec4(col, 1.0);
}
"""


class BlackHoleRenderer:
    """Все проходы: сцена (HDR) → свечение (пирамида уменьшений) → итог.

    keep — функция, которой отдаются созданные объекты видеокарты, чтобы их освободили вместе
    с окном (в игре это GPUDisplay._keep); без неё объекты живут, пока жив контекст."""

    LEVELS = 6

    def __init__(self, ctx, out_size, scale: float = 1.0, keep=None):
        import array
        import moderngl
        self.ctx = ctx
        self.mgl = moderngl
        self.keep = keep or (lambda obj: obj)
        quad = array.array("f", [-1, -1, 1, -1, -1, 1, 1, 1])
        self.vbo = self.keep(ctx.buffer(quad.tobytes()))

        def prog(fs):
            p = self.keep(ctx.program(vertex_shader=_VS, fragment_shader=fs))
            return p, self.keep(ctx.vertex_array(p, [(self.vbo, "2f", "in_pos")]))

        self.scene_p, self.scene_v = prog(SCENE_FS)
        self.down_p, self.down_v = prog(DOWN_FS)
        self.up_p, self.up_v = prog(UP_FS)
        self.final_p, self.final_v = prog(FINAL_FS)
        self.icon_p, self.icon_v = prog(ICON_FS)
        self.scale = scale
        self.targets = []
        self.out_size = None
        self.resize(out_size)

    def resize(self, out_size) -> None:
        for t in self.targets:
            try:
                t.release()
            except Exception:
                pass
        self.targets = []
        self.out_size = tuple(int(v) for v in out_size)
        w = max(16, int(self.out_size[0] * self.scale))
        h = max(16, int(self.out_size[1] * self.scale))
        self.scene_size = (w, h)
        self.scene_tex, self.scene_fbo = self._target((w, h))
        self.levels = []
        lw, lh = w, h
        for _ in range(self.LEVELS):
            lw, lh = max(2, lw // 2), max(2, lh // 2)
            self.levels.append(((lw, lh),) + self._target((lw, lh)))

    def _target(self, size):
        mgl = self.mgl
        tex = self.ctx.texture(size, 4, dtype="f2")
        tex.filter = (mgl.LINEAR, mgl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        self.keep(tex)
        self.keep(fbo)
        self.targets += [fbo, tex]
        return tex, fbo

    @staticmethod
    def _set(prog, **kw):
        for k, v in kw.items():
            if k in prog:
                prog[k] = v

    def render(self, cam, time_s: float, sys_r: float, grid: bool = False, jets: bool | None = None,
               target=None, cinematic: bool = False, rings: int | None = None) -> None:
        """Нарисовать систему чёрной дыры (дыра — в мировой точке (0, 0)).
        grid — сетка секторов шейдером (в игре её рисует интерфейс), cinematic — виньетка и зерно."""
        P = params()
        mgl = self.mgl
        ctx = self.ctx
        sw, sh = self.scene_size
        k = sw / self.out_size[0]
        if jets is None:
            jets = P["jets"]
        # 1) сцена
        self.scene_fbo.use()
        ctx.viewport = (0, 0, sw, sh)
        self._set(self.scene_p, res=(float(sw), float(sh)), center=(float(cam.center_x), float(cam.center_y)),
                  zoom=float(cam.zoom * k), px_k=float(k), time=float(time_s), rs=float(P["rs"]), sys_r=float(sys_r),
                  incl=math.radians(P["inclination"]), roll=math.radians(P["roll"]),
                  disk_in=float(P["disk_in"]), disk_out=float(P["disk_out"]), lens_d=float(P["lens_d"]),
                  trace_b=float(P["trace_b"]), disk_temp=float(P["disk_temp"]), disk_speed=float(P["disk_speed"]),
                  neb_k=float(P["nebula_brightness"]), neb_speed=float(P["nebula_speed"]),
                  flash_k=float(P["flash_brightness"]), flash_rate=float(P["flash_rate"]),
                  flash_count=int(P["flashes"]), jets=1.0 if jets else 0.0, steps=int(P["steps"]))
        self.scene_v.render(mgl.TRIANGLE_STRIP)
        # 2) свечение: уменьшаем …
        src, src_size = self.scene_tex, (sw, sh)
        for i, ((lw, lh), tex, fbo) in enumerate(self.levels):
            fbo.use()
            ctx.viewport = (0, 0, lw, lh)
            src.use(0)
            self._set(self.down_p, src=0, texel=(1.0 / src_size[0], 1.0 / src_size[1]),
                      prefilter=1 if i == 0 else 0, threshold=1.0)
            self.down_v.render(mgl.TRIANGLE_STRIP)
            src, src_size = tex, (lw, lh)
        # … и складываем обратно, от маленьких к большим
        ctx.enable(mgl.BLEND)
        ctx.blend_func = mgl.ONE, mgl.ONE
        for i in range(self.LEVELS - 1, 0, -1):
            (sw2, sh2), small, _ = self.levels[i]
            (bw, bh), _, big_fbo = self.levels[i - 1]
            big_fbo.use()
            ctx.viewport = (0, 0, bw, bh)
            small.use(0)
            self._set(self.up_p, src=0, texel=(1.0 / sw2, 1.0 / sh2), radius=1.0)
            self.up_v.render(mgl.TRIANGLE_STRIP)
        ctx.disable(mgl.BLEND)
        # 3) итог (непрозрачный — заменяет фон под собой)
        (target or ctx.screen).use()
        ctx.viewport = (0, 0, *self.out_size)
        self.scene_tex.use(0)
        self.levels[0][1].use(1)
        self._set(self.final_p, scene=0, bloom=1, out_res=(float(self.out_size[0]), float(self.out_size[1])),
                  center=(float(cam.center_x), float(cam.center_y)), zoom=float(cam.zoom),
                  hex_size=float(config.HEX_SIZE), rings=int(rings if rings is not None else P["rings"]),
                  grid=1.0 if grid else 0.0, bloom_k=float(P["bloom"]), exposure=float(P["exposure"]),
                  time=float(time_s), vignette=1.0 if cinematic else 0.0, grain=1.0 if cinematic else 0.0)
        self.final_v.render(mgl.TRIANGLE_STRIP)

    def draw_icon(self, screen_size, cx: float, cy: float, r: float, shape: int, fill, time_s: float,
                  fill_r: float = 0.0) -> None:
        """Миниатюра — только сама дыра (тень, кольцо, диск), без туманности и джетов.
        (cx, cy, r) — пиксели экрана; shape 0 — шестиугольник станции, 1 — круг интерфейса,
        2 — круг с подложкой радиуса fill_r, а диск вылезает за неё до радиуса r.
        Рисуется с прозрачностью поверх того, что уже на экране."""
        P = params()
        mgl = self.mgl
        ctx = self.ctx
        ctx.screen.use()
        ctx.viewport = (0, 0, int(screen_size[0]), int(screen_size[1]))
        self._set(self.icon_p, res=(float(screen_size[0]), float(screen_size[1])), c_px=(float(cx), float(cy)),
                  r_px=float(r), shape=int(shape), fill=tuple(c / 255 for c in fill), time=float(time_s),
                  fill_r=float(fill_r or r), glow_k=float(P.get("icon_glow", 1.0)),
                  incl=math.radians(P["inclination"]), roll=math.radians(P["roll"]),
                  disk_in=float(P["disk_in"]), disk_out=float(P["disk_out"]), disk_temp=float(P["disk_temp"]),
                  disk_speed=float(P["disk_speed"]), icon_scale=float(P["icon_scale"]),
                  exposure=float(P["exposure"]) * float(P.get("icon_brightness", 1.8)), steps=int(P["icon_steps"]))
        ctx.enable(mgl.BLEND)                      # смешивание остаётся включённым (как у скина)
        ctx.blend_func = mgl.ONE, mgl.ONE_MINUS_SRC_ALPHA
        self.icon_v.render(mgl.TRIANGLE_STRIP)
