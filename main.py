#!/usr/bin/env python3
"""A tiny flour-dusted kitchen robot proudly presents a lopsided sourdough.

Stdlib-only procedural rasterizer: the scene is drawn shape by shape onto a
2x supersampled canvas, box-downscaled for antialiasing, and written out as a
1024x1024 PNG with a hand-rolled encoder (zlib + struct).  Fully
deterministic: every speckle comes from a seeded LCG, never from the clock.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor for antialiasing
W = SIZE * SS
H = SIZE * SS

INK = (84, 44, 32)           # warm dark-brown outline colour
CREAM = (255, 244, 222)
TEAL = (38, 140, 140)
TEAL_DARK = (24, 102, 108)
CORAL = (240, 110, 88)
GOLD = (246, 183, 79)


def clamp(v, lo=0, hi=255):
    return lo if v < lo else hi if v > hi else int(v)


def mix(a, b, t):
    return tuple(clamp(a[i] + (b[i] - a[i]) * t) for i in range(3))


def shade(c, f):
    return tuple(clamp(v * f) for v in c)


class Lcg:
    """Tiny deterministic random source (Numerical Recipes constants)."""

    def __init__(self, seed):
        self.state = seed & 0xFFFFFFFF

    def next(self):
        self.state = (1664525 * self.state + 1013904223) & 0xFFFFFFFF
        return self.state / 4294967296.0

    def between(self, lo, hi):
        return lo + (hi - lo) * self.next()


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    # -- low level ------------------------------------------------------
    def _blend_row(self, y, x0, x1, rgb, alpha):
        if y < 0 or y >= H:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 0.999:
            self.px[base:base + n * 3] = bytes(rgb) * n
        else:
            ia = 1.0 - alpha
            r, g, b = rgb
            px = self.px
            for i in range(base, base + n * 3, 3):
                px[i] = clamp(px[i] * ia + r * alpha)
                px[i + 1] = clamp(px[i + 1] * ia + g * alpha)
                px[i + 2] = clamp(px[i + 2] * ia + b * alpha)

    def v_gradient(self, top, bottom, y0=0, y1=SIZE):
        for yy in range(int(y0 * SS), int(y1 * SS)):
            t = (yy / SS - y0) / max(1.0, y1 - y0)
            self._blend_row(yy, 0, W - 1, mix(top, bottom, t), 1.0)

    # -- shapes (all coordinates in final-image space) ------------------
    def ellipse(self, cx, cy, rx, ry, rgb, alpha=1.0, rot=0.0):
        if rot == 0.0:
            for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
                dy = (yy / SS - cy) / ry
                if abs(dy) > 1.0:
                    continue
                half = rx * math.sqrt(1.0 - dy * dy)
                self._blend_row(yy, int((cx - half) * SS),
                                int((cx + half) * SS), rgb, alpha)
            return
        # rotated ellipse, solved scanline by scanline: for each row the
        # inside test is a quadratic in dx, so one interval per row
        cosr, sinr = math.cos(rot), math.sin(rot)
        reach = math.hypot(rx, ry)
        qa = (cosr / rx) ** 2 + (sinr / ry) ** 2
        for yy in range(int((cy - reach) * SS), int((cy + reach) * SS) + 1):
            dy = yy / SS - cy
            qb = 2.0 * dy * cosr * sinr * (1.0 / rx ** 2 - 1.0 / ry ** 2)
            qc = (dy * sinr / rx) ** 2 + (dy * cosr / ry) ** 2 - 1.0
            disc = qb * qb - 4.0 * qa * qc
            if disc < 0.0:
                continue
            root = math.sqrt(disc)
            lo = cx + (-qb - root) / (2.0 * qa)
            hi = cx + (-qb + root) / (2.0 * qa)
            self._blend_row(yy, int(lo * SS), int(hi * SS), rgb, alpha)

    def circle(self, cx, cy, r, rgb, alpha=1.0):
        self.ellipse(cx, cy, r, r, rgb, alpha)

    def ring(self, cx, cy, rx, ry, width, rgb, alpha=1.0, a0=0.0, a1=math.tau):
        steps = max(24, int(max(rx, ry) * abs(a1 - a0) / 2.0))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + rx * math.cos(a), cy + ry * math.sin(a),
                        width / 2.0, rgb, alpha)

    def rrect(self, x, y, w, h, r, rgb, alpha=1.0):
        self.rect(x + r, y, w - 2 * r, h, rgb, alpha)
        self.rect(x, y + r, w, h - 2 * r, rgb, alpha)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, rgb, alpha)

    def rect(self, x, y, w, h, rgb, alpha=1.0):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._blend_row(yy, int(x * SS), int((x + w) * SS) - 1, rgb, alpha)

    def polygon(self, pts, rgb, alpha=1.0):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._blend_row(yy, int(nodes[i] * SS),
                                int(nodes[i + 1] * SS), rgb, alpha)

    def capsule(self, x1, y1, x2, y2, width, rgb, alpha=1.0):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist / 1.6))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                        width / 2.0, rgb, alpha)

    def polyline(self, pts, width, rgb, alpha=1.0, closed=False):
        seq = list(pts) + ([pts[0]] if closed else [])
        for i in range(len(seq) - 1):
            self.capsule(seq[i][0], seq[i][1], seq[i + 1][0],
                         seq[i + 1][1], width, rgb, alpha)

    def bezier(self, p0, p1, p2, p3, width, rgb, alpha=1.0, taper=False):
        steps = 90
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
                 + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
            y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
                 + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
            w = width * (1.0 - 0.65 * t) if taper else width
            self.circle(x, y, w / 2.0, rgb, alpha)

    def blob(self, cx, cy, rx, ry, bumps, rgb, alpha=1.0):
        """A blobby closed shape: radius wobbles with a few sine harmonics."""
        pts = []
        for i in range(72):
            a = math.tau * i / 72
            wob = 1.0 + sum(amp * math.sin(freq * a + phase)
                            for amp, freq, phase in bumps)
            pts.append((cx + rx * wob * math.cos(a),
                        cy + ry * wob * math.sin(a)))
        self.polygon(pts, rgb, alpha)
        return pts

    def sparkle(self, cx, cy, r, rgb, alpha=1.0):
        pts = []
        for i in range(8):
            a = math.pi / 4 * i - math.pi / 2
            rad = r if i % 2 == 0 else r * 0.32
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        self.polygon(pts, rgb, alpha)

    def heart(self, cx, cy, s, rgb, alpha=1.0):
        pts = []
        for i in range(48):
            t = math.tau * i / 48
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * s / 16.0, cy - y * s / 16.0))
        self.polygon(pts, rgb, alpha)


def outlined_ellipse(cv, cx, cy, rx, ry, fill, line=7.0, alpha=1.0, rot=0.0):
    cv.ellipse(cx, cy, rx + line / 2, ry + line / 2, INK, alpha, rot)
    cv.ellipse(cx, cy, rx, ry, fill, alpha, rot)


def outlined_rrect(cv, x, y, w, h, r, fill, line=7.0):
    cv.rrect(x - line / 2, y - line / 2, w + line, h + line, r + line / 2, INK)
    cv.rrect(x, y, w, h, r, fill)


def outlined_polygon(cv, pts, fill, line=7.0, alpha=1.0):
    cv.polygon(pts, fill, alpha)
    cv.polyline(pts, line, INK, alpha, closed=True)


# ----------------------------------------------------------------------
# Scene pieces
# ----------------------------------------------------------------------

def draw_room(cv, rng):
    cv.v_gradient((252, 224, 178), (238, 164, 110))
    # soft halo behind the hero so robot + loaf pop off the wall
    for r in range(470, 140, -42):
        cv.ellipse(512, 470, r, r * 0.92, (255, 240, 205), 0.055)
    # wall tiles, faint, lower half
    for gy in range(560, 880, 64):
        cv.rect(0, gy, SIZE, 3, (255, 235, 200), 0.35)
    for gx in range(32, SIZE, 96):
        cv.rect(gx, 560, 3, 320, (255, 235, 200), 0.25)

    # arched window, left
    win = [(96, 470), (96, 240)]
    for i in range(21):
        a = math.pi - math.pi * i / 20
        win.append((212 + 116 * math.cos(a), 240 - 116 * math.sin(a)))
    win.append((328, 470))
    outlined_polygon(cv, win, (168, 220, 226), 9)
    cv.circle(158, 205, 34, GOLD)                      # morning sun
    cv.circle(158, 205, 46, GOLD, 0.25)
    for cx, cy, s in ((250, 190, 1.0), (185, 300, 0.7), (272, 330, 0.55)):
        cv.blob(cx, cy, 52 * s, 20 * s, [(0.18, 3, 1.0)], (255, 252, 244), 0.9)
    cv.capsule(212, 128, 212, 470, 8, INK)             # mullions
    cv.capsule(96, 320, 328, 320, 8, INK)
    cv.rrect(78, 462, 268, 22, 10, (146, 90, 58))      # sill
    cv.polyline([(78, 462), (346, 462), (346, 484), (78, 484)], 6, INK, closed=True)
    # little herb pot on the sill
    outlined_polygon(cv, [(268, 462), (316, 462), (308, 420), (276, 420)],
                     (198, 96, 64), 6)
    for dx, dy in ((-16, -34), (0, -48), (16, -34), (-8, -58), (10, -60)):
        cv.ellipse(292 + dx, 420 + dy, 11, 20, (86, 160, 92), 1.0,
                   rot=dx * 0.02)

    # shelf with jars, right
    cv.rrect(792, 318, 196, 20, 8, (146, 90, 58))
    cv.polyline([(792, 318), (988, 318), (988, 338), (792, 338)], 6, INK, closed=True)
    jars = [(806, 84, (245, 200, 120)), (866, 108, (250, 240, 220)),
            (926, 74, (214, 120, 92))]
    for jx, jh, fill in jars:
        outlined_rrect(cv, jx, 318 - jh, 50, jh, 12, fill, 6)
        cv.rrect(jx - 3, 310 - jh, 56, 16, 7, TEAL_DARK)
        cv.ellipse(jx + 25, 318 - jh * 0.45, 13, 17, (255, 255, 255), 0.45)
    # hanging utensils under the shelf
    for ux, kind in ((828, "spoon"), (890, "whisk"), (948, "ladle")):
        cv.capsule(ux, 338, ux, 382, 7, (120, 84, 60))
        if kind == "whisk":
            for d in (-16, 0, 16):
                cv.bezier((ux, 380), (ux + d * 1.7, 404),
                          (ux + d * 1.7, 428), (ux, 446), 4.5,
                          (150, 150, 158))
        else:
            outlined_ellipse(cv, ux, 410, 19, 28, (196, 200, 206), 5)
            cv.ellipse(ux - 6, 400, 7, 12, (255, 255, 255), 0.7)

    # string of warm bulbs across the top
    cv.bezier((-10, 26), (300, 118), (724, 118), (1034, 20), 5, INK)
    for i in range(9):
        t = 0.06 + 0.11 * i
        mt = 1 - t
        x = mt**3 * -10 + 3 * mt * mt * t * 300 + 3 * mt * t * t * 724 + t**3 * 1034
        y = mt**3 * 26 + 3 * mt * mt * t * 118 + 3 * mt * t * t * 118 + t**3 * 20
        cv.capsule(x, y, x, y + 16, 5, INK)
        cv.circle(x, y + 30, 21, GOLD, 0.28)
        outlined_ellipse(cv, x, y + 30, 11, 13, (255, 214, 120), 4)

    # counter the robot stands on
    cv.rect(0, 884, SIZE, 140, (168, 104, 64))
    cv.rect(0, 884, SIZE, 16, (196, 132, 84))
    cv.rect(0, 900, SIZE, 5, INK, 0.55)
    for i in range(46):                                # wood grain
        gy = 916 + rng.between(0, 96)
        gx = rng.between(0, 900)
        cv.capsule(gx, gy, gx + rng.between(50, 150), gy + rng.between(-3, 3),
                   3, (140, 84, 50), 0.5)
    # checked cloth runner under the robot
    for i in range(12):
        col = (250, 240, 220) if i % 2 == 0 else (226, 120, 96)
        cv.rect(272 + i * 40, 884, 40, 16, col, 0.85)


def flour_dust(cv, rng, cx, cy, rx, ry, count, big=5.0):
    for _ in range(count):
        a = rng.next() * math.tau
        d = math.sqrt(rng.next())
        x, y = cx + rx * d * math.cos(a), cy + ry * d * math.sin(a)
        r = rng.between(1.6, big)
        cv.circle(x, y, r, (255, 253, 246), rng.between(0.35, 0.95))


def draw_props(cv, rng):
    # tipped flour sack, left of the robot
    sack = [(118, 884), (128, 762), (176, 726), (238, 742), (252, 884)]
    outlined_polygon(cv, sack, (238, 216, 178), 7)
    cv.blob(186, 748, 58, 20, [(0.16, 4, 0.5)], (255, 252, 244))
    cv.polyline([(128, 762), (176, 726), (238, 742)], 6, INK)
    cv.ellipse(186, 818, 40, 34, (255, 252, 244), 0.85)   # blank label patch
    cv.heart(186, 816, 20, CORAL, 0.9)
    flour_dust(cv, rng, 210, 880, 150, 16, 90, 6)
    cv.blob(292, 882, 74, 13, [(0.22, 5, 2.0)], (255, 252, 244), 0.95)

    # mixing bowl with dough, right
    bowl = []
    for i in range(25):
        a = math.pi * i / 24
        bowl.append((838 + 104 * math.cos(a), 812 + 72 * math.sin(a)))
    outlined_polygon(cv, bowl + [(942, 812), (734, 812)], TEAL, 7)
    cv.ellipse(838, 812, 104, 20, TEAL_DARK)
    cv.blob(838, 800, 78, 26, [(0.14, 3, 1.2)], (250, 226, 186))
    cv.capsule(892, 742, 842, 806, 13, (176, 120, 74))    # wooden spoon
    outlined_ellipse(cv, 900, 730, 20, 27, (196, 140, 90), 5)
    flour_dust(cv, rng, 838, 880, 130, 14, 60, 5)

    # rolling pin resting on the counter front
    cv.capsule(120, 946, 392, 926, 34, (214, 162, 104))
    cv.capsule(120, 946, 392, 926, 34, INK, 0.0)
    cv.polyline([(120, 929), (392, 909)], 6, INK)
    cv.polyline([(120, 963), (392, 943)], 6, INK)
    cv.capsule(84, 950, 122, 946, 15, (150, 96, 58))
    cv.capsule(390, 926, 430, 922, 15, (150, 96, 58))
    flour_dust(cv, rng, 256, 936, 130, 16, 50, 4)


def smooth_closed(control, samples=14):
    """Catmull-Rom spline through control points, closed loop."""
    pts = []
    n = len(control)
    for i in range(n):
        p0, p1 = control[i - 1], control[i]
        p2, p3 = control[(i + 1) % n], control[(i + 2) % n]
        for j in range(samples):
            t = j / samples
            t2, t3 = t * t, t * t * t
            pts.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)
                for k in (0, 1)))
    return pts


def loaf_outline():
    """Hand-shaped lopsided loaf: a tall proud dome on the left that
    slumps away to the right, ending in a sad droop hanging off the tray."""
    control = [
        (286, 452),   # bottom left, sitting on the tray
        (238, 368),   # left flank
        (262, 252),   # escaping lobe
        (352, 176),   # rising shoulder
        (466, 140),   # proud peak
        (592, 186),   # top starts to slump
        (700, 266),   # sagging right shoulder
        (800, 372),   # droop sliding off the tray
        (846, 488),   # droopy tip, hanging in the air
        (768, 516),   # underside of the droop
        (668, 462),   # belly back over the tray
        (520, 470),   # flat-ish base
        (392, 466),
    ]
    return smooth_closed(control)


def draw_loaf(cv, rng):
    pts = loaf_outline()
    # crust body with a baked gradient feel: stacked translucent copies
    outlined_polygon(cv, pts, (222, 150, 78), 8)
    inner = [(512 + (x - 512) * 0.93, 330 + (y - 330) * 0.90) for x, y in pts]
    cv.polygon(inner, (238, 178, 102), 0.85)
    inner2 = [(452 + (x - 452) * 0.74, 292 + (y - 292) * 0.68) for x, y in pts]
    cv.polygon(inner2, (248, 202, 132), 0.5)
    # deep golden shading along the droopy underside
    cv.blob(742, 448, 92, 38, [(0.15, 3, 0.4)], (176, 104, 48), 0.45)
    cv.blob(340, 444, 92, 28, [(0.15, 3, 2.1)], (176, 104, 48), 0.32)
    # flour dusting settled on top
    flour_dust(cv, rng, 420, 205, 180, 44, 80, 5)
    flour_dust(cv, rng, 650, 285, 110, 36, 36, 4.5)
    cv.blob(400, 192, 104, 26, [(0.25, 4, 1.0)], (255, 250, 238), 0.45)
    # scoring slashes: pale lens-shaped opened cuts, tilted with the slump
    for sx, sy, ang, ln, wd in ((352, 272, -0.55, 118, 30),
                                (492, 232, -0.38, 132, 34),
                                (622, 272, -0.12, 108, 30),
                                (726, 356, 0.42, 84, 26)):
        cv.ellipse(sx, sy + 6, ln / 2, wd / 2, (196, 122, 58), 0.85, rot=ang)
        cv.ellipse(sx, sy, ln / 2, wd / 2, (252, 230, 188), 1.0, rot=ang)
        cv.ellipse(sx, sy - 2, ln / 3.2, wd / 4.2, (255, 246, 220), 1.0,
                   rot=ang)
    # toasted speckles on the crust
    for _ in range(90):
        a = rng.next() * math.tau
        d = math.sqrt(rng.next()) * 0.88
        x = 500 + 262 * d * math.cos(a)
        y = 322 + 132 * d * math.sin(a) + (52 if x > 660 else 0)
        cv.ellipse(x, y, rng.between(3, 8), rng.between(2, 4.5),
                   (190, 118, 54), rng.between(0.25, 0.6), rot=a)
    # steam curls, one of them a heart: the robot is in love with it
    for sx, flip in ((372, 1), (560, -1)):
        cv.bezier((sx, 150), (sx + 34 * flip, 112), (sx - 34 * flip, 84),
                  (sx + 8 * flip, 46), 13, (255, 252, 246), 0.75, taper=True)
    cv.heart(716, 150, 30, (255, 252, 246), 0.9)
    cv.heart(716, 150, 30, CORAL, 0.55)
    # tray the loaf rides on, tilted with the droop; the droop hangs past it
    tray = [(252, 452), (764, 506), (748, 534), (272, 482)]
    outlined_polygon(cv, tray, (120, 128, 138), 7)
    cv.polyline([(272, 466), (752, 518)], 6, (210, 216, 222), 0.8)
    flour_dust(cv, rng, 500, 486, 220, 14, 44, 4.5)


def draw_robot(cv, rng):
    # --- arms first (behind tray hands, in front of body sides) ---
    # left arm stretched high, right arm straining under the droop
    for (sx, sy), (ex, ey), (hx, hy) in (
            ((424, 756), (336, 640), (318, 486)),
            ((604, 756), (700, 668), (742, 532))):
        cv.capsule(sx, sy, ex, ey, 52, INK)
        cv.capsule(ex, ey, hx, hy, 52, INK)
        cv.capsule(sx, sy, ex, ey, 40, TEAL)
        cv.capsule(ex, ey, hx, hy, 40, TEAL)
        cv.circle(ex, ey, 27, TEAL_DARK)                    # elbow joint
        cv.ring(ex, ey, 27, 27, 6, INK)

    # --- stubby legs: one planted, one slipping in the flour ---
    cv.capsule(462, 852, 452, 884, 34, INK)
    cv.capsule(462, 852, 452, 884, 24, TEAL_DARK)
    outlined_ellipse(cv, 446, 888, 42, 17, CORAL, 6)        # planted shoe
    cv.capsule(566, 850, 622, 862, 34, INK)
    cv.capsule(566, 850, 622, 862, 24, TEAL_DARK)
    outlined_ellipse(cv, 652, 858, 42, 17, CORAL, 6, rot=-0.35)  # slipping!
    cv.blob(640, 890, 70, 12, [(0.25, 5, 0.8)], (255, 252, 244), 0.95)
    for i in range(3):                                       # skid marks
        cv.capsule(596 + i * 6, 884 + i * 5, 652 + i * 6, 880 + i * 5,
                   4, (255, 252, 244), 0.8)

    # --- body: enamel barrel with apron ---
    body = [(428, 724), (600, 724), (622, 856), (406, 856)]
    outlined_polygon(cv, body, TEAL, 8)
    cv.ellipse(514, 800, 86, 62, (92, 186, 182), 0.55)
    apron = [(458, 742), (570, 742), (586, 852), (442, 852)]
    outlined_polygon(cv, apron, (255, 250, 238), 6)
    cv.capsule(458, 742, 486, 716, 10, (255, 250, 238))     # apron straps
    cv.capsule(570, 742, 544, 716, 10, (255, 250, 238))
    cv.rrect(486, 800, 56, 40, 9, (250, 238, 214))          # pocket
    cv.polyline([(486, 800), (542, 800), (542, 840), (486, 840)], 5, INK,
                closed=True)
    cv.heart(514, 774, 17, CORAL)
    # flour handprint slapped on the apron
    cv.ellipse(478, 822, 17, 20, (222, 198, 164), 0.95)
    for i, ang in enumerate((-0.7, -0.35, 0.0, 0.35, 0.75)):
        fx = 478 + 24 * math.sin(ang)
        fy = 822 - 26 * math.cos(ang)
        cv.capsule(478, 818, fx, fy, 9, (222, 198, 164), 0.95)
    flour_dust(cv, rng, 514, 800, 92, 58, 60, 5)
    # chest gauge + buttons peeking beside the apron
    outlined_ellipse(cv, 432, 768, 17, 17, CREAM, 5)
    cv.capsule(432, 768, 442, 758, 5, CORAL)
    for by in (806, 834):
        cv.circle(606, by, 8, GOLD)
        cv.ring(606, by, 8, 8, 4, INK)

    # --- neck + head ---
    cv.rrect(488, 700, 52, 34, 8, TEAL_DARK)
    cv.polyline([(488, 712), (540, 712)], 5, INK, 0.6)
    head_cx, head_cy = 514, 612
    # ear caps / side dials
    for ex in (head_cx - 152, head_cx + 152):
        outlined_ellipse(cv, ex, head_cy + 6, 26, 38, CORAL, 7)
        cv.circle(ex, head_cy + 6, 11, GOLD)
    outlined_ellipse(cv, head_cx, head_cy, 152, 128, (255, 241, 218), 8)
    # face screen inset
    outlined_ellipse(cv, head_cx, head_cy + 8, 126, 102, (255, 250, 238), 5)
    cv.ellipse(head_cx - 58, head_cy - 58, 62, 34, (255, 255, 255), 0.65,
               rot=-0.4)
    # rivets around the face plate so it reads as a little machine
    for ang in (2.55, 2.95, 3.35, -0.45, -0.05, 0.35):
        rx_ = head_cx + 140 * math.cos(ang)
        ry_ = head_cy + 8 + 116 * math.sin(ang)
        cv.circle(rx_, ry_, 6, (176, 150, 128))
        cv.capsule(rx_ - 4, ry_, rx_ + 4, ry_, 3, INK, 0.7)
    # antenna with a proud little bulb, bent sideways from the effort
    cv.bezier((head_cx + 118, head_cy - 78), (head_cx + 178, head_cy - 96),
              (head_cx + 196, head_cy - 58), (head_cx + 182, head_cy - 30),
              11, INK)
    cv.circle(head_cx + 180, head_cy - 22, 26, GOLD, 0.3)
    outlined_ellipse(cv, head_cx + 180, head_cy - 22, 15, 15, GOLD, 5)

    # chef hat slipping off the left side of the head, clear of the tray:
    # a puffy crown over a short band tilted at a jaunty angle
    hat_x, hat_y = head_cx - 176, head_cy - 74
    band = [(hat_x - 56, hat_y + 34), (hat_x + 44, hat_y + 94),
            (hat_x + 20, hat_y + 126), (hat_x - 78, hat_y + 64)]
    outlined_polygon(cv, band, (250, 244, 230), 6)
    for dx, dy, r in ((-44, 22, 36), (-4, -8, 48), (38, 12, 40), (56, 42, 28)):
        outlined_ellipse(cv, hat_x + dx, hat_y + dy, r, r * 0.86,
                         (255, 253, 247), 6)
    flour_dust(cv, rng, hat_x, hat_y + 10, 66, 38, 26, 4.5)

    # --- face: huge sparkling eyes gazing up at the loaf ---
    for ex in (head_cx - 56, head_cx + 56):
        outlined_ellipse(cv, ex, head_cy - 6, 33, 42, (52, 40, 48), 5)
        cv.ellipse(ex, head_cy - 22, 20, 24, (96, 74, 96), 0.8)
        cv.circle(ex - 9, head_cy - 26, 11, (255, 255, 255))
        cv.circle(ex + 11, head_cy - 2, 6, (255, 255, 255))
        cv.sparkle(ex + 14, head_cy - 34, 10, (255, 236, 170))
        # raised earnest brows
        cv.bezier((ex - 34, head_cy - 66), (ex - 12, head_cy - 84),
                  (ex + 16, head_cy - 84), (ex + 34, head_cy - 62),
                  9, INK)
    # tiny nose rivet
    cv.circle(head_cx, head_cy + 26, 7, CORAL)
    cv.ring(head_cx, head_cy + 26, 7, 7, 4, INK)
    # open proud grin
    mouth = []
    for i in range(25):
        a = math.pi * i / 24
        mouth.append((head_cx + 46 * math.cos(a), head_cy + 44 + 40 * math.sin(a)))
    outlined_polygon(cv, mouth + [(head_cx - 46, head_cy + 44)],
                     (122, 52, 44), 6)
    cv.ellipse(head_cx, head_cy + 72, 26, 13, (240, 128, 118))   # tongue
    cv.rrect(head_cx - 30, head_cy + 42, 60, 15, 6, (255, 255, 255))
    # rosy cheeks, one with a flour smear across it
    cv.ellipse(head_cx - 104, head_cy + 40, 30, 19, (250, 158, 138), 0.75)
    cv.ellipse(head_cx + 104, head_cy + 40, 30, 19, (250, 158, 138), 0.75)
    cv.blob(head_cx + 96, head_cy + 30, 34, 16, [(0.3, 3, 1.4)],
            (255, 253, 246), 0.9)
    flour_dust(cv, rng, head_cx, head_cy - 40, 130, 80, 70, 5)
    # a dusting of flour on top of the head like a wig
    cv.blob(head_cx + 44, head_cy - 112, 78, 24, [(0.28, 4, 0.6)],
            (255, 253, 246), 0.92)


def draw_hands(cv, rng):
    """Floury mitten hands gripping the tray, drawn over it."""
    for hx, hy in ((318, 486), (736, 534)):
        outlined_ellipse(cv, hx, hy, 36, 30, CREAM, 7)
        for f in (-19, 0, 19):                    # fingers curled over edge
            outlined_ellipse(cv, hx + f, hy - 26, 11, 15, CREAM, 5)
        flour_dust(cv, rng, hx, hy, 30, 24, 22, 4.5)


def draw_foreground(cv, rng):
    # drifting flour motes + sparkles of pride around the loaf
    flour_dust(cv, rng, 512, 420, 430, 330, 56, 3.6)
    for sx, sy, r in ((196, 560, 20), (838, 560, 24), (884, 392, 17),
                      (150, 388, 15), (760, 150, 18), (262, 140, 14)):
        cv.sparkle(sx, sy, r, (255, 226, 150), 0.95)
        cv.sparkle(sx, sy, r * 0.45, (255, 248, 220))
    cv.heart(856, 646, 24, CORAL, 0.9)
    cv.heart(176, 648, 19, CORAL, 0.8)


def render():
    cv = Canvas()
    rng = Lcg(20261227)
    draw_room(cv, rng)
    draw_props(cv, rng)
    draw_robot(cv, rng)
    draw_loaf(cv, rng)          # loaf + tray ride above the arms
    draw_hands(cv, rng)
    draw_foreground(cv, rng)
    return cv


def downscale(cv):
    """Box-downscale the supersampled canvas to SIZE x SIZE RGB bytes."""
    out = bytearray(SIZE * SIZE * 3)
    px = cv.px
    row = W * 3
    for y in range(SIZE):
        top = (2 * y) * row
        bot = top + row
        dst = y * SIZE * 3
        for x in range(SIZE):
            s = top + x * 6
            d = dst + x * 3
            out[d] = (px[s] + px[s + 3] + px[s + row] + px[s + row + 3] + 2) >> 2
            out[d + 1] = (px[s + 1] + px[s + 4] + px[s + row + 1]
                          + px[s + row + 4] + 2) >> 2
            out[d + 2] = (px[s + 2] + px[s + 5] + px[s + row + 2]
                          + px[s + row + 5] + 2) >> 2
    return bytes(out)


def png_bytes(rgb):
    stride = SIZE * 3
    rows = []
    for y in range(SIZE):
        line = rgb[y * stride:(y + 1) * stride]
        sub = bytearray(stride)
        for i in range(stride):
            left = line[i - 3] if i >= 3 else 0
            sub[i] = (line[i] - left) & 0xFF
        rows.append(b"\x01" + bytes(sub))
    raw = b"".join(rows)

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    data = png_bytes(downscale(render()))
    targets = ["/output/entry.png", os.path.join("output", "entry.png")]
    written = []
    for path in targets:
        try:
            folder = os.path.dirname(path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
            written.append(path)
        except OSError:
            continue
    if not written:
        raise SystemExit("could not write entry.png anywhere")
    print("wrote", ", ".join(written), len(data), "bytes")


if __name__ == "__main__":
    main()
