#!/usr/bin/env python3
"""Genera un SVG isométrico (30 grados) con el calendario de contribuciones de
GitHub y un gato naranja que salta por las barras con contribuciones.

Uso:
  GITHUB_TOKEN=... python generate_chart.py --login USUARIO --out assets/contrib-cat.svg
  python generate_chart.py --sample --out assets/contrib-cat.svg   (datos de ejemplo)
"""
import argparse
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta

TW = 12                      # semiancho de celda
TY = TW * math.tan(math.radians(30))
MARGIN = 28
EMPTY_H = 2.0
MAX_BAR_H = 34.0
CAT_SCALE = 0.3
PALETTE = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"]
BG = "#0d1117"
TEXT_DIM = "#8b949e"
TEXT_STRONG = "#e6edf3"
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{totalContributions weeks{contributionDays{date contributionCount weekday}}}}}}"""



def fetch_days(login, token):
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": "bearer " + token,
            "Content-Type": "application/json",
            "User-Agent": "contrib-cat-chart",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as err:
        sys.exit("GitHub respondio %s: revisa el token y el usuario." % err.code)
    except urllib.error.URLError as err:
        sys.exit("No se pudo conectar con GitHub: %s" % err.reason)
    if payload.get("errors") or not payload.get("data", {}).get("user"):
        sys.exit("La API devolvio un error: %s" % json.dumps(payload.get("errors")))
    weeks = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = []
    for wi, week in enumerate(weeks):
        for d in week["contributionDays"]:
            days.append((wi, d["weekday"], d["contributionCount"], d["date"]))
    return days


def sample_days():
    rng = random.Random(7)
    start = date.today() - timedelta(days=364)
    start -= timedelta(days=(start.weekday() + 1) % 7)   # domingo anterior
    days = []
    for i in range(53 * 7):
        d = start + timedelta(days=i)
        if d > date.today():
            break
        wd = (d.weekday() + 1) % 7
        base = rng.choice([0, 0, 0, 1, 2, 3, 5, 8, 13, 21])
        if wd in (0, 6):
            base //= 2
        days.append((i // 7, wd, base, d.isoformat()))
    return days


def streaks(days):
    ordered = sorted(days, key=lambda d: d[3])
    best = run = 0
    for _, _, count, _ in ordered:
        run = run + 1 if count > 0 else 0
        best = max(best, run)
    current = 0
    seq = [c for _, _, c, _ in ordered]
    if seq and seq[-1] == 0:
        seq = seq[:-1]
    for c in reversed(seq):
        if c == 0:
            break
        current += 1
    return current, best


def levels(days):
    nonzero = sorted(c for _, _, c, _ in days if c > 0)
    if not nonzero:
        return lambda c: 0
    cuts = [nonzero[min(len(nonzero) - 1, int(len(nonzero) * q))] for q in (0.25, 0.5, 0.75)]
    def level(c):
        if c == 0:
            return 0
        return 1 + sum(c > cut for cut in cuts)
    return level


def shade(hex_color, factor):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


FPS = 24
L1 = L2 = 17.0
H0 = 32.4
HIP_Y = 130.0 - H0
# 0 delantera cercana, 1 trasera cercana, 2 delantera lejana, 3 trasera lejana
HIPS = [100.0, 52.0, 94.0, 58.0]
IS_FRONT = [True, False, True, False]
GAIT_PHASE = [0.0, 0.75, 0.5, 0.25]
IDLE_FOOT = [4.0, -4.0, 2.0, -2.0]
CROUCH_T, LAUNCH_T, FLIGHT_T, LAND_T, RECOVER_T, IDLE_T = 0.13, 0.06, 0.34, 0.09, 0.10, 0.10
WALK_T, STRIDE, STANCE = 0.46, 24.0, 0.62
WALK_MAX_DIST, WALK_MAX_DZ = 20.0, 8.0

FLIGHT_KEYS = [
    (0.00, None),
    (0.25, [(-55, -25), (35, 55), (-47, -20), (27, 60)]),
    (0.50, [(-50, -15), (40, 35), (-42, -10), (32, 40)]),
    (0.80, [(-40, -5), (30, 25), (-32, 0), (22, 30)]),
    (1.00, [(-18, -4), (18, 30), (-10, 0), (10, 34)]),
]


def ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def lerp(a, b, e):
    return a + (b - a) * e


def ik(fx, fy, front):
    d = math.hypot(fx, fy)
    dmax = L1 + L2 - 0.05
    if d > dmax:
        fx, fy, d = fx * dmax / d, fy * dmax / d, dmax
    d = max(d, 6.0)
    cos_a2 = max(-1.0, min(1.0, (d * d - L1 * L1 - L2 * L2) / (2 * L1 * L2)))
    a2 = math.acos(cos_a2) * (-1 if front else 1)
    beta = math.atan2(L2 * math.sin(a2), L1 + L2 * math.cos(a2))
    a1 = math.atan2(-fx, fy) - beta
    return math.degrees(a1), math.degrees(a2)


def stance_legs(h, foot_x):
    return [ik(foot_x[i], h, IS_FRONT[i]) for i in range(4)]


def blend_legs(a, b, e):
    return [(lerp(a[i][0], b[i][0], e), lerp(a[i][1], b[i][1], e)) for i in range(4)]


def flight_legs(u, takeoff):
    keys = [(0.0, takeoff)] + FLIGHT_KEYS[1:]
    for (u0, p0), (u1, p1) in zip(keys, keys[1:]):
        if u <= u1:
            return blend_legs(p0, p1, ease((u - u0) / (u1 - u0)))
    return keys[-1][1]


def mk(x, y, rot, face, sy, gx, gy, sh, dy, legs):
    return (x, y, rot, face, sy, gx, gy, sh, dy, legs)


def idle_frames(pos, f0, f1, dur):
    n = max(1, int(round(dur * FPS)))
    legs = stance_legs(H0, IDLE_FOOT)
    return [mk(pos[0], pos[1], 0, lerp(f0, f1, ease(k / n)), 1, pos[0], pos[1], 1, 0, legs)
            for k in range(1, n + 1)]


def jump_frames(a, b, face):
    ax, ay = a
    bx, by = b
    dist = math.hypot(bx - ax, by - ay)
    apex = 12 + min(18, 0.25 * dist) + max(0, ay - by) * 0.5
    total = CROUCH_T + LAUNCH_T + FLIGHT_T + LAND_T + RECOVER_T
    n = int(round(total * FPS))
    launch_end = stance_legs(H0 + 2.5, [IDLE_FOOT[0] + 6, IDLE_FOOT[1] - 8, IDLE_FOOT[2] + 6, IDLE_FOOT[3] - 8])
    land_foot = [10.0, -8.0, 8.0, -5.0]
    out = []
    for k in range(1, n + 1):
        t = k / FPS
        if t <= CROUCH_T:
            e = ease(t / CROUCH_T)
            h = H0 - 9 * e
            out.append(mk(ax, ay, 4 * e, face, 1, ax, ay, 1, H0 - h, stance_legs(h, IDLE_FOOT)))
            continue
        t -= CROUCH_T
        if t <= LAUNCH_T:
            e = ease(t / LAUNCH_T)
            h = H0 - 9 + 11.5 * e
            foot = [IDLE_FOOT[0] + 6 * e, IDLE_FOOT[1] - 8 * e, IDLE_FOOT[2] + 6 * e, IDLE_FOOT[3] - 8 * e]
            out.append(mk(ax, ay, lerp(4, -12, e), face, 1, ax, ay, 1, H0 - h, stance_legs(h, foot)))
            continue
        t -= LAUNCH_T
        if t <= FLIGHT_T:
            u = t / FLIGHT_T
            gx, gy = lerp(ax, bx, u), lerp(ay, by, u)
            lift = 4 * apex * u * (1 - u)
            sh = 1 - 0.45 * lift / apex
            out.append(mk(gx, gy - lift, lerp(-12, 10, ease(u)), face, 1, gx, gy, sh,
                          lerp(-2.5, 0, ease(u * 3)), flight_legs(u, launch_end)))
            continue
        t -= FLIGHT_T
        end_flight = flight_legs(1.0, launch_end)
        if t <= LAND_T:
            e = ease(t / LAND_T)
            h = H0 - 7 * e
            w = ease(t / (0.4 * LAND_T))
            legs = blend_legs(end_flight, stance_legs(h, land_foot), w)
            out.append(mk(bx, by, lerp(10, 3, e), face, 1, bx, by, 1, H0 - h, legs))
            continue
        t -= LAND_T
        u = min(1.0, t / RECOVER_T)
        h = H0 - 7 * (1 - ease(u)) + 1.5 * math.sin(math.pi * u) * (1 - u)
        foot = [lerp(land_foot[i], IDLE_FOOT[i], ease(u)) for i in range(4)]
        out.append(mk(bx, by, lerp(3, 0, ease(u)), face, 1, bx, by, 1, H0 - h, stance_legs(h, foot)))
    return out


def gait_x(q):
    if q < STANCE:
        return STRIDE / 2 - STRIDE * (q / STANCE)
    tt = (q - STANCE) / (1 - STANCE)
    return -STRIDE / 2 + STRIDE * ease(tt)


def gait_lift(q):
    if q < STANCE:
        return 0.0
    return 6.5 * math.sin(math.pi * (q - STANCE) / (1 - STANCE))


def walk_frames(a, b, face):
    ax, ay = a
    bx, by = b
    dist = math.hypot(bx - ax, by - ay)
    k_cycles = max(1, int(round(dist / (STRIDE * CAT_SCALE / STANCE))))
    total = k_cycles * WALK_T
    n = int(round(total * FPS))
    out = []
    for k in range(1, n + 1):
        t = k / FPS
        s = t / (n / FPS)
        x, y = lerp(ax, bx, s), lerp(ay, by, s)
        w = min(ease(t / 0.12), ease((n / FPS - t) / 0.12))
        legs = []
        for i in range(4):
            q = (t / WALK_T + GAIT_PHASE[i]) % 1.0
            fx = IDLE_FOOT[i] + w * gait_x(q)
            fy = H0 - w * gait_lift(q)
            legs.append(ik(fx, fy, IS_FRONT[i]))
        bob = 0.9 * math.sin(4 * math.pi * t / WALK_T + 0.3) * w
        rot = 1.2 * math.sin(2 * math.pi * t / WALK_T) * w
        out.append(mk(x, y, rot, face, 1, x, y, 1, bob, legs))
    return out


def build_frames(points):
    pos = points[0]
    face = 1
    frames = [mk(pos[0], pos[1], 0, face, 1, pos[0], pos[1], 1, 0, stance_legs(H0, IDLE_FOOT))]
    for a, b in zip(points, points[1:]):
        new_face = 1 if b[0] > a[0] else (-1 if b[0] < a[0] else face)
        frames += idle_frames(a, face, new_face, IDLE_T)
        face = new_face
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        if dist <= WALK_MAX_DIST and abs(b[1] - a[1]) <= WALK_MAX_DZ + 7.0:
            frames += walk_frames(a, b, face)
        else:
            frames += jump_frames(a, b, face)
    return frames


CAT_DEFS = """<defs>
<linearGradient id="cgBody" gradientUnits="userSpaceOnUse" x1="0" y1="66" x2="0" y2="114"><stop offset="0" stop-color="#ffb866"/><stop offset="0.45" stop-color="#f28c28"/><stop offset="1" stop-color="#c96a16"/></linearGradient>
<linearGradient id="cgBelly" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff0d6"/><stop offset="1" stop-color="#e3bf8c"/></linearGradient>
<radialGradient id="cgHead" cx="0.38" cy="0.3" r="0.85"><stop offset="0" stop-color="#ffc47c"/><stop offset="0.55" stop-color="#f28c28"/><stop offset="1" stop-color="#c3601a"/></radialGradient>
<linearGradient id="cgNear" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#ffb866"/><stop offset="0.6" stop-color="#f28c28"/><stop offset="1" stop-color="#cc6c17"/></linearGradient>
<linearGradient id="cgFar" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#cf7a22"/><stop offset="1" stop-color="#8f4b10"/></linearGradient>
<linearGradient id="cgSock" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f28c28"/><stop offset="0.5" stop-color="#f7b872"/><stop offset="0.68" stop-color="#fde3c0"/><stop offset="1" stop-color="#e3bf8c"/></linearGradient>
<linearGradient id="cgSockFar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b8681a"/><stop offset="0.6" stop-color="#d6a56c"/><stop offset="1" stop-color="#b98c5c"/></linearGradient>
<radialGradient id="cgIris" cx="0.5" cy="0.4" r="0.7"><stop offset="0" stop-color="#e6ff8a"/><stop offset="0.55" stop-color="#8fc93a"/><stop offset="1" stop-color="#4a8212"/></radialGradient>
<radialGradient id="cgMuz" cx="0.5" cy="0.35" r="0.8"><stop offset="0" stop-color="#fff3df"/><stop offset="1" stop-color="#e8c898"/></radialGradient>
<linearGradient id="cgEar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f7b0b0"/><stop offset="1" stop-color="#c6666f"/></linearGradient>
<clipPath id="cgClip"><ellipse cx="74" cy="90" rx="44" ry="21"/><ellipse cx="98" cy="92" rx="22" ry="19"/><ellipse cx="52" cy="95" rx="19" ry="17"/></clipPath>
</defs>"""

CAT_TAIL_SVG = (
    '<g transform="translate(36 92)"><g>'
    '<animateTransform attributeName="transform" type="rotate" values="-9;9;-9" dur="1.1s" repeatCount="indefinite" calcMode="spline" keySplines="0.4 0 0.6 1;0.4 0 0.6 1" keyTimes="0;0.5;1"/>'
    '<path d="M0 0 C-26 4 -34 -22 -18 -40" fill="none" stroke="#c3601a" stroke-width="10.5" stroke-linecap="round"/>'
    '<path d="M0 0 C-26 4 -34 -22 -18 -40" fill="none" stroke="#f28c28" stroke-width="8.5" stroke-linecap="round"/>'
    '<path d="M0 0 C-26 4 -34 -22 -18 -40" fill="none" stroke="#a85512" stroke-width="8.5" stroke-dasharray="3 7.5" opacity="0.6"/>'
    '<path d="M-1 -2.5 C-27 1.5 -35 -22 -19.5 -41" fill="none" stroke="#ffc58a" stroke-width="2.2" stroke-linecap="round" opacity="0.55"/>'
    '<circle cx="-18" cy="-40" r="4.2" fill="#8a4410"/>'
    '</g></g>'
)

CAT_BODY_SVG = (
    '<ellipse cx="74" cy="110" rx="46" ry="5" fill="#000" opacity="0.18"/>'
    '<g fill="url(#cgBody)"><ellipse cx="74" cy="90" rx="44" ry="21"/><ellipse cx="98" cy="92" rx="22" ry="19"/>'
    '<ellipse cx="52" cy="95" rx="19" ry="17"/></g>'
    '<ellipse cx="78" cy="106" rx="29" ry="8" fill="url(#cgBelly)"/>'
    '<g clip-path="url(#cgClip)" fill="none" stroke="#a85512" stroke-width="5" stroke-linecap="round" opacity="0.55">'
    '<path d="M44 66 q-5 14 1 30"/><path d="M58 64 q-5 16 0 32"/><path d="M74 63 q-4 16 1 30"/><path d="M90 66 q-4 14 0 26"/></g>'
    '<g clip-path="url(#cgClip)" fill="none" stroke-linecap="round">'
    '<path d="M35 92 C36 80 52 76 62 88" stroke="#b05a14" stroke-width="1.8" opacity="0.3"/>'
    '<path d="M42 77 C56 68 86 66 108 76" stroke="#ffd9a3" stroke-width="2.6" opacity="0.5"/></g>'
)

CAT_HEAD_SVG = (
    '<ellipse cx="112" cy="86" rx="17" ry="14" fill="url(#cgBody)"/>'
    '<g clip-path="url(#cgClip)"><ellipse cx="116" cy="90" rx="22" ry="6" fill="#6e3208" opacity="0.3"/></g>'
    '<polygon points="96,56 100,24 122,44" fill="#f28c28" stroke="#f28c28" stroke-width="3" stroke-linejoin="round"/>'
    '<polygon points="96,56 100,24 122,44" fill="url(#cgHead)"/>'
    '<polygon points="102,50 104,33 116,44" fill="url(#cgEar)"/>'
    '<polygon points="114,44 136,24 140,56" fill="#f28c28" stroke="#f28c28" stroke-width="3" stroke-linejoin="round"/>'
    '<polygon points="114,44 136,24 140,56" fill="url(#cgHead)"/>'
    '<polygon points="121,44 133,33 135,50" fill="url(#cgEar)"/>'
    '<ellipse cx="118" cy="66" rx="29" ry="25" fill="url(#cgHead)"/>'
    '<path d="M118 42 v8 M110 43 l2 7 M126 43 l-2 7" fill="none" stroke="#a85512" stroke-width="2.4" stroke-linecap="round" opacity="0.8"/>'
    '<path d="M91 62 l7 2 M91 69 l7 -1 M145 62 l-7 2 M145 69 l-7 -1" fill="none" stroke="#a85512" stroke-width="2.2" stroke-linecap="round" opacity="0.8"/>'
    '<ellipse cx="108" cy="63" rx="6.8" ry="7.2" fill="#f4f1e6"/><ellipse cx="128" cy="63" rx="6.8" ry="7.2" fill="#f4f1e6"/>'
    '<ellipse cx="108" cy="63.5" rx="5.2" ry="6" fill="url(#cgIris)"/><ellipse cx="128" cy="63.5" rx="5.2" ry="6" fill="url(#cgIris)"/>'
    '<ellipse cx="108" cy="63.5" rx="1.9" ry="5.2" fill="#111"/><ellipse cx="128" cy="63.5" rx="1.9" ry="5.2" fill="#111"/>'
    '<circle cx="110" cy="60.5" r="1.7" fill="#fff"/><circle cx="130" cy="60.5" r="1.7" fill="#fff"/>'
    '<circle cx="106.4" cy="66.2" r="0.9" fill="#fff" opacity="0.8"/><circle cx="126.4" cy="66.2" r="0.9" fill="#fff" opacity="0.8"/>'
    '<path d="M100.5 61 q7.5 -9 15 0 M120.5 61 q7.5 -9 15 0" fill="none" stroke="#7d3f0d" stroke-width="1.8" stroke-linecap="round"/>'
    '<circle cx="113.5" cy="78" r="7.5" fill="url(#cgMuz)"/><circle cx="122.5" cy="78" r="7.5" fill="url(#cgMuz)"/>'
    '<path d="M113.5 71.5 h9 q0 3.5 -4.5 5.5 q-4.5 -2 -4.5 -5.5z" fill="#e0767e" stroke="#e0767e" stroke-width="1" stroke-linejoin="round"/>'
    '<ellipse cx="116" cy="72.4" rx="2.2" ry="0.9" fill="#fff" opacity="0.55"/>'
    '<path d="M118 77 v3.5 M118 80.5 q-3.5 3.5 -7 0.5 M118 80.5 q3.5 3.5 7 0.5" fill="none" stroke="#7a3d10" stroke-width="1.4" stroke-linecap="round"/>'
    '<path d="M106 78 L84 66 M106 81 L82 73 M130 78 L152 66 M130 81 L154 73" fill="none" stroke="#e9d3b0" stroke-width="1" stroke-linecap="round" opacity="0.85"/>'
)


def trk(kind, values, dur):
    return ('<animateTransform attributeName="transform" type="%s" dur="%s" repeatCount="indefinite" '
            'calcMode="linear" values="%s"/>' % (kind, dur, ";".join(values)))


def anim_group(kind, values, dur, inner):
    if len(values) == 1:
        return '<g transform="%s(%s)">%s</g>' % (kind, values[0], inner)
    return '<g>%s%s</g>' % (trk(kind, values, dur), inner)


def leg_markup(i, a1, a2, dur):
    far = i >= 2
    front = IS_FRONT[i]
    fill = "url(#cgFar)" if far else "url(#cgNear)"
    sock = "url(#cgSockFar)" if far else "url(#cgSock)"
    if front:
        thigh = '<path d="M-6 -3 C-8 6 -6.5 13 -4.6 17.5 L4.6 17.5 C6.2 12 7 5 6 -3Z" fill="%s"/>' % fill
    else:
        thigh = '<path d="M-9.5 -8 C-12 4 -8.5 12 -4.6 17.5 L4.6 17.5 C7.5 11 9.5 2 8.5 -8Z" fill="%s"/>' % fill
    shin = ('<path d="M-4.3 -0.5 C-4.2 6 -3.7 11 -3.5 15 L3.5 15 C3.8 11 4.2 6 4.3 -0.5Z" fill="%s"/>'
            '<ellipse cx="1.8" cy="15.6" rx="6.6" ry="3.7" fill="%s"/>'
            '<path d="M-0.5 17.4 v1.4 M2.2 17.6 v1.4 M4.8 17.2 v1.4" stroke="#a47a4c" stroke-width="0.7" stroke-linecap="round"/>'
            % (sock, "#fde3c0" if not far else "#b98c5c"))
    lower = '<g transform="translate(0 %s)">%s</g>' % (L1, anim_group("rotate", a2, dur, shin))
    return '<g transform="translate(%s %s)">%s</g>' % (HIPS[i], HIP_Y, anim_group("rotate", a1, dur, thigh + lower))


def cat_markup(points):
    if len(points) < 2:
        frames = [mk(points[0][0], points[0][1], 0, 1, 1, points[0][0], points[0][1], 1, 0,
                     stance_legs(H0, IDLE_FOOT))]
    else:
        frames = build_frames(points)
    n = len(frames)
    dur = "%.3fs" % ((n - 1) / FPS) if n > 1 else "1s"

    def col(fn, fmt):
        return [fmt % fn(f) for f in frames]

    pos = col(lambda f: (f[0], f[1]), "%.1f %.1f")
    rot = col(lambda f: f[2], "%.1f")
    scl = col(lambda f: (f[3], f[4]), "%.2f %.2f")
    gnd = col(lambda f: (f[5], f[6]), "%.1f %.1f")
    shs = col(lambda f: (f[7], f[7]), "%.2f %.2f")
    bdy = col(lambda f: (0, f[8]), "%.0f %.1f")
    legs = [[("%.1f" % f[9][i][0]) for f in frames] for i in range(4)]
    kn = [[("%.1f" % f[9][i][1]) for f in frames] for i in range(4)]
    if n == 1:
        pos, rot, scl, gnd, shs, bdy = ([v[0]] for v in (pos, rot, scl, gnd, shs, bdy))
        legs = [[v[0]] for v in legs]
        kn = [[v[0]] for v in kn]
    shadow_el = '<ellipse cx="0" cy="0" rx="13" ry="4.8" fill="#000" opacity="0.38"/>'

    def wrap(kind, vals, inner):
        return anim_group(kind, vals, dur, inner)

    far_legs = leg_markup(3, legs[3], kn[3], dur) + leg_markup(2, legs[2], kn[2], dur)
    near_legs = leg_markup(1, legs[1], kn[1], dur) + leg_markup(0, legs[0], kn[0], dur)
    body = wrap("translate", bdy, CAT_TAIL_SVG + far_legs + CAT_BODY_SVG + near_legs + CAT_HEAD_SVG)
    sprite = '<g transform="scale(%s) translate(-75 -130)">%s</g>' % (CAT_SCALE, body)
    cat = wrap("translate", pos, wrap("rotate", rot, wrap("scale", scl, sprite)))
    shadow = wrap("translate", gnd, wrap("scale", shs, shadow_el))
    return CAT_DEFS + shadow + cat


def render(days, login):
    weeks = max(d[0] for d in days) + 1 if days else 53
    level = levels(days)
    max_count = max((c for _, _, c, _ in days), default=0)
    total = sum(c for _, _, c, _ in days)
    current, best = streaks(days)

    ox = 8 * TW + MARGIN
    oy = MARGIN + 100 + MAX_BAR_H

    def iso(gx, gy, z=0.0):
        return (gx - gy) * TW + ox, (gx + gy) * TY + oy - z

    def height(count):
        if count == 0 or max_count == 0:
            return EMPTY_H
        return 6 + MAX_BAR_H * math.sqrt(count / max_count)

    def pts(points):
        return " ".join("%.1f,%.1f" % p for p in points)

    width = int((weeks + 8) * TW + 2 * MARGIN)
    bottom = (weeks + 7) * TY + oy + MARGIN
    height_px = int(bottom)

    cells = sorted(days, key=lambda d: (d[0] + d[1], d[1]))
    shapes = []
    for gx, gy, count, day in cells:
        h = height(count)
        color = PALETTE[level(count)]
        left = [iso(gx, gy + 1), iso(gx + 1, gy + 1), iso(gx + 1, gy + 1, h), iso(gx, gy + 1, h)]
        right = [iso(gx + 1, gy), iso(gx + 1, gy + 1), iso(gx + 1, gy + 1, h), iso(gx + 1, gy, h)]
        top = [iso(gx, gy, h), iso(gx + 1, gy, h), iso(gx + 1, gy + 1, h), iso(gx, gy + 1, h)]
        label = "%s: %d contribuciones" % (day, count)
        shapes.append(
            '<g><title>%s</title>'
            '<polygon points="%s" fill="%s"/><polygon points="%s" fill="%s"/>'
            '<polygon points="%s" fill="%s"/></g>'
            % (label, pts(left), shade(color, 0.72), pts(right), shade(color, 0.5), pts(top), color)
        )

    hops = [d for d in sorted(days, key=lambda d: d[3]) if d[2] > 0]
    cat = ""
    if hops:
        cat = cat_markup([iso(gx + 0.5, gy + 0.5, height(c)) for gx, gy, c, _ in hops])

    stats = [
        ("Contribuciones en el último año", str(total)),
        ("Racha actual", "%d días" % current),
        ("Racha más larga", "%d días" % best),
        ("Máximo en un día", str(max_count)),
    ]
    stat_nodes = []
    for i, (name, value) in enumerate(stats):
        y = MARGIN + 14 + i * 22
        stat_nodes.append(
            '<text x="%d" y="%d" text-anchor="end" font-family="%s" font-size="12" fill="%s">%s'
            '<tspan fill="%s" dx="10">%s</tspan></text>'
            % (width - MARGIN, y, FONT, TEXT_DIM, name, TEXT_STRONG, value)
        )

    legend_y = height_px - MARGIN
    legend = ['<text x="%d" y="%d" font-family="%s" font-size="11" fill="%s">Menos</text>'
              % (MARGIN, legend_y, FONT, TEXT_DIM)]
    for i, color in enumerate(PALETTE):
        legend.append('<rect x="%d" y="%d" width="11" height="11" rx="2" fill="%s"/>'
                      % (MARGIN + 44 + i * 15, legend_y - 10, color))
    legend.append('<text x="%d" y="%d" font-family="%s" font-size="11" fill="%s">Más</text>'
                  % (MARGIN + 44 + 5 * 15 + 4, legend_y, FONT, TEXT_DIM))

    empty = ""
    if total == 0:
        empty = ('<text x="%d" y="%d" text-anchor="middle" font-family="%s" font-size="13" fill="%s">'
                 'Sin contribuciones en este periodo</text>' % (width // 2, height_px // 2, FONT, TEXT_DIM))

    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img">'
        '<title>Contribuciones de %s en 3D</title>'
        '<desc>Calendario anual de contribuciones en vista isométrica. Cada barra es un dia; '
        'un gato naranja salta entre los dias con actividad.</desc>'
        '<rect width="%d" height="%d" fill="%s"/>%s%s%s%s%s</svg>'
        % (width, height_px, width, height_px, login, width, height_px, BG,
           "".join(shapes), cat, "".join(stat_nodes), "".join(legend), empty)
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", default=os.environ.get("GITHUB_ACTOR", ""))
    parser.add_argument("--out", default="assets/contrib-cat.svg")
    parser.add_argument("--sample", action="store_true")
    args = parser.parse_args()

    if args.sample:
        days = sample_days()
        login = args.login or "ejemplo"
    else:
        token = os.environ.get("GITHUB_TOKEN")
        if not token or not args.login:
            sys.exit("Falta GITHUB_TOKEN o --login. Usa --sample para datos de ejemplo.")
        days = fetch_days(args.login, token)
        login = args.login

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(render(days, login))
    print("Escrito %s (%d dias)" % (args.out, len(days)))


if __name__ == "__main__":
    main()
