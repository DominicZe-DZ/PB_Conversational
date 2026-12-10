# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Raúl Milla (DominicZe)
"""
Cutting effort estimate for pockets and contours: peak cutting power, spindle torque and
removal rate, to compare a program with what your machine is known to handle.

Zero Qt or LinuxCNC dependencies. Used by pocket_gen / contour_gen (program header) and the
pocket and contour screens.

How it works:
  - The engagement comes from the real toolpath, not from the stepover figure: the front half
    of the cutter is checked against the material the previous pass left (offsets of rounded
    rectangles and circles, so it is exact here). That's what shows the center slot and the
    inside corners, where offset loops go almost full width.
  - Width across the feed w and engaged arc phi give Q = w x ap x F and the mean chip
    hm = fz x w / (rt x phi). Kienzle kc = kc1 x hm^-mc (ISCAR material groups), P = Q x kc,
    torque M = P / spindle speed.
  - Only the peak is reported. It's an estimate (+-30%): rake, wear, coolant and spindle drive
    efficiency are left out.
"""

import math

from thread_mill_gen import _short

# name, kc1 N/mm2 (h = 1 mm), mc  (ISCAR material groups)
MATERIALS = [
    ('ALUMINUM', 800.0, 0.25),         # wrought, hardenable (6061, 6082, 7075)
    ('CAST ALUMINUM', 700.0, 0.25),
    ('BRASS / COPPER', 700.0, 0.27),
    ('MILD STEEL', 1350.0, 0.21),      # < 0.25% C (S235, 1018)
    ('C45 STEEL', 1500.0, 0.22),       # medium carbon, annealed (C45, 1045)
    ('ALLOY STEEL', 1775.0, 0.24),     # annealed (42CrMo4, 4140)
    ('STAINLESS', 2150.0, 0.20),       # austenitic (304, 316)
    ('CAST IRON', 1150.0, 0.20),       # grey, ferritic / pearlitic
    ('TITANIUM', 2110.0, 0.22),        # alpha-beta (Ti6Al4V)
]
NAMES = [m[0] for m in MATERIALS]
HM_MIN = 0.005             # Kienzle is not valid for thinner chips (mm)
SAMPLE = 0.5               # path sampling step (x cutter radius)
RAYS = 36                  # forward half of the cutter is sampled every 5 deg
EPS = 1e-9


def kienzle(material):
    for name, kc1, mc in MATERIALS:
        if name == material:
            return kc1, mc
    return MATERIALS[0][1:]


def sd_rrect(x, y, hx, hy, r):
    """Signed distance to a rounded rectangle centered at 0,0 (half sizes hx, hy, corner r)."""
    qx, qy = abs(x) - (hx - r), abs(y) - (hy - r)
    return math.sqrt(max(qx, 0.0) ** 2 + max(qy, 0.0) ** 2) + min(max(qx, qy), 0.0) - r


def _engage(x, y, tx, ty, rt, solid):
    """Width across the feed and engaged arc (rad) of a cutter at x, y heading tx, ty."""
    hit = []
    for i in range(RAYS + 1):
        a = math.pi * (i / float(RAYS) - 0.5)
        c, s = math.cos(a), math.sin(a)
        if solid(x + rt * (c * tx - s * ty), y + rt * (c * ty + s * tx)):
            hit.append(s)
    if not hit:
        return 0.0, 0.0
    return rt * (max(hit) - min(hit)), len(hit) * math.pi / RAYS


def _side_steps(ln, end, step, near):
    """Distances back from the end of a straight side: fine near both ends, where the corners
    change the engagement, coarse along the middle (at most a dozen samples)."""
    ts = []
    t = end
    coarse = max(4 * step, ln / 12.0)
    while t < ln - EPS:
        ts.append(t)
        t += step if t < near or t > ln - near else coarse
    ts.append(ln)
    return ts


def _rrect_path(hx, hy, r, step, near):
    """Points and CCW headings along a rounded-rectangle loop (hx = hy = r for a circle)."""
    r = min(max(r, 0.0), hx, hy)
    pts = []
    corners = [(hx - r, hy - r, 0.0), (-hx + r, hy - r, 0.5), (-hx + r, -hy + r, 1.0), (hx - r, -hy + r, 1.5)]
    for i, (cx, cy, a0) in enumerate(corners):
        # straight side ending at this corner, then the corner arc (a sharp corner gets both headings)
        nx, ny = [(0.0, 1.0), (-1.0, 0.0), (0.0, -1.0), (1.0, 0.0)][i]
        x0, y0 = cx + r * math.cos(math.pi * a0), cy + r * math.sin(math.pi * a0)
        ln = 2 * (hy - r) if i % 2 == 0 else 2 * (hx - r)
        # the machine slows down to turn a sharp corner: stop sampling just short of it
        end = min(0.2 * step, ln) if r <= EPS else 0.0
        for t in _side_steps(ln, end, step, near):
            pts.append((x0 - nx * t, y0 - ny * t, nx, ny))
        if r > EPS:
            m = max(2, int(math.ceil(0.5 * math.pi * r / max(step, r / near * step / 2.0))))
            for j in range(m + 1):
                a = math.pi * (a0 + 0.5 * j / float(m))
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a), -math.sin(a), math.cos(a)))
    return pts


def _peak_loop(hx, hy, r, rt, solid, ccw=True, quarter=False):
    """Widest (width, arc) cut along a rounded-rectangle loop. quarter: the loop and the material
    are symmetric about both axes, so the first quadrant is enough."""
    best = (0.0, 0.0)
    s = 1.0 if ccw else -1.0
    for x, y, tx, ty in _rrect_path(hx, hy, r, SAMPLE * rt, 2.0 * rt):
        if quarter and (x < -EPS or y < -EPS):
            continue
        w, a = _engage(x, y, s * tx, s * ty, rt, solid)
        if w > best[0] + 1e-6:
            best = (w, a)
    return best


class Load(object):
    """Peak power, torque and removal rate over a set of cuts (program units in, W and Nm out)."""

    def __init__(self, p):
        self.f = 25.4 if p.units == 'IN' else 1.0
        self.kc1, self.mc = kienzle(getattr(p, 'material', NAMES[0]))
        self.rpm = max(p.spindle_rpm, 1.0)
        self.z = max(p.flutes, 1)
        self.rt = p.tool_diameter / 2.0
        self.peak = {'P': 0.0, 'M': 0.0, 'Q': 0.0, 'deg': 0.0, 'what': ''}

    def side(self, what, w, arc, ap, feed):
        """Side cut of width w across the feed over an engaged arc (rad), depth ap, at feed."""
        if w <= EPS or arc <= EPS or ap <= EPS or feed <= EPS:
            return
        f = self.f
        fz = feed * f / (self.z * self.rpm)
        self._add(what, w * ap * feed * f ** 3 / 60.0, fz * w / (self.rt * arc), math.degrees(arc))

    def volume(self, what, q, feed):
        """Entry move given as removal rate q (program units^3/s), chip thickness ~ fz."""
        self._add(what, q * self.f ** 3, feed * self.f / (self.z * self.rpm), 180.0)

    def _add(self, what, q, hm, deg):
        P = q * self.kc1 * max(hm, HM_MIN) ** -self.mc / 1000.0
        if P > self.peak['P']:
            self.peak = {'P': P, 'M': P * 60.0 / (2 * math.pi * self.rpm), 'Q': q, 'deg': deg, 'what': what}


def entry(L, p, ent, feed_entry, ap):
    rt = L.rt
    tan_a = math.tan(math.radians(p.ramp_angle))
    if ent['kind'] == 'HELIX':
        rb = ent['r'] + rt
        L.volume('helical entry', math.pi * rb * rb * feed_entry * tan_a / 60.0, feed_entry)
    elif ent['kind'] == 'RAMP':
        L.volume('ramp entry', 2 * rt * feed_entry * min(2 * ent['s'] * tan_a, ap) / 60.0, feed_entry)
    elif ent['kind'] == 'PLUNGE':
        L.volume('plunge entry', math.pi * rt * rt * feed_entry / 60.0, feed_entry)


def entry_solid(ent, rt, s_len):
    """Material left after the entry bore / ramp slot and the center slot, pocket local frame."""
    x0 = ent.get('x0', 0.0)
    rb = (ent['r'] if ent['kind'] == 'HELIX' else 0.0) + rt
    slot = ent['s'] if ent['kind'] == 'RAMP' else (s_len if s_len > EPS else None)

    def solid(x, y):
        if math.hypot(x - x0, y) <= rb:
            return False
        return slot is None or sd_rrect(x, y, slot + rt, rt, rt) > 0.0
    return solid


def rect_loops(L, loops, solid, ap, feed, what, prev=None):
    """Offset loops (hx, hy, r) cut from the inside out, each one after the previous (prev: the
    loop cut before the first one, None when solid is the material left by the entry)."""
    rt = L.rt
    seen = {}
    for hx, hy, r in loops:
        key = None
        if prev is not None:
            # the peak only depends on the corner geometry relative to the previous loop
            hp, vp, rp = prev
            key = tuple(round(v / rt, 4) for v in (r, rp, hx - r - hp + rp, hy - r - vp + rp,
                                                    min(hx - r, 3 * rt), min(hy - r, 3 * rt)))
        if key not in seen:
            seen[key] = _peak_loop(hx, hy, r, rt, solid, quarter=True)
        w, a = seen[key]
        L.side(what, w, a, ap, feed)
        solid = (lambda hx, hy, r: lambda x, y: sd_rrect(x, y, hx + rt, hy + rt, r + rt) > 0.0)(hx, hy, r)
        prev = (hx, hy, r)


def circ_spiral(L, r0, r1, so, solid0, ap, feed, feed_entry, what):
    """Spiral from r0 to r1 where each turn is one stepover out from the previous one."""
    rt = L.rt
    n = max(1, int(math.ceil((r1 - r0) / max(so / 4.0, EPS))))
    for i in range(n + 1):
        r = r0 + (r1 - r0) * i / n
        rc = max(r - so, r0) + rt
        w, a = _engage(r, 0.0, 0.0, 1.0, rt, lambda x, y: math.hypot(x, y) > rc and solid0(x, y))
        L.side(what, w, a, ap, feed_entry if r < rt - EPS else feed)


def contour_loops(L, offs, shape, island, stock, fits, ccw, ap, feed, what):
    """Loops at island offsets offs (outside-in); shape(o) -> (hx, hy, r) of the loop, fits(d) ->
    True when the island offset by d is inside the stock block."""
    rt = L.rt
    prev = None
    for o in offs:
        lim = prev - rt if prev is not None else None
        if lim is not None and fits(o + rt):
            # all material in reach is stock: straight sides cut prev - o, convex corners less
            w = min(prev - o, 2 * rt)
            L.side(what, w, math.acos(max(-1.0, 1.0 - w / rt)), ap, feed)
            prev = o
            continue

        def solid(x, y):
            d = island(x, y)
            return stock(x, y) and d > 0.0 and (lim is None or d < lim)
        hx, hy, r = shape(o)
        w, a = _peak_loop(hx, hy, r, rt, solid, ccw)
        L.side(what, w, a, ap, feed)
        prev = o


def adaptive_cut(L, p, ap, feed):
    """Spiral, channel and stadium passes run at the designed straight-cut engagement."""
    L.side('adaptive passes', 2 * p.opt_load * L.rt, math.acos(1.0 - 2.0 * p.opt_load), ap, feed)


def effort_text(p, e):
    """One line for the screens."""
    if not e or e['P'] <= 0.0:
        return ''
    if p.units == 'IN':
        q = 'MRR {:.2f} IN3/MIN'.format(e['Q'] * 60.0 / 16387.064)
    else:
        q = 'MRR {:.1f} CM3/MIN'.format(e['Q'] * 60.0 / 1000.0)
    return 'PEAK ~{:.0f} W  ·  {:.2f} NM  ·  {}\n{:.0f}° ENGAGED IN {}'.format(
        e['P'], e['M'], q, e['deg'], e['what'].upper())


def effort_comment(p, e):
    """G-code header lines."""
    if not e or e['P'] <= 0.0:
        return []
    if p.units == 'IN':
        q = '{} in3/min'.format(_short(round(e['Q'] * 60.0 / 16387.064, 2)))
    else:
        q = '{} cm3/min'.format(_short(round(e['Q'] * 60.0 / 1000.0, 1)))
    return ['(EFFORT: estimate for {}, net cutting power at the spindle, +-30%)'.format(
                getattr(p, 'material', NAMES[0]).lower()),
            '(  peak ~{} W, {} Nm at {} rpm, MRR {}, {} deg engaged in {})'.format(
                int(round(e['P'])), _short(round(e['M'], 2)), _short(p.spindle_rpm), q,
                int(round(e['deg'])), e['what'])]
