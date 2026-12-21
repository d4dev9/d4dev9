"""Regenera assets/languages.svg y assets/stats.svg con datos reales de GitHub.

Variables de entorno:
  STATS_TOKEN  Personal Access Token (secreto del repo). Necesario para repos privados
               y para contar commits, PRs e issues de forma fiable.
  MOCK_FILE    (opcional) JSON con datos de prueba; evita llamar a la API.
"""
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
API = "https://api.github.com"
COLORS = {
    "TypeScript": "#3178C6", "JavaScript": "#F7DF1E", "Java": "#ED8B00", "Python": "#3776AB",
    "CSS": "#1572B6", "HTML": "#E34F26", "C#": "#239120", "Vue": "#41B883", "Markdown": "#8b9a8f",
    "Shell": "#89e051", "Dockerfile": "#384d54", "PLpgSQL": "#336791", "SCSS": "#c6538c",
}
DEFAULT_COLOR = "#7d8b80"


def headers(token):
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def paged(url, token, params=None):
    items, page = [], 1
    while True:
        r = requests.get(url, headers=headers(token), params={**(params or {}), "per_page": 100, "page": page}, timeout=30)
        r.raise_for_status()
        data = r.json()
        batch = data["items"] if isinstance(data, dict) and "items" in data else data
        items += batch
        if len(batch) < 100:
            return items
        page += 1


def fetch_live(cfg, token):
    user = cfg["user"]
    if token and cfg.get("include_private"):
        repos = paged(f"{API}/user/repos", token, {"affiliation": "owner", "visibility": "all"})
    else:
        repos = paged(f"{API}/users/{user}/repos", token, {"type": "owner"})
    excluded = set(cfg.get("exclude_repos") or [])
    repos = [r for r in repos if r["name"] not in excluded
             and not (cfg.get("exclude_forks", True) and r.get("fork"))]
    lang_bytes = {}
    for r in repos:
        data = requests.get(f"{API}/repos/{r['owner']['login']}/{r['name']}/languages",
                            headers=headers(token), timeout=30)
        if data.ok:
            for lang, b in data.json().items():
                lang_bytes[lang] = lang_bytes.get(lang, 0) + b
    since = (datetime.now(timezone.utc) - timedelta(days=365)).strftime("%Y-%m-%d")

    def count(q):
        r = requests.get(f"{API}/search/{q[0]}", headers=headers(token),
                         params={"q": q[1]}, timeout=30)
        return r.json().get("total_count", 0) if r.ok else 0

    stats = {
        "Commits": count(("commits", f"author:{user} committer-date:>={since}")),
        "PRs": count(("issues", f"author:{user} type:pr created:>={since}")),
        "Issues": count(("issues", f"author:{user} type:issue created:>={since}")),
        "Stars": sum(r.get("stargazers_count", 0) for r in repos),
        "Repos": len(repos),
    }
    return lang_bytes, stats


def load_mock(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    return d["languages"], d["stats"]


def languages_svg(cfg, lang_bytes):
    total = sum(lang_bytes.values()) or 1
    ranked = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    top_n = cfg.get("top_languages", 5)
    top = ranked[:top_n]
    rest = sum(v for _, v in ranked[top_n:])
    items = [(n, v * 100 / total) for n, v in top]
    if rest:
        items.append(("Other", rest * 100 / total))
    # porcentajes enteros que sumen 100
    pct = [round(p) for _, p in items]
    diff = 100 - sum(pct)
    if pct:
        pct[0] += diff
    rows = [(n, p, COLORS.get(n, DEFAULT_COLOR)) for (n, _), p in zip(items, pct)]
    squares = []
    for _, p, c in rows:
        squares += [c] * p
    W, H = 760, 400
    CELL, GAP, GX, GY = 22, 5, 28, 72
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Lenguajes por repositorio">',
         f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="#07110a" stroke="#16261b"/>',
         f'<text x="28" y="40" font-family="{MONO}" font-size="15" font-weight="700" fill="#e6f1e8">Languages</text>',
         f'<text x="130" y="40" font-family="{MONO}" font-size="12" fill="#7d8b80">by repository</text>']
    for i, color in enumerate(squares[:100]):
        r, c = divmod(i, 10)
        o.append(f'<rect x="{GX + c*(CELL+GAP)}" y="{GY + r*(CELL+GAP)}" width="{CELL}" height="{CELL}" rx="4" fill="{color}"/>')
    lx, ly = 400, 88
    bar_w = W - 28 - lx - 24
    for i, (n, p, c) in enumerate(rows):
        y = ly + i * 40
        o.append(f'<rect x="{lx}" y="{y}" width="12" height="12" rx="3" fill="{c}"/>')
        o.append(f'<text x="{lx+24}" y="{y+11}" font-family="{MONO}" font-size="14" fill="#e6f1e8">{escape(n)}</text>')
        o.append(f'<text x="{W-28}" y="{y+11}" text-anchor="end" font-family="{MONO}" font-size="14" fill="#3fb950">{p}%</text>')
        o.append(f'<rect x="{lx+24}" y="{y+18}" width="{bar_w}" height="3" rx="1.5" fill="#16261b"/>')
        o.append(f'<rect x="{lx+24}" y="{y+18}" width="{bar_w*p/100:.1f}" height="3" rx="1.5" fill="{c}"/>')
    o.append(f'<text x="28" y="{GY + 10*(CELL+GAP) + 22}" font-family="{MONO}" font-size="11" fill="#7d8b80">1 square = 1%</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def stats_svg(stats):
    W, H = 760, 260
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="Estadísticas de los últimos 12 meses">',
         f'<rect x="0.5" y="0.5" width="{W-1}" height="{H-1}" rx="12" fill="#07110a" stroke="#16261b"/>',
         f'<text x="28" y="40" font-family="{MONO}" font-size="15" font-weight="700" fill="#e6f1e8">Stats</text>',
         f'<text x="88" y="40" font-family="{MONO}" font-size="12" fill="#7d8b80">last 12 months</text>']
    base_y = 200
    col_w = (W - 56) / len(stats)
    for i, (name, v) in enumerate(stats.items()):
        cx = 28 + col_w * i + col_w / 2
        n = 0 if v == 0 else max(1, round(math.log10(v + 1) * 4))
        cell, gap = 12, 4
        for k in range(n):
            row, col = divmod(k, 3)
            x = cx - (3 * (cell + gap) - gap) / 2 + col * (cell + gap)
            y = base_y - (row + 1) * (cell + gap)
            o.append(f'<rect x="{x:.1f}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="#26a641"/>')
        o.append(f'<text x="{cx}" y="{base_y - 4*16 - 16}" text-anchor="middle" font-family="{MONO}" font-size="14" font-weight="700" fill="#e6f1e8">{v:,}</text>')
        o.append(f'<text x="{cx}" y="{base_y + 24}" text-anchor="middle" font-family="{MONO}" font-size="12" fill="#9fb5a5">{name}</text>')
    o.append(f'<text x="{W/2}" y="{base_y + 42}" text-anchor="middle" font-family="{MONO}" font-size="10" fill="#7d8b80">log scale</text>')
    o.append("</svg>")
    return "\n".join(o) + "\n"


def main():
    cfg = yaml.safe_load((ROOT / "config.yml").read_text(encoding="utf-8"))
    token = os.environ.get("STATS_TOKEN") or os.environ.get("GITHUB_TOKEN")
    mock = os.environ.get("MOCK_FILE")
    if mock:
        lang_bytes, stats = load_mock(mock)
    else:
        lang_bytes, stats = fetch_live(cfg, token)
    if not lang_bytes:
        sys.exit("No se encontraron lenguajes: revisa el usuario y el token")
    (ROOT / "assets" / "languages.svg").write_text(languages_svg(cfg, lang_bytes), encoding="utf-8")
    (ROOT / "assets" / "stats.svg").write_text(stats_svg(stats), encoding="utf-8")
    print("Tarjetas actualizadas:", stats)


if __name__ == "__main__":
    main()
