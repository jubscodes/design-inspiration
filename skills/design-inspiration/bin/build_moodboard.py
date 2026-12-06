#!/usr/bin/env python3
"""Build a self-contained HTML moodboard from a manifest JSON.

Usage: build_moodboard.py manifest.json [-o moodboard.html] [--max-width 1200]

Images (URLs or local paths) are downloaded, downscaled with macOS `sips`
when available, and embedded as data: URIs. The output has no external
dependencies and renders offline.
"""
import argparse
import base64
import html
import http.client
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor

UA = "design-inspiration-moodboard/1.0"


def fetch_bytes(src, base_dir):
    if src.startswith(("http://", "https://")):
        # Prefer curl: urllib reads get cut short behind the sandbox proxy.
        if shutil.which("curl"):
            r = subprocess.run(["curl", "-sSfL", "--retry", "2", "-m", "60",
                                "-A", UA, "-w", "\n%{content_type}", src],
                               capture_output=True)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.decode(errors="replace").strip())
            body, _, ctype = r.stdout.rpartition(b"\n")
            return body, ctype.decode().split(";")[0].strip() or "image/jpeg"
        req = urllib.request.Request(src, headers={"User-Agent": UA})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read(), r.headers.get_content_type()
            except http.client.IncompleteRead:
                if attempt == 2:
                    raise
    path = src if os.path.isabs(src) else os.path.join(base_dir, src)
    with open(os.path.expanduser(path), "rb") as f:
        return f.read(), mimetypes.guess_type(path)[0] or "image/jpeg"


def downscale(data, mime, max_width):
    """Resize to max_width JPEG via sips; return original on any failure."""
    if not shutil.which("sips") or mime in ("image/gif", "image/svg+xml"):
        return data, mime
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in")
        out = os.path.join(d, "out.jpg")
        with open(src, "wb") as f:
            f.write(data)
        try:
            w = subprocess.run(["sips", "-g", "pixelWidth", src],
                               capture_output=True, text=True, check=True)
            width = int(w.stdout.strip().split()[-1])
            cmd = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "78"]
            if width > max_width:
                cmd += ["--resampleWidth", str(max_width)]
            subprocess.run(cmd + [src, "--out", out],
                           capture_output=True, check=True)
            with open(out, "rb") as f:
                small = f.read()
            return (small, "image/jpeg") if len(small) < len(data) else (data, mime)
        except (subprocess.CalledProcessError, ValueError, IndexError):
            return data, mime


def embed(item, base_dir, max_width):
    src = item.get("image")
    if not src:
        return None
    try:
        data, mime = fetch_bytes(src, base_dir)
        data, mime = downscale(data, mime or "image/jpeg", max_width)
        return f"data:{mime};base64,{base64.b64encode(data).decode()}"
    except Exception as e:  # keep building; report what failed
        print(f"warn: could not embed {src}: {e}", file=sys.stderr)
        return None


def embed_video(item, base_dir):
    """Embed an mp4/webm as-is (shrink beforehand with ffmpeg if large)."""
    src = item.get("video")
    if not src:
        return None
    try:
        data, mime = fetch_bytes(src, base_dir)
        if not (mime or "").startswith("video/"):
            mime = "video/webm" if src.endswith(".webm") else "video/mp4"
        if len(data) > 3_000_000:
            print(f"warn: {src} is {len(data)/1e6:.1f} MB; consider shrinking with ffmpeg", file=sys.stderr)
        return f"data:{mime};base64,{base64.b64encode(data).decode()}"
    except Exception as e:
        print(f"warn: could not embed video {src}: {e}", file=sys.stderr)
        return None


def esc(s):
    return html.escape(str(s or ""), quote=True)


def card(item, data_uri, video_uri=None):
    meta = " · ".join(esc(x) for x in (item.get("author"), item.get("source")) if x)
    links = []
    if item.get("url"):
        links.append(f'<a href="{esc(item["url"])}" target="_blank" rel="noopener">Source</a>')
    orig = item.get("original") or item.get("live")
    if orig:
        links.append(f'<a href="{esc(orig)}" target="_blank" rel="noopener">Original</a>')
    tags = "".join(f"<li>{esc(t)}</li>" for t in item.get("tags", []))
    if video_uri:
        poster = f' poster="{data_uri}"' if data_uri else ""
        img = (f'<button class="shot" data-full aria-label="Enlarge {esc(item.get("title"))}">'
               f'<video src="{video_uri}"{poster} autoplay muted loop playsinline preload="auto"></video></button>')
    elif data_uri:
        img = (f'<button class="shot" data-full aria-label="Enlarge {esc(item.get("title"))}">'
               f'<img src="{data_uri}" alt="{esc(item.get("title"))}" loading="lazy"></button>')
    else:
        img = '<div class="shot missing">Image unavailable</div>'
    return f"""<figure class="card">{img}<figcaption>
  {f'<h3>{esc(item.get("title"))}</h3>' if item.get("title") else ''}
  {f'<p class="meta">{meta}</p>' if meta else ''}
  {f'<p class="why">{esc(item.get("why"))}</p>' if item.get("why") else ''}
  {f'<ul class="tags">{tags}</ul>' if tags else ''}
  {f'<p class="links">{" ".join(links)}</p>' if links else ''}
</figcaption></figure>"""


CSS = """
:root{--bg:#f6f4f0;--fg:#1c1a17;--muted:#6b665e;--line:#e2ddd4;--card:#fff;--chip:#efebe4}
@media (prefers-color-scheme:dark){:root{--bg:#141311;--fg:#ece8e1;--muted:#9a948a;--line:#2b2925;--card:#1c1b18;--chip:#26241f}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Helvetica Neue",Helvetica,Arial,sans-serif}
.wrap{max-width:1440px;margin:0 auto;padding:48px 24px 96px}
header{border-bottom:1px solid var(--line);padding-bottom:28px;margin-bottom:40px}
.eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 8px}
h1{font-size:clamp(32px,5vw,56px);line-height:1.05;letter-spacing:-.02em;margin:0 0 16px;font-weight:600}
.brief{max-width:68ch;font-size:17px;margin:0}
.assume{max-width:68ch;color:var(--muted);font-size:13px;margin:10px 0 0}
.recs{margin-top:28px;max-width:80ch;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 24px}
.recs h2{font-size:18px;margin:0 0 10px;font-weight:600}.recs ol{margin:0;padding-left:22px}.recs li{margin:6px 0}
.palette{display:flex;gap:8px;margin-top:22px;flex-wrap:wrap}
.sw{border:0;cursor:pointer;width:72px;height:72px;border-radius:10px;display:flex;align-items:flex-end;padding:6px;font:11px ui-monospace,Menlo,monospace;color:#fff;text-shadow:0 1px 2px rgba(0,0,0,.5)}
section{margin-bottom:56px}
section h2{font-size:22px;letter-spacing:-.01em;margin:0 0 4px;font-weight:600}
section .note{color:var(--muted);margin:0 0 20px;max-width:70ch}
.grid{columns:320px;column-gap:20px}
.card{break-inside:avoid;margin:0 0 20px;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden}
.shot{display:block;width:100%;padding:0;border:0;background:none;cursor:zoom-in}
.shot img,.shot video{display:block;width:100%;height:auto}
.missing{padding:40px;text-align:center;color:var(--muted);background:var(--chip);cursor:default}
figcaption{padding:14px 16px 16px}
figcaption h3{font-size:15px;margin:0;font-weight:600}
.meta{color:var(--muted);font-size:13px;margin:2px 0 0}
.why{margin:10px 0 0}
.tags{list-style:none;padding:0;margin:12px 0 0;display:flex;flex-wrap:wrap;gap:6px}
.tags li{background:var(--chip);border-radius:99px;padding:2px 10px;font-size:12px;color:var(--muted)}
.links{margin:12px 0 0;font-size:13px;display:flex;gap:14px}
.links a{color:var(--fg)}
footer{color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:20px}
#lb{position:fixed;inset:0;background:rgba(0,0,0,.88);display:none;align-items:center;justify-content:center;padding:24px;cursor:zoom-out;z-index:9}
#lb.on{display:flex}#lb img,#lb video{max-width:100%;max-height:100%;border-radius:6px}
@media (prefers-reduced-motion:reduce){.shot video{animation:none}}
@media (max-width:600px){.wrap{padding:28px 16px 64px}.grid{columns:1}}
@media print{#lb{display:none!important}.card{border-color:#ccc}}
"""

JS = """
const lb=document.getElementById('lb');
const close=()=>{lb.classList.remove('on');lb.innerHTML=''};
document.querySelectorAll('[data-full]').forEach(b=>b.addEventListener('click',()=>{const m=b.querySelector('img,video').cloneNode();if(m.tagName==='VIDEO'){m.muted=true;m.controls=true;m.autoplay=true;m.loop=true}lb.innerHTML='';lb.appendChild(m);lb.classList.add('on')}));
lb.addEventListener('click',e=>{if(e.target===lb)close()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')close()});
if(matchMedia('(prefers-reduced-motion: reduce)').matches)document.querySelectorAll('.shot video').forEach(v=>{v.removeAttribute('autoplay');v.pause()});
document.querySelectorAll('.sw').forEach(s=>s.addEventListener('click',()=>{try{navigator.clipboard.writeText(s.dataset.hex)}catch(e){}}));
"""


def build(manifest, base_dir, max_width):
    items = [it for g in manifest.get("groups", []) for it in g.get("items", [])]
    with ThreadPoolExecutor(max_workers=4) as pool:
        uris = list(pool.map(lambda it: embed(it, base_dir, max_width), items))
        vids = list(pool.map(lambda it: embed_video(it, base_dir), items))
    by_id = {id(it): u for it, u in zip(items, uris)}
    vid_by_id = {id(it): v for it, v in zip(items, vids)}

    sections = []
    for g in manifest.get("groups", []):
        cards = "\n".join(card(it, by_id[id(it)], vid_by_id[id(it)]) for it in g.get("items", []))
        sections.append(f"""<section><h2>{esc(g.get("name"))}</h2>
{f'<p class="note">{esc(g.get("note"))}</p>' if g.get("note") else ''}
<div class="grid">{cards}</div></section>""")

    swatches = "".join(
        f'<button class="sw" style="background:{esc(c)}" data-hex="{esc(c)}" title="Copy {esc(c)}">{esc(c)}</button>'
        for c in manifest.get("palette", []))
    sources = sorted({it.get("source") for it in items if it.get("source")})
    missing = sum(1 for u, v in zip(uris, vids) if u is None and v is None)
    rec = manifest.get("recommendations") or []
    # one block (dict) or several (list of dicts)
    recs = "".join(f'<div class="recs"><h2>{esc(r.get("title", "What this means"))}</h2><ol>'
                   + "".join(f"<li>{esc(x)}</li>" for x in r.get("items", [])) + "</ol></div>"
                   for r in (rec if isinstance(rec, list) else [rec]) if r)

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(manifest.get("title", "Moodboard"))}</title><style>{CSS}</style></head>
<body><div class="wrap"><header>
<p class="eyebrow">Moodboard{f' · {esc(manifest.get("date"))}' if manifest.get("date") else ''} · {len(items)} references</p>
<h1>{esc(manifest.get("title", "Moodboard"))}</h1>
{f'<p class="brief">{esc(manifest.get("brief"))}</p>' if manifest.get("brief") else ''}
{f'<p class="assume">Assumptions: {esc(manifest.get("assumptions"))}</p>' if manifest.get("assumptions") else ''}
{f'<div class="palette">{swatches}</div>' if swatches else ''}
{recs}
</header>
{"".join(sections)}
<footer>Sources: {esc(", ".join(sources)) or "various"}. References are collected for inspiration and belong to their authors.</footer>
</div><div id="lb" role="dialog" aria-label="Enlarged view"></div><script>{JS}</script></body></html>"""
    return page, len(items), missing


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("manifest")
    ap.add_argument("-o", "--out", default="moodboard.html")
    ap.add_argument("--max-width", type=int, default=1200)
    a = ap.parse_args()
    with open(a.manifest) as f:
        manifest = json.load(f)
    page, n, missing = build(manifest, os.path.dirname(os.path.abspath(a.manifest)), a.max_width)
    with open(a.out, "w") as f:
        f.write(page)
    size = os.path.getsize(a.out) / 1e6
    print(f"wrote {a.out} — {n} references, {missing} images missing, {size:.1f} MB")
    return 1 if n and missing == n else 0


if __name__ == "__main__":
    sys.exit(main())
