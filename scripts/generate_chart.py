import argparse
import base64
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta

TW = 12 
TY = TW * math.tan(math.radians(30))
MARGIN = 28
EMPTY_H = 2.0
MAX_BAR_H = 34.0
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
    start -= timedelta(days=(start.weekday() + 1) % 7)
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
CROUCH_T, LAUNCH_T, FLIGHT_T = 0.13, 0.06, 0.34
WALK_FRAMES = 12
GRID_PER_CYCLE = 0.99
WALK_MAX_GRID = 1.6 
WALK_MAX_DZ = 10.0 
TURN_STEP_FRAMES = 2  
IDLE_FRAMES = 2
SHADOW_RX, SHADOW_RY = 16.0, 9.2
HERE = os.path.dirname(os.path.abspath(__file__))


def load_atlas():
    with open(os.path.join(HERE, "cat_atlas.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    with open(os.path.join(HERE, "cat_atlas.webp"), "rb") as fh:
        meta["data"] = base64.b64encode(fh.read()).decode("ascii")
    return meta


def yaw_bin(dgx, dgy, bins):
    return int(round(math.degrees(math.atan2(-dgy, dgx)) / (360.0 / bins))) % bins


def turn_steps(k0, k1, bins):
    d = (k1 - k0) % bins
    return d - bins if d > bins // 2 else d


def build_timeline(path, iso, atlas):
    """path: lista de (gx, gy, altura_px) en el centro de cada barra. Devuelve cuadros a 24 fps."""
    bins, clips = atlas["bins"], atlas["clips"]
    frames = []

    def add(x, y, gx, gy, shadow, idx):
        frames.append((x, y, gx, gy, shadow, idx))

    k = yaw_bin(path[1][0] - path[0][0], path[1][1] - path[0][1], bins)
    walk_i = 0
    x0, y0 = iso(*path[0])
    for _ in range(IDLE_FRAMES):
        add(x0, y0, x0, y0, 1.0, clips["idle"]["base"] + k)
    for a, b in zip(path, path[1:]):
        ax, ay = iso(*a)
        bx, by = iso(*b)
        dgx, dgy = b[0] - a[0], b[1] - a[1]
        k1 = yaw_bin(dgx, dgy, bins)
        d = turn_steps(k, k1, bins)
        for _ in range(abs(d)):
            k = (k + (1 if d > 0 else -1)) % bins
            for _ in range(TURN_STEP_FRAMES):
                add(ax, ay, ax, ay, 1.0, clips["walk"]["base"] + (walk_i % WALK_FRAMES) * bins + k)
                walk_i += 1
        grid = math.hypot(dgx, dgy)
        if grid <= WALK_MAX_GRID and abs(b[2] - a[2]) <= WALK_MAX_DZ:
            n = max(1, int(round(grid / GRID_PER_CYCLE))) * WALK_FRAMES
            for i in range(1, n + 1):
                s = i / n
                x, y = ax + (bx - ax) * s, ay + (by - ay) * s
                add(x, y, x, y, 1.0, clips["walk"]["base"] + (walk_i % WALK_FRAMES) * bins + k)
                walk_i += 1
        else:
            n = clips["jump"]["count"]
            dist = math.hypot(bx - ax, by - ay)
            apex = 1.3 * (12 + min(18, 0.25 * dist) + max(0, ay - by) * 0.5)
            for i in range(1, n + 1):
                u = min(1.0, max(0.0, (i / FPS - CROUCH_T - LAUNCH_T) / FLIGHT_T))
                gx_, gy_ = ax + (bx - ax) * u, ay + (by - ay) * u
                lift = 4 * apex * u * (1 - u)
                add(gx_, gy_ - lift, gx_, gy_, 1 - 0.45 * lift / apex,
                    clips["jump"]["base"] + (i - 1) * bins + k)
        for _ in range(IDLE_FRAMES):
            add(bx, by, bx, by, 1.0, clips["idle"]["base"] + k)
    return frames


def cat_markup(path, iso, atlas):
    dpr, fw, fh, cols = atlas["dpr"], atlas["fw"], atlas["fh"], atlas["cols"]
    rows = (max(c["base"] + c["count"] * atlas["bins"] for c in atlas["clips"].values()) + cols - 1) // cols
    cell_w, cell_h = fw / dpr, fh / dpr
    ax, ay = atlas["anchor"][0] / dpr, atlas["anchor"][1] / dpr
    if len(path) < 2:
        x, y = iso(*path[0])
        frames = [(x, y, x, y, 1.0, atlas["clips"]["idle"]["base"] + 7)]
    else:
        frames = build_timeline(path, iso, atlas)
    n = len(frames)
    dur = "%.3fs" % (n / FPS)

    def linear(kind, values):
        vals = values + [values[-1]]
        return ('<animateTransform attributeName="transform" type="%s" dur="%s" repeatCount="indefinite" '
                'calcMode="linear" values="%s"/>' % (kind, dur, ";".join(vals)))

    def discrete(attr, values):
        return ('<animate attributeName="%s" dur="%s" repeatCount="indefinite" calcMode="discrete" '
                'values="%s"/>' % (attr, dur, ";".join(values)))

    idx0 = frames[0][5]
    img_x = ["%.2f" % (-(f[5] % cols) * cell_w) for f in frames]
    img_y = ["%.2f" % (-(f[5] // cols) * cell_h) for f in frames]
    image = ('<image width="%.2f" height="%.2f" x="%.2f" y="%.2f" href="data:image/webp;base64,%s">%s%s</image>'
             % (cols * cell_w, rows * cell_h, float(img_x[0]), float(img_y[0]), atlas["data"],
                discrete("x", img_x) if n > 1 else "", discrete("y", img_y) if n > 1 else ""))
    sprite = ('<svg x="%.2f" y="%.2f" width="%.2f" height="%.2f" viewBox="0 0 %.2f %.2f">%s</svg>'
              % (-ax, -ay, cell_w, cell_h, cell_w, cell_h, image))
    shadow = '<ellipse cx="0" cy="0" rx="%s" ry="%s" fill="#000" opacity="0.38"/>' % (SHADOW_RX, SHADOW_RY)
    if n == 1:
        f = frames[0]
        return ('<g transform="translate(%.1f %.1f)">%s</g><g transform="translate(%.1f %.1f)">%s</g>'
                % (f[2], f[3], shadow, f[0], f[1], sprite))
    pos = ["%.1f %.1f" % (f[0], f[1]) for f in frames]
    gnd = ["%.1f %.1f" % (f[2], f[3]) for f in frames]
    shs = ["%.2f %.2f" % (f[4], f[4]) for f in frames]
    return ('<g>%s<g>%s%s</g></g><g>%s%s</g>'
            % (linear("translate", gnd), linear("scale", shs), shadow, linear("translate", pos), sprite))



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
        cat = cat_markup([(gx + 0.5, gy + 0.5, height(c)) for gx, gy, c, _ in hops], iso, load_atlas())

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
