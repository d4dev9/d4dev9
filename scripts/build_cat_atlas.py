#!/usr/bin/env python3
"""Renderiza el gato 3D (three.js, camara isometrica) y arma el atlas de sprites.

Requisitos (solo para regenerar el atlas): npm i three@0.160.0, playwright con chromium, Pillow.
Uso: python tools/build_cat_atlas.py     -> escribe scripts/cat_atlas.webp y scripts/cat_atlas.json
"""
import base64
import http.server
import io
import json
import os
import socketserver
import sys
import threading

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catpose as cp  # noqa: E402

OUT = os.path.join(HERE, "..", "scripts")
BINS = 8
RENDER = 320          # px de render (se reduce a la mitad)
PPU = 130             # px de render por unidad de modelo
DPR = 1.5             # densidad del sprite final respecto al SVG
COLS = 16


def serve(directory, port):
    os.chdir(directory)

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    socketserver.TCPServer.allow_reuse_address = True
    srv = socketserver.TCPServer(("127.0.0.1", port), Quiet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    page_dir = os.environ.get("CAT_PAGE_DIR", HERE)
    srv = serve(page_dir, 8765)
    clips = [("idle", [cp.idle_pose()]),
             ("walk", [cp.walk_pose(j) for j in range(cp.WALK_FRAMES)]),
             ("jump", cp.jump_poses())]
    frames, manifest, base = [], {}, 0
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader",
                                          "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        page = browser.new_page()
        page.goto("http://127.0.0.1:8765/cat.html?w=%d&h=%d&ppu=%d" % (RENDER, RENDER, PPU))
        page.wait_for_function("window.ready===true", timeout=30000)
        anchor = page.evaluate("window.anchorPx")
        for name, poses in clips:
            manifest[name] = {"base": base, "count": len(poses)}
            for pose in poses:
                for k in range(BINS):
                    url = page.evaluate("([p,y])=>window.renderPose(p,y)", [pose, k * 360.0 / BINS])
                    im = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1]))).convert("RGBA")
                    half = im.convert("RGBa").resize((RENDER // 2, RENDER // 2), Image.LANCZOS).convert("RGBA")
                    frames.append(half)
            base += len(poses) * BINS
        browser.close()
    srv.shutdown()

    box = None
    for im in frames:
        b = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
        if b:
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    pad = 2
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(RENDER // 2, box[2] + pad), min(RENDER // 2, box[3] + pad))
    fw, fh = box[2] - box[0], box[3] - box[1]
    rows = (len(frames) + COLS - 1) // COLS
    atlas = Image.new("RGBA", (fw * COLS, fh * rows), (0, 0, 0, 0))
    for i, im in enumerate(frames):
        atlas.paste(im.crop(box), ((i % COLS) * fw, (i // COLS) * fh))
    os.makedirs(OUT, exist_ok=True)
    atlas.save(os.path.join(OUT, "cat_atlas.webp"), "WEBP", quality=82, alpha_quality=90, method=6)
    meta = {"dpr": DPR, "fw": fw, "fh": fh, "cols": COLS, "bins": BINS,
            "anchor": [anchor[0] / 2 - box[0], anchor[1] / 2 - box[1]], "clips": manifest}
    with open(os.path.join(OUT, "cat_atlas.json"), "w") as fh_:
        json.dump(meta, fh_, indent=1)
    print("frames", len(frames), "cell", fw, fh, "atlas", atlas.size,
          "bytes", os.path.getsize(os.path.join(OUT, "cat_atlas.webp")))


if __name__ == "__main__":
    main()
