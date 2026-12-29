#!/usr/bin/env python3
"""Free Python Physics Shorts Starter — 1 Arena Demo.

A single-file, code-only taste of the Neon Physics Shorts Kit:
SWORD vs DAGGER, one neon arena, 1080x1920 @ 60 fps, about 10 seconds,
with a K.O. slow-motion finish and an auto-generated vote endcard.

    python starter_demo.py                     # renders demo_battle.mp4
    python starter_demo.py --seed 7            # a different fight, same format
    python starter_demo.py --sim-only          # instant match report (no video)
    python starter_demo.py --no-audio          # video only
    python starter_demo.py --out my_fight.mp4  # custom output path

Requirements: Python 3.10+, numpy, Pillow, and ffmpeg (libx264 + AAC) on PATH.
Everything is drawn in code (Pillow) and the soundtrack is synthesized in code (NumPy).
No image assets, no stock footage, no generative-AI services, no API keys, no credits.

The full kit (29 weapons, 4 presets, any matchup, parry hit-stop, seamless loop) is here:
    https://neonphysicskit.gumroad.com/l/neon-physics-shorts-kit
"""
import argparse
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_PATH = os.path.join(HERE, "assets", "fonts", "Anton-Regular.ttf")

# ------------------------------------------------------------------ canvas
W, H, FPS = 1080, 1920, 60
DT = 1.0 / FPS
BG = (7, 9, 19)
GRID = (16, 24, 42)
GRID_HI = (26, 40, 68)
AX0, AY0, AX1, AY1 = 26, 424, 1054, 1452          # arena rectangle
R_BALL = 80

# ------------------------------------------------------------------ arena demo preset
# A 10-second teaser: 3.5x damage, 0.8 s slow-mo KO, 2.2 s endcard, 0.55 s loop fade.
MATCH_TAG = "TEASER 01"
SLOW_DUR = 0.8
SLOW_RATE = 0.5
OUTRO = 2.2
LOOP_FADE = 0.55
CTA_LEAD = 1.5
DAMAGE_MULT = 3.5
AMP = 0.28
START_DX, START_DY, START_SPEED = 300.0, 180.0, 880.0
ANG_JITTER, PHASE_B = 0.16, 0.7
TARGET_DUR, TOLERANCE, SEARCH_SPAN = 10.0, 0.6, 800
HOOK_MAIN, HOOK_TAG = "WHO WINS?", "+DMG PER HIT"
VOTE = "COMMENT: SWORD or DAGGER!"
CTA_TOP, CTA_LEAD_TEXT = "NEXT MATCH?", "COMMENT:"
CTA_OPT_L, CTA_OPT_R = "SWORD", "DAGGER"
CTA_FOOTER = "ONE COMMENT = ONE VOTE"

WEAPONS = {
    "SWORD": dict(name="SWORD", kind="sword", L=330, atk=5.0, grow=0.26, cool=0.48,
                  cool_exp=0.10, omega=3.1, rate=1.07, spin_max=1.6, stat_w="SPIN",
                  edge=(8, 24, 54), mid=(60, 112, 200), core=(248, 252, 255),
                  blade=(140, 190, 255), fuller=(224, 238, 255), handle=(116, 140, 190),
                  glow=(110, 176, 255), light=(200, 226, 255)),
    "DAGGER": dict(name="DAGGER", kind="dagger", L=252, atk=3.2, grow=0.14, cool=0.34,
                   cool_exp=0.28, omega=3.6, rate=1.12, spin_max=3.4, stat_w="SPIN",
                   edge=(4, 46, 26), mid=(40, 152, 92), core=(246, 255, 250),
                   blade=(110, 244, 168), fuller=(206, 255, 230), handle=(96, 176, 136),
                   glow=(84, 236, 156), light=(188, 255, 222)),
}
LEFT, RIGHT = WEAPONS["SWORD"], WEAPONS["DAGGER"]

_fonts = {}


def F(size):
    k = max(8, int(size))
    if k not in _fonts:
        _fonts[k] = ImageFont.truetype(FONT_PATH, k)
    return _fonts[k]


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def sstep(t):
    t = clamp(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def fit_font(d, text, size, max_w, floor=20):
    s = size
    while s > floor and d.textlength(text, font=F(s)) > max_w:
        s -= 2
    return F(s)


# ------------------------------------------------------------------ time warp
def s_to_v(ts, t_ko):
    s0 = t_ko - SLOW_DUR
    if ts <= s0:
        return ts
    return s0 + (ts - s0) / SLOW_RATE


def v_to_s_at(tv, t_ko):
    s0 = t_ko - SLOW_DUR
    if tv <= s0:
        return tv
    return s0 + (tv - s0) * SLOW_RATE


def video_dur(t_ko):
    return s_to_v(t_ko, t_ko) + OUTRO


# ------------------------------------------------------------------ physics (60 Hz, deterministic)
class Ball:
    def __init__(self, side, pal, x, y, vx, vy, hp=100.0):
        self.side, self.pal = side, pal
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.omega = pal["omega"]
        self.blade = pal["L"] * 0.95
        self.atk = pal["atk"]
        self.hp = hp
        self.omega0 = pal["omega"]
        self.cool_base = pal["cool"]
        self.r = R_BALL
        self.ang = random.uniform(0, math.tau)
        self.cool = 0.0
        self.hits = 0
        self.spike = 1.0
        self.flash = 0.0
        self.trail = []
        self.base_speed = math.hypot(vx, vy)


class Sim:
    def __init__(self, seed=1):
        random.seed(seed)
        self.t = 0.0
        self.events = []
        cx, cy = (AX0 + AX1) / 2, (AY0 + AY1) / 2
        sp = START_SPEED
        self.a = Ball("l", LEFT, cx - START_DX, cy + START_DY, sp, -sp * 0.3714)
        self.b = Ball("r", RIGHT, cx + START_DX, cy - START_DY, -sp * 0.9857, sp * 0.3714)
        self.balls = [self.a, self.b]
        self.a.ang = math.atan2(self.b.y - self.a.y, self.b.x - self.a.x) + random.uniform(-ANG_JITTER, ANG_JITTER)
        self.b.ang = math.atan2(self.a.y - self.b.y, self.a.x - self.b.x) + random.uniform(-ANG_JITTER, ANG_JITTER)
        for bl in self.balls:
            bl.x += random.uniform(-26, 26)
            bl.y += random.uniform(-26, 26)
        self.ko = None
        self.phase = [0.0, PHASE_B]
        self.frozen = False
        self.freeze_until = -1.0
        self.parry_cd = 0.0
        self.was_cross = False
        self.parries = []

    def steer(self, b, foe, i, dt):
        mx, my = (AX0 + AX1) / 2, (AY0 + AY1) / 2
        dx, dy = foe.x - b.x, foe.y - b.y
        d = math.hypot(dx, dy) + 1e-6
        ux, uy = dx / d, dy / d
        cxv, cyv = mx - b.x, my - b.y
        dc = math.hypot(cxv, cyv) + 1e-6
        w = 3.0 * max(0.0, dc / 240.0 - 1.0)
        if w > 0:
            ux += cxv / dc * w
            uy += cyv / dc * w
        base = math.atan2(uy, ux) + math.sin(self.t * 1.35 + self.phase[i]) * AMP
        cur = math.atan2(b.vy, b.vx)
        cur += clamp((base - cur + math.pi) % math.tau - math.pi, -3.4 * dt, 3.4 * dt)
        sp = b.base_speed * (1.0 + 0.18 * math.sin(self.t * 2.1 + self.phase[i] * 2)) * b.spike
        b.vx, b.vy = math.cos(cur) * sp, math.sin(cur) * sp

    def blade_hit(self, att, vic):
        x1, y1 = att.x, att.y
        x2 = x1 + math.cos(att.ang) * att.blade
        y2 = y1 + math.sin(att.ang) * att.blade
        dx, dy = x2 - x1, y2 - y1
        L2 = dx * dx + dy * dy
        u = 0.0 if L2 == 0 else clamp(((vic.x - x1) * dx + (vic.y - y1) * dy) / L2, 0, 1)
        cx, cy = x1 + u * dx, y1 + u * dy
        d = math.hypot(vic.x - cx, vic.y - cy)
        if d <= vic.r:
            nx, ny = (vic.x - cx) / (d + 1e-6), (vic.y - cy) / (d + 1e-6)
            return True, vic.x - nx * vic.r, vic.y - ny * vic.r
        return False, 0, 0

    def blade_seg(self, b):
        return ((b.x, b.y), (b.x + math.cos(b.ang) * b.blade, b.y + math.sin(b.ang) * b.blade))

    @staticmethod
    def _cross_x(p1, p2, p3, p4):
        x1, y1 = p1
        x2, y2 = p2
        x3, y3 = p3
        x4, y4 = p4
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-9:
            return None
        a = x1 * y2 - y1 * x2
        b = x3 * y4 - y3 * x4
        return ((a * (x3 - x4) - (x1 - x2) * b) / den,
                (a * (y3 - y4) - (y1 - y2) * b) / den)

    def check_parry(self):
        (p1, p2), (p3, p4) = self.blade_seg(self.a), self.blade_seg(self.b)

        def ori(pa, pb, pc):
            v = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0])
            return 0 if abs(v) < 1e-6 else (1 if v > 0 else -1)

        d1, d2 = ori(p3, p4, p1), ori(p3, p4, p2)
        d3, d4 = ori(p1, p2, p3), ori(p1, p2, p4)
        if not (d1 * d2 < 0 and d3 * d4 < 0):
            self.was_cross = False
            return
        c = self._cross_x(p1, p2, p3, p4)
        if c is None:
            return
        px, py = c
        if math.hypot(px - self.a.x, py - self.a.y) < 0.52 * self.a.blade or \
           math.hypot(px - self.b.x, py - self.b.y) < 0.52 * self.b.blade:
            return
        if self.was_cross or self.parry_cd > 0:
            return
        self.was_cross = True
        self.parry_cd = 0.90
        self.freeze_until = self.t + 0.10
        a, b = self.a, self.b
        d = math.hypot(b.x - a.x, b.y - a.y) + 1e-6
        nx, ny = (b.x - a.x) / d, (b.y - a.y) / d
        a.x -= nx * 9
        a.y -= ny * 9
        b.x += nx * 9
        b.y += ny * 9
        a.spike, b.spike = 1.55, 1.55
        a.omega, b.omega = -a.omega, -b.omega
        self.parries.append(round(self.t, 3))
        self.events.append([round(self.t, 3), "parry", 0, round(px, 1), round(py, 1)])

    def step(self, dt):
        if self.frozen:
            self.t += dt
            return
        if self.t < self.freeze_until:
            self.t += dt
            return
        self.t += dt
        self.parry_cd = max(0.0, self.parry_cd - dt)
        for b in self.balls:
            b.spike = 1.0 + (b.spike - 1.0) * 0.86
        for i, b in enumerate(self.balls):
            self.steer(b, self.balls[1 - i], i, dt)
        for b in self.balls:
            b.x += b.vx * dt
            b.y += b.vy * dt
            b.ang += b.omega * dt
            b.cool = max(0.0, b.cool - dt)
            b.flash = max(0.0, b.flash - dt)
            if b.x - b.r < AX0:
                b.x, b.vx = AX0 + b.r, abs(b.vx)
                self.events.append([round(self.t, 3), "wall", b.side, b.x, b.y])
            if b.x + b.r > AX1:
                b.x, b.vx = AX1 - b.r, -abs(b.vx)
                self.events.append([round(self.t, 3), "wall", b.side, b.x, b.y])
            if b.y - b.r < AY0:
                b.y, b.vy = AY0 + b.r, abs(b.vy)
                self.events.append([round(self.t, 3), "wall", b.side, b.x, b.y])
            if b.y + b.r > AY1:
                b.y, b.vy = AY1 - b.r, -abs(b.vy)
                self.events.append([round(self.t, 3), "wall", b.side, b.x, b.y])
            b.trail.append((b.x, b.y))
            if len(b.trail) > 16:
                b.trail.pop(0)

        a, b = self.a, self.b
        d = math.hypot(b.x - a.x, b.y - a.y)
        if d < a.r + b.r and d > 1e-6:
            nx, ny = (b.x - a.x) / d, (b.y - a.y) / d
            ov = a.r + b.r - d
            a.x -= nx * ov / 2
            a.y -= ny * ov / 2
            b.x += nx * ov / 2
            b.y += ny * ov / 2
            p = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny
            if p > 0:
                a.vx -= p * nx
                a.vy -= p * ny
                b.vx += p * nx
                b.vy += p * ny
                for bl in (a, b):
                    sp = math.hypot(bl.vx, bl.vy) or 1
                    bl.vx, bl.vy = bl.vx / sp * bl.base_speed, bl.vy / sp * bl.base_speed
                self.events.append([round(self.t, 3), "bump", 0, (a.x + b.x) / 2, (a.y + b.y) / 2])

        self.check_parry()

        for att, vic in ((a, b), (b, a)):
            if att.cool > 0 or vic.hp <= 0:
                continue
            ok, hx, hy = self.blade_hit(att, vic)
            if ok:
                pal = att.pal
                dmg = att.atk * DAMAGE_MULT
                vic.hp = max(0.0, vic.hp - dmg)
                att.hits += 1
                vic.flash = 0.25
                att.cool = att.cool_base
                self.events.append([round(self.t, 3), "hit", att.side, round(dmg, 1),
                                    round(vic.hp, 1), att.hits, hx, hy])
                att.atk += pal["grow"]
                sgn = -1.0 if att.omega < 0 else 1.0
                att.omega = sgn * min(abs(att.omega) * pal["rate"], att.omega0 * pal["spin_max"])
                if pal["cool_exp"]:
                    att.cool_base = pal["cool"] / (max(1.0, abs(att.omega) / att.omega0) ** pal["cool_exp"])
                if vic.hp <= 0:
                    self.frozen = True
                    self.ko = dict(t=round(self.t, 3), winner=att.side, loser=vic.side,
                                   x=vic.x, y=vic.y)
                    self.events.append([round(self.t, 3), "ko", att.side, vic.x, vic.y])

    def run(self, limit=120.0):
        while self.ko is None and self.t < limit:
            self.step(DT)
        return self.ko


def evaluate_seed(seed, limit=60.0):
    s = Sim(seed)
    ko = s.run(limit=limit)
    if not ko:
        return None
    hp_winner = s.a.hp if ko["winner"] == "l" else s.b.hp
    return dict(seed=seed, ko_t=ko["t"], winner=ko["winner"], video=video_dur(ko["t"]),
                hits_l=s.a.hits, hits_r=s.b.hits, parries=len(s.parries), hp_winner=hp_winner)


def select_seed(base_seed, target=TARGET_DUR, tolerance=TOLERANCE, span=SEARCH_SPAN, quiet=False):
    """Pick the seed whose total length lands closest to the 10 s target.

    Seeds from base_seed onwards are simulated; the liveliest fight inside +-tolerance
    (both sides landing hits, parries, closest length) wins.
    """
    evals = []
    first_inside = None
    for seed in range(base_seed, base_seed + max(1, span)):
        ev = evaluate_seed(seed)
        if ev:
            evals.append(ev)
        if ev and abs(ev["video"] - target) <= tolerance:
            if first_inside is None:
                first_inside = seed
            if seed - first_inside >= 60:
                break
    if not evals:
        raise SystemExit("No KO found in %d seeds." % span)
    inside = [e for e in evals if abs(e["video"] - target) <= tolerance]

    def score(e):
        both = 0 if min(e["hits_l"], e["hits_r"]) >= 2 else 1
        par = 0 if e["parries"] >= 1 else 1
        return (both, par, round(abs(e["video"] - target), 2), -e["parries"], e["seed"])

    if inside:
        best = sorted(inside, key=score)[0]
        best["matched"] = True
    else:
        best = sorted(evals, key=lambda e: (abs(e["video"] - target), e["seed"]))[0]
        best["matched"] = False
    return best


# ------------------------------------------------------------------ sprites (drawn in code)
def build_bg():
    top, bottom = np.array((9, 12, 26), np.float32), np.array((5, 7, 15), np.float32)
    ramp = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    arr = (top * (1 - ramp) + bottom * ramp).astype(np.uint8)
    arr = np.repeat(arr, W, axis=1)
    im = Image.fromarray(arr, "RGB")
    d = ImageDraw.Draw(im)
    step = 54
    for x in range(0, W + step, step):
        d.line([(x, 0), (x, H)], fill=GRID, width=1)
    for y in range(0, H, step):
        d.line([(0, y), (W, y)], fill=GRID, width=1)
    d.rectangle([AX0, AY0, AX1, AY1], fill=(10, 14, 28))
    for x in range(AX0, AX1 + 1, step):
        d.line([(x, AY0), (x, AY1)], fill=GRID_HI, width=1)
    for y in range(AY0, AY1 + 1, step):
        d.line([(AX0, y), (AX1, y)], fill=GRID_HI, width=1)

    neon = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    nd = ImageDraw.Draw(neon)
    nd.rounded_rectangle([AX0, AY0, AX1, AY1], radius=18, outline=(28, 206, 240, 245), width=7)
    m, w = 90, 12
    for (x, y, sx, sy) in [(AX0, AY0, 1, 1), (AX1, AY0, -1, 1), (AX0, AY1, 1, -1), (AX1, AY1, -1, -1)]:
        nd.line([(x, y), (x + sx * m, y)], fill=(255, 176, 64, 255), width=w)
        nd.line([(x, y), (x, y + sy * m)], fill=(255, 176, 64, 255), width=w)
    n_rgb = Image.new("RGB", (W, H), (0, 0, 0))
    n_rgb.paste(neon, (0, 0), neon)
    soft = n_rgb.filter(ImageFilter.GaussianBlur(radius=22)).point(lambda v: int(v * 0.75))
    out = ImageChops.add(Image.alpha_composite(im.convert("RGBA"), neon).convert("RGB"), soft)
    out = ImageChops.add(out, n_rgb.point(lambda v: int(v * 0.5)))

    vig = Image.new("L", (W // 4, H // 4), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-W // 8, -H // 10, W // 4 + W // 8, H // 4 + H // 10], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(40)).resize((W, H), Image.BILINEAR)
    dark = Image.new("RGB", (W, H), (0, 0, 0))
    return Image.composite(out, Image.blend(out, dark, 0.45), vig).convert("RGBA")


def sphere_sprite(pal, R=R_BALL):
    """Glossy neon sphere plus a soft halo, antialiased via 2x supersampling."""
    ss = 2
    rad = R * ss
    pad = 42 * ss
    n = 2 * (rad + pad)
    c = n / 2.0
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    dx = (xx - c) / rad
    dy = (yy - c) / rad
    d = np.sqrt(dx * dx + dy * dy)
    edge = np.array(pal["edge"], np.float32)
    mid = np.array(pal["mid"], np.float32)
    light = np.array(pal["light"], np.float32)
    glow = np.array(pal["glow"], np.float32)
    core = np.array(pal["core"], np.float32)
    t = np.clip(d, 0, 1)[..., None]
    body = edge + (mid - edge) * np.clip(1.0 - t ** 1.8, 0, 1)
    hl = np.clip(1.0 - np.sqrt((dx + 0.30) ** 2 + (dy + 0.32) ** 2) / 0.95, 0, 1)[..., None]
    body = body + (light - body) * (hl ** 1.4) * 0.70
    hl2 = np.clip(1.0 - np.sqrt((dx + 0.36) ** 2 + (dy + 0.38) ** 2) / 0.34, 0, 1)[..., None]
    body = body + (core - body) * (hl2 ** 2) * 0.85
    alpha = np.clip((1.0 - d) * rad / 1.8, 0, 1)
    halo = np.exp(-(np.clip(d - 1.0, 0, None) / 0.30) ** 2) * (1.0 - alpha) * 0.55
    a = np.clip(alpha + halo, 0, 1)
    rgb = body * alpha[..., None] + glow * (1.0 - alpha)[..., None]
    out = np.dstack([np.clip(rgb, 0, 255), a * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA").resize((n // ss, n // ss), Image.LANCZOS)


def weapon_sprite(pal):
    """Sharp blade silhouette pointing along +x from the sprite centre."""
    L = pal["L"]
    pad = 24
    S = 2 * (L + pad)
    cx = cy = S / 2.0
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tip = cx + L
    if pal["kind"] == "sword":
        bw, base = 15, cx + 80
        pts = [(base, cy - bw), (tip - 72, cy - bw), (tip, cy), (tip - 72, cy + bw), (base, cy + bw)]
        d.polygon(pts, fill=pal["blade"] + (255,))
        d.line([(base + 10, cy), (tip - 66, cy)], fill=pal["fuller"] + (255,), width=5)
        d.line([(base + 2, cy - bw + 5), (tip - 74, cy - bw + 5)], fill=pal["core"] + (255,), width=4)
        d.rounded_rectangle([cx + 62, cy - 50, cx + 82, cy + 50], radius=9, fill=pal["light"] + (255,))
        d.rounded_rectangle([cx + 6, cy - 12, cx + 64, cy + 12], radius=10, fill=pal["handle"] + (255,))
        d.ellipse([cx - 8, cy - 17, cx + 26, cy + 17], fill=pal["light"] + (255,))
    else:  # dagger
        bw, base = 21, cx + 62
        pts = [(base, cy - bw), (tip - 58, cy - bw), (tip, cy), (tip - 58, cy + bw), (base, cy + bw)]
        d.polygon(pts, fill=pal["blade"] + (255,))
        d.line([(base + 10, cy), (tip - 50, cy)], fill=pal["fuller"] + (255,), width=6)
        d.line([(base + 2, cy - bw + 5), (tip - 60, cy - bw + 5)], fill=pal["core"] + (255,), width=4)
        d.rounded_rectangle([cx + 44, cy - 36, cx + 64, cy + 36], radius=9, fill=pal["light"] + (255,))
        d.rounded_rectangle([cx + 2, cy - 15, cx + 48, cy + 15], radius=11, fill=pal["handle"] + (255,))
        d.ellipse([cx - 10, cy - 20, cx + 24, cy + 20], fill=pal["light"] + (255,))
    return im


def ghost_of(spr, gain=0.30):
    g = spr.copy()
    g.putalpha(spr.getchannel("A").point(lambda v: int(v * gain)))
    return g


def icon_of(spr, height=58):
    bb = spr.getbbox() or (0, 0, spr.size[0], spr.size[1])
    crop = spr.crop(bb)
    r = height / float(crop.size[1])
    return crop.resize((max(1, int(round(crop.size[0] * r))), height), Image.LANCZOS)


# ------------------------------------------------------------------ renderer
class Renderer:
    def __init__(self, seed):
        self.seed = seed
        self.t_ko = Sim(seed).run()["t"]
        self.sim = Sim(seed)
        self.bg = build_bg()
        self.sphere = {"l": sphere_sprite(LEFT), "r": sphere_sprite(RIGHT)}
        self.wspr = {"l": weapon_sprite(LEFT), "r": weapon_sprite(RIGHT)}
        self.ghost = {k: ghost_of(self.wspr[k], 0.34) for k in self.wspr}
        self.ghost2 = {k: ghost_of(self.wspr[k], 0.17) for k in self.wspr}
        self.icon = {"l": icon_of(self.wspr["l"], 58), "r": icon_of(self.wspr["r"], 58)}
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).rounded_rectangle([AX0 + 4, AY0 + 4, AX1 - 4, AY1 - 4], radius=16, fill=255)
        self.mask = m
        self.parts, self.pops, self.rings = [], [], []
        self.shake = self.flash = 0.0
        self.seen = 0
        self.last_eat = 0.0
        self.ko_t = None
        self.ko_side = None
        self.opening = None
        self.zx, self.zy, self.zk = W / 2, (AY0 + AY1) / 2, 1.0
        self.tv = 0.0
        tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        self.f_wins = fit_font(tmp, "DAGGER WINS", 86, W - 130)
        self.f_vote = fit_font(tmp, VOTE, 40, W - 210)
        self.f_cta_top = fit_font(tmp, CTA_TOP, 122, W - 240)
        self.f_cta_opt = fit_font(tmp, CTA_OPT_L + "  or  " + CTA_OPT_R, 62, W - 330)
        self.cta = self.build_cta(tmp)

    def reset(self):
        self.sim = Sim(self.seed)
        self.parts, self.pops, self.rings = [], [], []
        self.shake = self.flash = 0.0
        self.seen = 0
        self.last_eat = 0.0
        self.ko_t = None
        self.ko_side = None
        self.zx, self.zy, self.zk = W / 2, (AY0 + AY1) / 2, 1.0

    def pal_of(self, side):
        return LEFT if side == "l" else RIGHT

    def spawn_hit(self, x, y, pal, power=1.0):
        for _ in range(int(16 * power)):
            a = random.uniform(0, math.tau)
            sp = random.uniform(180, 620) * power
            self.parts.append(dict(x=x, y=y, vx=math.cos(a) * sp, vy=math.sin(a) * sp,
                                   life=random.uniform(0.16, 0.42), age=0.0,
                                   col=random.choice([(255, 255, 255), (255, 232, 170), pal["glow"]]),
                                   size=random.uniform(2.2, 5.0)))
        self.rings.append(dict(x=x, y=y, r=6.0, life=0.20, age=0.0, col=pal["light"]))

    def eat_events(self):
        ev = self.sim.events
        jumped = self.sim.t - self.last_eat > 0.1
        skip_before = self.sim.t - 0.05
        while self.seen < len(ev):
            e = ev[self.seen]
            self.seen += 1
            if jumped and e[0] < skip_before and e[1] in ("hit", "wall", "bump", "parry"):
                continue
            if e[1] == "hit":
                _, _, side, dmg, hp, n, hx, hy = e
                pal = self.pal_of(side)
                self.spawn_hit(hx, hy, pal, 1.3)
                self.shake = max(self.shake, 14.0)
                self.flash = 0.10
                px_, py_ = hx + random.uniform(-30, 30), hy - 56
                for q in self.pops:
                    if abs(q["x"] - px_) < 170 and abs(q["y"] - py_) < 80:
                        py_ = q["y"] - 58
                self.pops.append(dict(x=px_, y=py_, text=f"-{dmg:g}", age=0.0, life=0.55,
                                      col=(255, 255, 255), size=48, vy=-95))
                who = self.sim.a if side == "l" else self.sim.b
                foe = self.sim.b if side == "l" else self.sim.a
                if any(q["text"] == "+ATK" and q["age"] < 1.5 for q in self.pops):
                    continue
                side_sgn = 1.0 if who.x >= foe.x else -1.0
                tx = clamp(who.x + side_sgn * 175, AX0 + 70, AX1 - 70)
                ty = clamp(who.y - 195, AY0 + 60, AY1 - 60)
                for _ in range(4):
                    if not any(abs(q["x"] - tx) < 155 and abs(q["y"] - ty) < 62 for q in self.pops):
                        break
                    ty = clamp(ty - 64, AY0 + 60, AY1 - 60)
                self.pops.append(dict(x=tx, y=ty, text="+ATK", age=0.0, life=0.70,
                                      col=pal["light"], size=32, vy=-46))
            elif e[1] == "wall":
                _, _, side, x, y = e
                self.spawn_hit(x, y, self.pal_of(side), 0.35)
                self.shake = max(self.shake, 2.5)
            elif e[1] == "bump":
                _, _, _, x, y = e
                self.spawn_hit(x, y, LEFT, 0.65)
                self.shake = max(self.shake, 5.0)
            elif e[1] == "parry":
                _, _, _, x, y = e
                for _ in range(44):
                    a = random.uniform(0, math.tau)
                    sp = random.uniform(240, 1250)
                    self.parts.append(dict(x=x, y=y, vx=math.cos(a) * sp, vy=math.sin(a) * sp,
                                           life=random.uniform(0.20, 0.55), age=0.0,
                                           col=random.choice([(255, 255, 255), (255, 236, 190), (190, 255, 236)]),
                                           size=random.uniform(2.6, 6.0)))
                self.rings.append(dict(x=x, y=y, r=10.0, life=0.30, age=0.0, col=(255, 255, 255)))
                self.rings.append(dict(x=x, y=y, r=26.0, life=0.42, age=0.0, col=(255, 226, 160)))
                self.pops.append(dict(x=x, y=y - 104, text="PARRY", age=0.0, life=0.62,
                                      col=(255, 246, 216), size=40, vy=-58))
                self.shake = max(self.shake, 26.0)
                self.flash = max(self.flash, 0.13)
            elif e[1] == "ko":
                _, _, side, x, y = e
                self.ko_t = self.sim.t
                self.ko_side = side
                self.pops = []
                pal = self.pal_of(side)
                for _ in range(58):
                    a = random.uniform(0, math.tau)
                    sp = random.uniform(200, 1500)
                    self.parts.append(dict(x=x, y=y, vx=math.cos(a) * sp, vy=math.sin(a) * sp,
                                           life=random.uniform(0.3, 0.8), age=0.0,
                                           col=random.choice([(255, 255, 255), pal["glow"], (255, 220, 140)]),
                                           size=random.uniform(3, 8)))
                self.rings.append(dict(x=x, y=y, r=10.0, life=0.40, age=0.0, col=(255, 255, 255)))
                self.shake = 30.0
                self.flash = 0.16
        self.last_eat = self.sim.t

    def update_fx(self, dt):
        for p in self.parts:
            p["age"] += dt
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["vx"] *= 0.92
            p["vy"] *= 0.92
        self.parts = [p for p in self.parts if p["age"] < p["life"]]
        for q in self.pops:
            q["age"] += dt
            q["y"] += q["vy"] * dt
            q["vy"] *= 0.90
        self.pops = [q for q in self.pops if q["age"] < q["life"]]
        for r in self.rings:
            r["age"] += dt
            r["r"] += 520 * dt
        self.rings = [r for r in self.rings if r["age"] < r["life"]]
        self.shake = max(0.0, self.shake - dt * 42)
        self.flash = max(0.0, self.flash - dt)

    def draw_action(self, t):
        act = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ad = ImageDraw.Draw(act)

        # motion trails
        for b in self.sim.balls:
            pal = b.pal
            n = len(b.trail)
            for i, (tx, ty) in enumerate(b.trail[:-1]):
                f = (i + 1) / n
                if self.sim.ko and b.side != self.ko_side:
                    continue
                rr = b.r * (0.34 + 0.60 * f)
                a = int(185 * f * f)
                ad.ellipse([tx - rr, ty - rr, tx + rr, ty + rr], fill=pal["mid"] + (a,))

        # blades with two motion ghosts
        for b in self.sim.balls:
            if self.sim.ko and b.side != self.ko_side:
                continue
            box = self.wspr[b.side].size[0]
            for g, lag in ((self.ghost2[b.side], 0.30), (self.ghost[b.side], 0.15)):
                rot = g.rotate(-math.degrees(b.ang - lag), resample=Image.BILINEAR, expand=False)
                act.alpha_composite(rot, (int(b.x - box / 2), int(b.y - box / 2)))
            rot = self.wspr[b.side].rotate(-math.degrees(b.ang), resample=Image.BILINEAR, expand=False)
            act.alpha_composite(rot, (int(b.x - box / 2), int(b.y - box / 2)))

        # spheres
        for b in self.sim.balls:
            if self.ko_side and b.side != self.ko_side and self.sim.ko:
                if self.tv - s_to_v(self.sim.ko["t"], self.t_ko) > 0.10:
                    continue
            sph = self.sphere[b.side]
            act.alpha_composite(sph, (int(b.x - sph.size[0] / 2), int(b.y - sph.size[1] / 2)))
            if b.flash > 0:
                a = int(200 * (b.flash / 0.25))
                ad.ellipse([b.x - b.r - 8, b.y - b.r - 8, b.x + b.r + 8, b.y + b.r + 8],
                           outline=(255, 255, 255, a), width=9)

        # sparks / rings
        for p in self.parts:
            k = 1 - p["age"] / p["life"]
            a = int(255 * k)
            w2 = max(1, int(p["size"] * k))
            ad.line([(p["x"], p["y"]), (p["x"] - p["vx"] * 0.02, p["y"] - p["vy"] * 0.02)],
                    fill=p["col"] + (a,), width=w2)
        for r in self.rings:
            k = 1 - r["age"] / r["life"]
            ad.ellipse([r["x"] - r["r"], r["y"] - r["r"], r["x"] + r["r"], r["y"] + r["r"]],
                       outline=r["col"] + (int(220 * k),), width=max(1, int(8 * k)))

        # cheap bloom: blurred low-res copy of the whole action layer underneath
        glow = act.resize((W // 4, H // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(radius=5))
        glow = glow.resize((W, H), Image.BILINEAR)
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        out.alpha_composite(glow)
        out.alpha_composite(act)
        out.putalpha(ImageChops.multiply(out.getchannel("A"), self.mask))
        return out

    def pill(self, im, x, y, text, fill, outline):
        d = ImageDraw.Draw(im)
        f = F(32)
        tw = d.textlength(text, font=f)
        d.rounded_rectangle([x, y, x + tw + 40, y + 52], radius=12, fill=(18, 24, 42, 238),
                            outline=outline, width=2)
        d.text((x + 20, y + 8), text, font=f, fill=fill)

    def build_cta(self, tmp):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        x0, x1 = 62, W - 62
        inner = x1 - x0 - 88
        pad = 30
        f1 = fit_font(d, CTA_TOP, 124, inner)
        f2 = F(33)
        f3 = F(24)
        opt_txt = CTA_OPT_L + "  or  " + CTA_OPT_R
        f4 = fit_font(d, opt_txt, 62, inner - 70)
        tb = d.textbbox((0, 0), CTA_TOP, font=f1, stroke_width=10)
        h1 = tb[3] - tb[1]
        lead_txt = CTA_LEAD_TEXT
        h2 = 40
        ob = d.textbbox((0, 0), opt_txt, font=f4, stroke_width=8)
        h4 = ob[3] - ob[1]
        gap1, gap2, gap3, gap4 = 16, 20, 12, 18
        lead_block = gap1 + 5 + gap2 + h2 + gap3
        content = pad + h1 + lead_block + h4 + gap4 + 30 + pad
        y0 = int((AY0 + AY1) / 2 - content / 2)
        y1 = y0 + content
        d.rounded_rectangle([x0, y0, x1, y1], radius=48, fill=(10, 13, 28, 247),
                            outline=(255, 176, 64, 240), width=6)
        d.rounded_rectangle([x0 + 13, y0 + 13, x1 - 13, y1 - 13], radius=38,
                            outline=(255, 106, 196, 95), width=2)
        cx = W / 2
        yy = y0 + pad
        d.text((cx - d.textlength(CTA_TOP, font=f1) / 2, yy - tb[1]), CTA_TOP, font=f1,
               fill=(255, 255, 255), stroke_width=10, stroke_fill=(6, 8, 18))
        yy += h1 + gap1
        d.line([(cx - 176, yy), (cx + 176, yy)], fill=(255, 176, 64, 220), width=5)
        yy += gap2
        d.text((cx - d.textlength(lead_txt, font=f2) / 2, yy), lead_txt, font=f2,
               fill=(255, 214, 168), stroke_width=5, stroke_fill=(6, 8, 18))
        yy += h2 + gap3
        # option words take their weapon colour
        wl = d.textlength(CTA_OPT_L, font=f4)
        wr = d.textlength(CTA_OPT_R, font=f4)
        wm = d.textlength("  or  ", font=f4)
        x = cx - (wl + wm + wr) / 2
        d.text((x, yy - ob[1]), CTA_OPT_L, font=f4, fill=LEFT["light"], stroke_width=8, stroke_fill=(6, 8, 18))
        x += wl
        d.text((x, yy - ob[1]), "  or  ", font=f4, fill=(255, 255, 255), stroke_width=8, stroke_fill=(6, 8, 18))
        x += wm
        d.text((x, yy - ob[1]), CTA_OPT_R, font=f4, fill=RIGHT["light"], stroke_width=8, stroke_fill=(6, 8, 18))
        yy += h4 + gap4
        d.text((cx - d.textlength(CTA_FOOTER, font=f3) / 2, yy), CTA_FOOTER, font=f3, fill=(190, 200, 228))
        return lay

    def top_hud(self, im):
        """Hook line, matchup row, HUD pills, HP bars and stat read-outs."""
        d = ImageDraw.Draw(im)
        a, b = self.sim.a, self.sim.b

        self.pill(im, 46, 48, MATCH_TAG, (255, 236, 214), (255, 176, 64, 220))
        fr = F(26)
        twr = d.textlength(HOOK_TAG, font=fr)
        rx1 = 1034
        d.rounded_rectangle([rx1 - twr - 34, 50, rx1, 100], radius=12, fill=(14, 18, 34, 228),
                            outline=(255, 176, 64, 200), width=2)
        d.text((rx1 - twr - 17, 60), HOOK_TAG, font=fr, fill=(255, 214, 168))

        # "WHO WINS?"
        f1 = fit_font(d, HOOK_MAIN, 88, W - 360)
        tw = d.textlength(HOOK_MAIN, font=f1)
        d.text((W / 2 - tw / 2, 96), HOOK_MAIN, font=f1, fill=(255, 255, 255),
               stroke_width=10, stroke_fill=(6, 8, 18))

        # matchup row: [icon] SWORD  vs  DAGGER [icon]
        name_f = F(46)
        fv = F(36)
        nl, nr = LEFT["name"], RIGHT["name"]
        il, ir = self.icon["l"], self.icon["r"].transpose(Image.FLIP_LEFT_RIGHT)
        gap, side = 14, 34
        wl, wr = d.textlength(nl, font=name_f), d.textlength(nr, font=name_f)
        wv = d.textlength("vs", font=fv)
        total = il.size[0] + gap + wl + side + wv + side + wr + gap + ir.size[0]
        x = W / 2 - total / 2
        y = 230
        im.alpha_composite(il, (int(x), y + 4))
        x += il.size[0] + gap
        d.text((x, y), nl, font=name_f, fill=LEFT["light"], stroke_width=7, stroke_fill=(6, 8, 18))
        x += wl + side
        d.text((x, y + 12), "vs", font=fv, fill=(255, 255, 255), stroke_width=6, stroke_fill=(6, 8, 18))
        x += wv + side
        d.text((x, y), nr, font=name_f, fill=RIGHT["light"], stroke_width=7, stroke_fill=(6, 8, 18))
        x += wr + gap
        im.alpha_composite(ir, (int(x), y + 4))

        # HP bars
        bx0, bx1, by0, by1 = 64, 500, 306, 348
        cx0, cx1 = 580, 1016
        for (x0, x1, ball, right) in ((bx0, bx1, a, False), (cx0, cx1, b, True)):
            d.rounded_rectangle([x0, by0, x1, by1], radius=12, fill=(22, 28, 46),
                                outline=(58, 70, 100), width=2)
            frac = clamp(ball.hp / 100.0, 0, 1)
            wfill = int((x1 - x0 - 8) * frac)
            if wfill > 4:
                fx0 = (x1 - 4 - wfill) if right else (x0 + 4)
                fx1 = (x1 - 4) if right else (x0 + 4 + wfill)
                d.rounded_rectangle([fx0, by0 + 4, fx1, by1 - 4], radius=9, fill=ball.pal["mid"])
                lx0 = clamp(min(fx1, fx1 + (-10 if right else 10)), x0 + 4, x1 - 4)
                lx1 = clamp(max(fx1, fx1 + (-10 if right else 10)), x0 + 4, x1 - 4)
                d.rectangle([lx0, by0 + 4, lx1, by1 - 4], fill=ball.pal["light"])
            num = "%d" % int(round(ball.hp))
            f = F(30)
            tw = d.textlength(num, font=f)
            tx = (x1 - 26 - tw) if right else (x0 + 26)
            d.rounded_rectangle([tx - 9, by0 + 3, tx + tw + 9, by1 - 3], radius=9, fill=(10, 13, 26, 225))
            d.text((tx, by0 + 5), num, font=f, fill=(255, 255, 255), stroke_width=4, stroke_fill=(8, 10, 20))

        s1 = "ATK %.1f   %s x%.1f" % (a.atk, LEFT["stat_w"], abs(a.omega) / a.omega0)
        s2 = "%s x%.1f   ATK %.1f" % (RIGHT["stat_w"], abs(b.omega) / b.omega0, b.atk)
        d.text((64, 354), s1, font=F(26), fill=LEFT["light"])
        d.text((1016 - d.textlength(s2, font=F(26)), 354), s2, font=F(26), fill=RIGHT["light"])

        for q in self.pops:
            k = 1 - q["age"] / q["life"]
            al = int(255 * min(1, k * 2.2))
            f = F(q["size"])
            wq = d.textlength(q["text"], font=f)
            d.text((q["x"] - wq / 2, q["y"]), q["text"], font=f, fill=q["col"] + (al,),
                   stroke_width=5, stroke_fill=(6, 8, 18))

    def zoom_scene(self, im, k, cx, cy):
        if k <= 1.002:
            return im
        aw, ah = AX1 - AX0, AY1 - AY0
        w, h = int(aw / k), int(ah / k)
        x0 = int(clamp(cx - w / 2, AX0, AX1 - w))
        y0 = int(clamp(cy - h / 2, AY0, AY1 - h))
        crop = im.crop((x0, y0, x0 + w, y0 + h)).resize((aw, ah), Image.BILINEAR)
        out = im.copy()
        out.paste(crop, (AX0, AY0))
        return out

    def frame(self, f_idx, total):
        tv = f_idx / FPS
        self.tv = tv
        ts = v_to_s_at(tv, self.t_ko)
        slow = 1.0 if ts <= self.t_ko - SLOW_DUR else SLOW_RATE
        if not (self.sim.ko and self.sim.t >= self.sim.ko["t"]):
            while self.sim.t + 1e-9 < ts:
                self.sim.step(DT)
        self.eat_events()
        self.update_fx(DT * slow)

        act = self.draw_action(ts)
        ox = oy = 0
        if self.shake > 0.4:
            k = self.shake
            ox = int(random.uniform(-k, k))
            oy = int(random.uniform(-k, k))
        im = Image.new("RGBA", (W, H), BG + (255,))
        im.paste(self.bg, (ox, oy))
        im.alpha_composite(ImageChops.offset(act, ox, oy))

        s0 = self.t_ko - SLOW_DUR
        zt = 1.0
        if ts > s0:
            zt = 1.0 + 0.22 * sstep(min(1.0, (ts - s0) / SLOW_DUR))
        if self.ko_t is not None:
            keep = s_to_v(self.t_ko, self.t_ko) + OUTRO - LOOP_FADE
            if tv > keep:
                zt = 1.0 + (zt - 1.0) * max(0.0, 1.0 - (tv - keep) / LOOP_FADE)
        if zt > 1.002:
            mx = (self.sim.a.x + self.sim.b.x) / 2
            my = (self.sim.a.y + self.sim.b.y) / 2
            self.zx += (mx - self.zx) * 0.10
            self.zy += (my - self.zy) * 0.10
        else:
            self.zx, self.zy = W / 2, (AY0 + AY1) / 2
        self.zk = zt
        im = self.zoom_scene(im.convert("RGB"), zt, self.zx, self.zy).convert("RGBA")

        self.top_hud(im)

        if self.flash > 0:
            white = Image.new("RGBA", (W, H), (255, 255, 255, 255))
            im = Image.blend(im, white, min(0.42, self.flash * 1.3))

        k_out = 0.0
        if self.ko_t is not None:
            start = s_to_v(self.t_ko, self.t_ko) + OUTRO - LOOP_FADE
            if tv > start:
                k_out = sstep(min(1.0, (tv - start) / LOOP_FADE))

        if self.ko_t is not None:
            age = tv - s_to_v(self.t_ko, self.t_ko)
            if age > 0.05:
                lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                scrim = Image.new("L", (W, H), 0)
                ImageDraw.Draw(scrim).rounded_rectangle([104, 812, W - 104, 1320], radius=44, fill=255)
                scrim = scrim.filter(ImageFilter.GaussianBlur(46)).point(lambda v: int(v * 0.70))
                sh = Image.new("RGBA", (W, H), (4, 6, 14, 255))
                sh.putalpha(ImageChops.multiply(scrim, Image.new("L", (W, H), int(255 * sstep(min(1.0, age / 0.3))))))
                lay.alpha_composite(sh)

                end_v = s_to_v(self.t_ko, self.t_ko) + OUTRO
                cta_a = sstep(clamp((tv - (end_v - CTA_LEAD)) / 0.26, 0.0, 1.0))
                eg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                d = ImageDraw.Draw(eg)
                s = sstep(min(1.0, age / 0.22))
                f = F(int(90 + 170 * (1 - s)))
                txt = "K.O."
                tw = d.textlength(txt, font=f)
                pal = self.pal_of(self.ko_side)
                d.text((W / 2 - tw / 2, 860 - f.size * 0.55), txt, font=f, fill=pal["light"],
                       stroke_width=14, stroke_fill=(6, 7, 16))
                if age > 0.22:
                    a2 = sstep(min(1.0, (age - 0.22) / 0.20))
                    win = self.sim.a if self.ko_side == "l" else self.sim.b
                    t2 = "%s WINS" % win.pal["name"]
                    w2 = d.textlength(t2, font=self.f_wins)
                    d.text((W / 2 - w2 / 2, 1006), t2, font=self.f_wins, fill=(255, 255, 255),
                           stroke_width=8, stroke_fill=(6, 7, 16))
                    w3 = d.textlength(VOTE, font=self.f_vote)
                    d.rounded_rectangle([W / 2 - w3 / 2 - 32, 1154, W / 2 + w3 / 2 + 32, 1230], radius=20,
                                        fill=(20, 24, 44, int(232 * a2)),
                                        outline=(152, 132, 255, int(240 * a2)), width=3)
                    d.text((W / 2 - w3 / 2, 1170), VOTE, font=self.f_vote,
                           fill=tuple(int(c * a2) for c in (255, 250, 232)),
                           stroke_width=4, stroke_fill=(6, 7, 16))
                if cta_a < 1.0:
                    if cta_a > 0:
                        eg.putalpha(eg.getchannel("A").point(lambda v: int(v * (1.0 - cta_a))))
                    lay.alpha_composite(eg)
                if cta_a > 0:
                    cb = self.cta.copy()
                    cb.putalpha(cb.getchannel("A").point(lambda v: int(v * cta_a)))
                    lay.alpha_composite(cb)
                if k_out > 0:
                    lay.putalpha(lay.getchannel("A").point(lambda v: int(v * (1.0 - k_out))))
                im.alpha_composite(lay)

        if k_out > 0 and self.opening is not None:
            im = Image.blend(im, self.opening, k_out)
        return im.convert("RGB")


# ------------------------------------------------------------------ procedural soundtrack
SR = 48000
PENTA = [392.00, 440.00, 493.88, 587.33, 659.25]   # G4 A4 B4 D5 E5


def _env(n, attack, decay):
    a = int(attack * SR)
    e = np.ones(n)
    if a > 0:
        e[:a] = np.linspace(0, 1, a) ** 0.6
    e[a:] = np.exp(-np.arange(n - a) / (decay * SR))[: n - a]
    return e


def _tone(freq, dur, amp=0.3, attack=0.004, decay=0.10, harm=(1.0, 0.42, 0.18, 0.08)):
    n = int(dur * SR)
    t = np.arange(n) / SR
    w = np.zeros(n)
    for i, h in enumerate(harm):
        w += h * np.sin(2 * np.pi * freq * (i + 1) * t + i * 0.7)
    return w * _env(n, attack, decay) * amp / max(1.0, sum(harm) * 0.55)


def _click(dur=0.02, amp=0.12, lp=0.25, seed=3):
    n = int(dur * SR)
    rng = np.random.default_rng(seed)
    w = rng.normal(0, 1, n)
    out = np.zeros(n)
    acc = 0.0
    for i in range(n):
        acc += lp * (w[i] - acc)
        out[i] = acc
    return out * _env(n, 0.0005, 0.004) * amp


def _boom(freq=62, dur=0.55, amp=0.5):
    n = int(dur * SR)
    t = np.arange(n) / SR
    w = np.sin(2 * np.pi * freq * t * np.exp(-t * 1.4)) * amp
    w += 0.4 * np.sin(2 * np.pi * freq * 2.01 * t) * amp
    return w * _env(n, 0.002, 0.16)


def render_audio(seed, t_ko, dur, wav_path):
    """Synthesize the soundtrack for this exact fight (NumPy only, no samples)."""
    meta = Sim(seed)
    meta.run()
    n = int(round(dur * SR))
    buf = np.zeros(n)

    def put(sig, at, gain=1.0):
        i = int(at * SR)
        if 0 <= i < n:
            m = min(len(sig), n - i)
            buf[i:i + m] += sig[:m] * gain

    hits = 0
    for e in meta.events:
        kind = e[1]
        tv = s_to_v(e[0], t_ko)
        if kind == "hit":
            hits += 1
            octave = 2 ** ((hits - 1) // 5)
            note = PENTA[(hits - 1) % 5] * octave
            put(_tone(note, 0.24, 0.26, attack=0.002, decay=0.09), tv)
            if e[2] == "l":   # SWORD: bright steel ring
                put(_tone(note * 2.0, 0.20, 0.10, attack=0.001, decay=0.05,
                          harm=(1.0, 1.7, 2.6, 3.3)), tv + 0.003)
                put(_click(0.014, 0.10, 0.80, seed=7), tv)
            else:             # DAGGER: light quick flick
                put(_tone(note * 3.0, 0.14, 0.08, attack=0.001, decay=0.04,
                          harm=(1.0, 1.5, 2.4)), tv + 0.002)
                put(_click(0.010, 0.10, 0.85, seed=9), tv)
        elif kind == "parry":
            put(_tone(2217.0, 0.30, 0.16, attack=0.001, decay=0.10,
                      harm=(1.0, 1.5, 2.4, 3.3)), tv)
            put(_click(0.026, 0.16, 0.72, seed=13), tv)
        elif kind == "ko":
            put(_boom(58, 0.60, 0.60), tv)
            put(_tone(1244.0, 0.50, 0.14, attack=0.001, decay=0.22,
                      harm=(1.0, 2.1, 3.4)), tv + 0.006)
        elif kind == "bump":
            put(_click(0.020, 0.07, 0.30, seed=17), tv)

    end_v = s_to_v(t_ko, t_ko)
    put(_tone(523.25, 0.30, 0.10, attack=0.004, decay=0.14), end_v + 0.05)
    put(_tone(659.25, 0.34, 0.10, attack=0.004, decay=0.16), end_v + 0.18)
    put(_tone(783.99, 0.40, 0.10, attack=0.004, decay=0.20), end_v + 0.31)

    peak = float(np.max(np.abs(buf))) or 1.0
    buf = buf / peak * 0.89
    pcm = (np.clip(buf, -1.0, 1.0) * 32767).astype("<i2")
    stereo = np.repeat(pcm[:, None], 2, axis=1)
    with wave.open(wav_path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())
    return dict(hits=hits, parries=len(meta.parries), events=len(meta.events))


# ------------------------------------------------------------------ render pipeline
def check_ffmpeg():
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg was not found on PATH. Install ffmpeg (libx264 + AAC) and run again.")


def render(seed, out_path, crf=20, with_audio=True, quiet=False):
    check_ffmpeg()
    out_path = os.path.abspath(out_path)
    out_dir = os.path.dirname(out_path) or "."
    os.makedirs(out_dir, exist_ok=True)

    r = Renderer(seed)
    ko = r.sim.run()
    if not ko:
        raise SystemExit("Seed %d did not reach a KO." % seed)
    t_ko = ko["t"]
    total = int(math.ceil(video_dur(t_ko) * FPS))
    if not quiet:
        print("KO %.2f s -> %.2f s video | total %.2f s (%d frames @ %d fps) | "
              "%s %d hits vs %s %d hits | %d parries"
              % (t_ko, s_to_v(t_ko, t_ko), total / float(FPS), total, FPS,
                 LEFT["name"], r.sim.a.hits, RIGHT["name"], r.sim.b.hits, len(r.sim.parries)),
              flush=True)

    # freeze opening frame for the seamless loop, then rewind the renderer
    r.opening = r.frame(0, total).convert("RGBA")
    r.reset()
    r.opening = r.frame(0, total).convert("RGBA")
    r.reset()

    tmpdir = tempfile.mkdtemp(prefix=".starter_", dir=out_dir)
    try:
        video = os.path.join(tmpdir, "video_noaudio.mp4")
        cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % (W, H), "-r", str(FPS), "-i", "-", "-an",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)),
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", video]
        flog = open(os.path.join(tmpdir, "ffmpeg_video.log"), "w")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=flog, stderr=flog)
        t0 = time.time()
        step = max(1, total // 10)
        for i in range(total):
            img = r.frame(i, total)
            try:
                proc.stdin.write(img.tobytes())
            except BrokenPipeError:
                break
            if not quiet and (i % step == 0 or i == total - 1):
                print("  frame %d/%d  (%.0f s)" % (i + 1, total, time.time() - t0), flush=True)
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        rc = proc.wait()
        flog.close()
        if rc != 0 or not os.path.isfile(video):
            log_tail = open(os.path.join(tmpdir, "ffmpeg_video.log")).read()[-1200:]
            raise SystemExit("ffmpeg video encode failed (rc=%s):\n%s" % (rc, log_tail))

        if with_audio:
            wav = os.path.join(tmpdir, "soundtrack.wav")
            render_audio(seed, t_ko, total / float(FPS), wav)
            mux = ["ffmpeg", "-y", "-v", "error", "-i", video, "-i", wav,
                   "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                   "-shortest", "-movflags", "+faststart", out_path]
            res = subprocess.run(mux, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.returncode != 0:
                raise SystemExit("ffmpeg audio mux failed:\n%s" % res.stderr[-1200:])
        else:
            shutil.copyfile(video, out_path)

        size_mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
        if not quiet:
            print("done: %s  (%.2f MB, %.1f s)  [%.0f s render]"
                  % (out_path, size_mb, total / float(FPS), time.time() - t0), flush=True)
        return dict(out=out_path, frames=total, duration=total / float(FPS),
                    size_bytes=os.path.getsize(out_path), seed=seed)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="starter_demo.py",
        description="Free Python Physics Shorts Starter — 1 Arena Demo (SWORD vs DAGGER, ~10 s).",
        epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=1, help="starting seed (default 1)")
    ap.add_argument("--out", default="demo_battle.mp4", help="output MP4 path (default demo_battle.mp4)")
    ap.add_argument("--crf", type=int, default=20, help="x264 quality, lower = better (default 20)")
    ap.add_argument("--no-audio", action="store_true", help="render video only, skip soundtrack")
    ap.add_argument("--sim-only", action="store_true", help="print the match report and exit (instant)")
    ap.add_argument("--quiet", action="store_true", help="less progress output")
    a = ap.parse_args(argv)

    ev = select_seed(a.seed, quiet=a.quiet)
    if not a.quiet:
        print("Matchup: %s vs %s | target %.1f s +-%.1f | CTA: %s"
              % (LEFT["name"], RIGHT["name"], TARGET_DUR, TOLERANCE, VOTE), flush=True)
        print("Seed %d -> total %.2f s | KO %.2f s | hits %d/%d | parries %d | winner HP %.1f%s"
              % (ev["seed"], ev["video"], ev["ko_t"], ev["hits_l"], ev["hits_r"],
                 ev["parries"], ev["hp_winner"],
                 "" if ev.get("matched", True) else "  [WARNING: closest available]"), flush=True)

    if a.sim_only:
        print({k: (round(v, 3) if isinstance(v, float) else v) for k, v in ev.items()})
        return 0

    res = render(ev["seed"], a.out, crf=a.crf, with_audio=not a.no_audio, quiet=a.quiet)
    print("%s | %.2f s | %.2f MB | seed %d | %s vs %s"
          % (res["out"], res["duration"], res["size_bytes"] / 1048576.0, res["seed"],
             LEFT["name"], RIGHT["name"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
