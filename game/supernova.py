"""Сверхновая: вспышка белой звезды (одобренный вариант из tools/supernova_demo.py).

Фазы (секунды относительно взрыва, T):
  T < 0         звезда пульсирует, корона разгорается, пульс учащается (PRE_TIME секунд)
  T = 0         резкая белая вспышка с холодной голубой каймой; через GONE_AT система исчезает
  дальше        свечение медленно затихает
Рисуется видеокартой поверх мира (нужен moderngl).

Сила взрыва (power 0..1) растёт с уровнем белой звезды (1…9): радужная кайма, размытые волны
и лучи; на 8–9 — «грозная» примесь (menace): холоднее, после вспышки — тьма и дым.
10 уровень (hyper): за 10 секунд до конца звезда начинает жёстко пульсировать (удары всё чаще
и сильнее), из неё вырываются ломаные молнии, между ударами вокруг темнеет; в последние
полсекунды она сжимается в точку — и взрыв как у остальных уровней, только ярче и мощнее
(шире, дольше светится, сильнее волны и лучи).
"""
from __future__ import annotations

from . import config

PRE_TIME = 4.0      # сколько секунд звезда пульсирует перед взрывом
COLLAPSE = 0.0      # (коллапса больше нет — взрыв сразу после пульсации)
AFTER = 9.0         # сколько секунд показывать после взрыва (затухание + пустой космос)
GONE_AT = 0.06      # через сколько секунд после вспышки исчезает система (экран уже белый)
HYPER_PRE_TIME = 10.0   # гиперновая (10 ур.): звезда бьётся и мечет молнии за 10 секунд до взрыва

SUPERNOVA_FS = """
#version 330
uniform sampler2D n_big;
uniform sampler2D n_mid;
uniform sampler2D n_fine;
uniform sampler2D n_ray;
uniform vec2 res;
uniform vec2 center;
uniform float zoom;
uniform vec2 star_pos;
uniform float star_r;
uniform float sys_r;
uniform float T;          // секунды относительно взрыва (отрицательные — до него)
uniform float collapse;   // не используется (оставлено для совместимости)
uniform float power;      // сила взрыва 0..1 (уровень белой звезды: 1 → 0, 9 и выше → 1)
uniform float hyper;      // 1 — гиперновая (белая звезда 10 уровня)
uniform float menace;     // доля «грозного» взрыва (8–9 уровни): холоднее, после — тьма и дым
out vec4 frag;

const float TEX = 512.0;
const float TAU = 6.28318530718;
float S(sampler2D t, vec2 p) { return texture(t, p / TEX).r; }
vec3 tonemap(vec3 h) { return pow(1.0 - exp(-h * 1.25), vec3(1.0 / 1.12)); }

const vec3 WHITE = vec3(1.0, 0.97, 0.95);
const vec3 TINT = vec3(0.6, 0.76, 1.0);      // кайма и корона: холодный голубой (белая звезда)
const vec3 STEEL = vec3(0.55, 0.6, 0.72);    // холодная сталь — у «грозных» уровней (8–9)

// Плазма гиперновой: от раскалённой белой через лёд, фиолет и кровавый к черноте (t: 1 → 0)
vec3 plasma(float h) {
    h = clamp(h, 0.0, 1.0);
    vec3 c = mix(vec3(0.0), vec3(0.22, 0.04, 0.04), smoothstep(0.0, 0.15, h));     // тлеющие угли
    c = mix(c, vec3(0.16, 0.14, 0.42), smoothstep(0.12, 0.35, h));                // глубокая синева
    c = mix(c, vec3(0.32, 0.55, 1.0), smoothstep(0.32, 0.62, h));                 // электрический голубой
    c = mix(c, vec3(1.25, 1.24, 1.28), smoothstep(0.6, 0.92, h));                 // раскалённо-белый
    return c;
}

void main() {
    vec2 px = vec2(gl_FragCoord.x, res.y - gl_FragCoord.y);
    vec2 rel = center + (px - 0.5 * res) / zoom - star_pos;
    float d = length(rel);
    float a = atan(rel.y, rel.x) / TAU * TEX;      // угол → координата текстуры (без шва)
    float lr = log(max(d / star_r, 0.3));
    vec3 light = vec3(0.0);
    float alpha = 0.0;
    float dark = 0.0;                              // затемнение экрана чёрным

    if (hyper > 0.5 && T < 0.0) {
        // ================= ГИПЕРНОВАЯ (10 уровень): 10 секунд до взрыва =================
        // чёрно-белая: никаких цветов — только свет и тьма
        if (T < 0.0) {
            float pre = smoothstep(-10.0, 0.0, T);                     // 0 → 1 за 10 секунд
            float tt = T + 10.0;
            // жёсткая пульсация: удары всё чаще (от ~0.7 до ~5 в секунду) и всё сильнее
            float ph = 0.7 * tt + 4.3 * tt * tt * tt / 300.0;
            float hb = fract(ph);
            float beat = exp(-pow(hb / 0.06, 2.0)) + 0.55 * exp(-pow((hb - 0.22) / 0.07, 2.0));
            float swell = 1.0 + 2.5 * pre * pre + 2.5 * beat * pre;
            float soft = S(n_big, vec2(a * 2.0, lr * 40.0 - T * 30.0));
            float corona = exp(-max(d - star_r, 0.0) / (star_r * swell)) * (0.75 + 0.5 * soft);
            light += WHITE * corona * (0.6 + 3.5 * beat) * (0.3 + 1.7 * pre);
            light += WHITE * exp(-pow(d / (star_r * 1.1), 2.0)) * (1.0 + 4.0 * beat) * pre;
            // каждый удар — вспышка света по всему экрану, к концу всё сильнее
            light += WHITE * beat * pre * pre * 0.35 * exp(-d / (sys_r * 0.8));
            // между ударами вокруг темнеет — звезда «втягивает» свет
            dark = max(dark, pre * (0.25 + 0.4 * pre) * (1.0 - 0.7 * beat) * smoothstep(star_r * 2.0, star_r * 10.0, d));
            // молнии: ломаные ветвящиеся разряды вырываются из звезды, всё чаще и длиннее
            float ang = atan(rel.y, rel.x);
            float rr = d / star_r;
            for (int i = 0; i < 9; i++) {
                float fi = float(i);
                float rate = mix(1.0, 6.0, pre) + fi * 0.29;          // окон в секунду
                float w = tt * rate + fi * 3.71;
                float cell = floor(w);
                float life = fract(w);
                float hh = fract(sin(cell * 12.9898 + fi * 78.233) * 43758.5453);
                if (hh > 0.3 + 0.65 * pre) continue;                 // ближе к концу — почти всегда
                float th0 = fract(hh * 91.7 + fi * 0.37) * TAU;
                float L = star_r * (3.0 + (6.0 + 20.0 * pre) * fract(hh * 53.3));
                // ломаная траектория: боковое смещение (в радиусах звезды) — две октавы шума
                float off = (S(n_mid, vec2(rr * 5.0 + cell * 7.0, fi * 40.0)) - 0.5) * 3.2
                          + (S(n_fine, vec2(rr * 22.0 + cell * 13.0, fi * 40.0 + 9.0)) - 0.5) * 1.1;
                off *= smoothstep(1.0, 2.5, rr);                     // у звезды разряд выходит ровно
                float dth = abs(mod(ang - th0 - off * star_r / max(d, star_r) + 3.14159265, TAU) - 3.14159265);
                float perp = dth * d;
                float wdt = star_r * (0.07 + 0.05 * beat) + 1.2 / zoom;
                float reach = step(star_r * 0.9, d) * (1.0 - smoothstep(L * 0.75, L, d));
                float body = exp(-pow(perp / wdt, 2.0)) * reach;
                float glowb = exp(-perp / (star_r * 0.8)) * reach;
                // ветка: отходит от середины разряда в сторону
                float bt = th0 + off * star_r / max(d, star_r) + (hh - 0.5) * 0.6
                         + (S(n_fine, vec2(rr * 30.0 + cell * 3.0, fi * 17.0)) - 0.5) * 0.5 * star_r / max(d, star_r);
                float bdth = abs(mod(ang - bt + 3.14159265, TAU) - 3.14159265);
                float branch = exp(-pow(bdth * d / (wdt * 0.7), 2.0)) * step(L * 0.35, d) * (1.0 - smoothstep(L * 0.55, L * 0.75, d));
                float flick = exp(-life * 4.0) * (0.55 + 0.45 * step(0.45, fract(life * 13.0)));
                light += WHITE * (body * 4.0 + branch * 2.5 + glowb * 0.45) * flick * (0.7 + 0.6 * pre);
            }
            // последние полсекунды — звезда сжимается в точку, всё гаснет
            float squeeze = smoothstep(-0.5, 0.0, T);
            light *= 1.0 - 0.9 * squeeze;
            light += WHITE * exp(-pow(d / (star_r * mix(1.2, 0.12, squeeze)), 2.0)) * 8.0 * squeeze;
            dark = max(dark, 0.9 * squeeze * smoothstep(star_r * 1.2, star_r * 3.0, d));
        }
    } else {
        // ================= СВЕРХНОВАЯ (у 10 уровня — сам взрыв, ярче и мощнее) =================
        float boost = 1.0 + hyper;                                 // 10 уровень: всё сильнее
        vec3 rainbow = 0.62 + 0.38 * cos(TAU * (a / TEX * 2.0 + T * 0.08 + vec3(0.0, 0.33, 0.67)));
        vec3 tint = mix(mix(TINT, rainbow, power * 0.7), STEEL, menace);
        if (T < 0.0) {
            float pre = smoothstep(-4.0, 0.0, T);
            float amp = 1.0 - smoothstep(-1.1, -0.5, T);
            float pulse = 1.0 - amp * (0.5 - 0.5 * sin(T * mix(3.0, 14.0, pre * pre)));
            float soft = S(n_big, vec2(a * 2.0, lr * 40.0 - T * 30.0));
            float corona = exp(-max(d - star_r, 0.0) / (star_r * (0.8 + 1.6 * pre))) * (0.8 + 0.4 * soft);
            light += tint * corona * pre * pulse * (1.5 + 1.5 * power);
            light += WHITE * exp(-pow(d / star_r, 2.0)) * pre * pre * pulse * 1.5;   // ядро белеет
            dark = max(dark, menace * 0.3 * pre * pre);
        } else {
            float I = smoothstep(0.0, 0.05, T) * (0.35 * exp(-T / 0.35) + 0.65 * exp(-T / (2.4 + 0.6 * power + 0.8 * hyper)))
                    * (1.0 + 0.15 * power + 0.3 * hyper);
            float R0 = star_r * 2.0 + sys_r * (0.55 - 0.15 * power + 0.25 * hyper) * (1.0 - exp(-T / 0.6));
            float R1 = R0 * 1.9;
            float cloud = 0.75 + 0.5 * S(n_big, rel / R1 * 180.0 + 21.0);
            float core = exp(-pow(d / R0, 1.4));
            float fringe = exp(-pow(d / R1, 1.2)) * cloud;
            float haze = exp(-pow(d / (R1 * 1.8), 1.0));
            float dim = 1.0 - 0.85 * menace * smoothstep(0.8, 5.0, T);   // «грозные» быстрее гаснут во тьму
            light += WHITE * core * I * 9.0;
            light += tint * fringe * I * 4.0 * dim;
            light += mix(WHITE, tint, 0.6) * haze * I * 1.6 * dim;
            if (power > 0.0) {
                // ударные волны: от 1 до 3, широкие, размытые
                for (int k = 0; k < 3; k++) {
                    float fk = float(k);
                    float on = clamp(1.0 + 2.0 * power - fk, 0.0, 1.0);
                    if (on <= 0.0) break;
                    float Rk = star_r * 2.0 + sys_r * (0.45 + 0.3 * fk) * (1.0 + 0.5 * power + 0.4 * hyper)
                             * (1.0 - exp(-T / (0.9 + 0.7 * fk)));
                    float wk = sys_r * (0.05 + 0.02 * min(T, 3.0)) * (1.0 + 0.4 * fk);
                    float wob = 0.85 + 0.3 * S(n_mid, vec2(a * 3.0 + fk * 77.0, T * 20.0));
                    float ring = exp(-pow((d - Rk) / wk, 2.0)) * wob;
                    float fade = smoothstep(0.0, 0.1, T) * exp(-T / 2.2);
                    light += mix(WHITE, tint, 0.6 + 0.2 * fk) * ring * fade * on * (0.5 + 0.7 * power) * dim * boost;
                }
                float rays = S(n_ray, vec2(a * 2.0, lr * 30.0 - T * 25.0));
                float rk = pow(max(rays - 0.45, 0.0) * 1.8, 2.0) * exp(-d / (R1 * 1.2)) * smoothstep(star_r, star_r * 3.0, d);
                light += mix(WHITE, tint, 0.5) * rk * I * 2.2 * power * boost;
            }
            float smoke = smoothstep(0.35, 0.8, S(n_big, rel / sys_r * 200.0 + 9.0));
            dark = max(dark, menace * (0.35 + 0.4 * smoke) * smoothstep(1.0, 5.0, T) * exp(-pow(d / (sys_r * 1.1), 2.0)));
            float flash = smoothstep(0.0, 0.04, T) * exp(-T / 0.28);
            light += mix(WHITE, tint, 0.25) * flash * (3.0 + 1.5 * power + 3.0 * hyper);
            alpha = clamp(flash * 1.2 + core * I * 0.9, 0.0, 1.0);
        }
    }
    alpha = 1.0 - (1.0 - alpha) * (1.0 - clamp(dark, 0.0, 1.0));   // тьма — чёрным поверх
    frag = vec4(tonemap(light), alpha);
}
"""


def power_for(system) -> float:
    """Сила взрыва по уровню звезды: белая 1 → 0, 9 и выше → 1 (остальные — 0)."""
    level = getattr(system, "level", 0) or 1
    top = getattr(config, "WHITE_MAX_LEVEL", 10) - 1
    return max(0.0, min(1.0, (level - 1) / max(1, top - 1)))


def menace_for(system) -> float:
    """Доля «грозного» взрыва (8–9 уровни белой звезды — как у их вида в скине)."""
    from .skins.nebula import WHITE_MENACE
    return float(WHITE_MENACE.get(getattr(system, "level", 0) or 0, 0.0))


def gone_at(system) -> float:
    """Через сколько секунд после вспышки исчезает система (экран в этот момент белый)."""
    return GONE_AT


def pre_time(system) -> float:
    """Сколько секунд до взрыва звезда уже пульсирует: у гиперновой — HYPER_PRE_TIME."""
    return HYPER_PRE_TIME if hyper_for(system) else PRE_TIME


def hyper_for(system) -> bool:
    """Гиперновая — у белой звезды максимального (10) уровня."""
    return (getattr(system, "level", 0) or 0) >= getattr(config, "WHITE_MAX_LEVEL", 10)


class Supernova:
    def __init__(self, display):
        import moderngl
        from game.skins.nebula import NOISE_SPECS, TEX, make_noise
        self.display = display
        self.prog, self.vao = display.fullscreen_program(SUPERNOVA_FS)
        self.textures = []
        wanted = {"n_big", "n_mid", "n_fine", "n_ray"}
        for i, (name, seed, beta) in enumerate(n for n in NOISE_SPECS if n[0] in wanted):
            tex = display.texture((TEX, TEX), 1, make_noise(seed, beta).tobytes(), dtype="f4")
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = True
            self.textures.append((i, name, tex))

    def draw(self, cam, system, T: float) -> None:
        import moderngl
        p = self.prog
        for i, name, tex in self.textures:
            tex.use(location=i)
            if name in p:
                p[name] = i
        vals = {
            "res": tuple(float(v) for v in self.display.size),
            "center": (float(cam.center_x), float(cam.center_y)),
            "zoom": float(cam.zoom),
            "star_pos": (float(system.star.x), float(system.star.y)),
            "star_r": float(system.star.radius),
            "sys_r": float(system.radius),
            "T": float(T),
            "collapse": COLLAPSE,
            "power": float(power_for(system)),
            "hyper": 1.0 if hyper_for(system) else 0.0,
            "menace": float(menace_for(system)),
        }
        for k, v in vals.items():
            if k in p:
                p[k] = v
        ctx = self.display.ctx
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        self.vao.render(moderngl.TRIANGLE_STRIP)
        ctx.disable(moderngl.BLEND)
