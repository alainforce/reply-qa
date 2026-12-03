#!/usr/bin/env python3
"""Generate the original animated SVG clip cards from clips/manifest.json.

Each answer clip becomes a 1280x720 animated card (title, bullets revealed one
by one, progress bar). LOOP_00 becomes an infinite "Kalkan tarıyor…" waiting
loop. The script also writes `duration_s` (estimated narration time) back into
the manifest so the player and the browser TTS stay in sync.

Usage:  python3 tools/make_clips.py
"""

from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "clips"
MANIFEST = CLIPS / "manifest.json"

W, H = 1280, 720
FONT = "'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
SHIELD = "M0,-52 L44,-36 L44,4 C44,34 24,54 0,64 C-24,54 -44,34 -44,4 L-44,-36 Z"

COLORS = {
    "sahte-eposta": "#e4572e",
    "supheli-link": "#f3a712",
    "sahte-giris": "#a23b72",
    "smishing": "#2e86ab",
    "vishing": "#3c896d",
    "mfa-kod": "#7b5ea7",
    "ceo-fatura": "#c03221",
    "qr-oltalama": "#00897b",
    "ek-dosya": "#8d6e63",
    "tiklama-sonrasi": "#d1495b",
    "bildirim": "#1b998b",
    "fallback": "#607d8b",
    "loop": "#2979ff",
}


def duration_for(transcript: str) -> float:
    """~2.3 spoken words per second in Turkish TTS, plus lead-in/out."""
    words = len(transcript.split())
    return round(words / 2.3 + 1.5, 1)


def answer_card(clip: dict, duration: float) -> str:
    color = COLORS.get(clip["category"], "#2979ff")
    bullets = clip["bullets"]
    reveal_span = max(duration - 3.0, 3.0)
    step = reveal_span / max(len(bullets), 1)
    bullet_svg = []
    for i, text in enumerate(bullets):
        y = 300 + i * 72
        delay = round(1.2 + i * step, 2)
        bullet_svg.append(
            f'<g class="b" style="animation-delay:{delay}s">'
            f'<circle cx="118" cy="{y - 11}" r="9" fill="{color}"/>'
            f'<text x="146" y="{y}" class="bt">{escape(text)}</text></g>'
        )
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{escape(clip['title'])}">
<title>{escape(clip['title'])}</title>
<style>
  text {{ font-family: {FONT}; fill: #f5f7fa; }}
  .t {{ font-size: 52px; font-weight: 700; opacity: 0; animation: up .7s ease-out .2s forwards; }}
  .bt {{ font-size: 34px; }}
  .b {{ opacity: 0; animation: up .6s ease-out forwards; }}
  .meta {{ font-size: 22px; fill: #b0bec5; letter-spacing: 2px; }}
  .badge {{ font-size: 20px; font-weight: 700; fill: #10151c; }}
  .bar {{ transform-box: fill-box; transform-origin: left center; transform: scaleX(0); animation: grow {duration}s linear forwards; }}
  .sh {{ transform-box: fill-box; transform-origin: center; animation: pulse 2.4s ease-in-out infinite; }}
  @keyframes up {{ from {{ opacity: 0; transform: translateY(18px); }} to {{ opacity: 1; transform: translateY(0); }} }}
  @keyframes grow {{ to {{ transform: scaleX(1); }} }}
  @keyframes pulse {{ 0%,100% {{ transform: scale(1); }} 50% {{ transform: scale(1.06); }} }}
</style>
<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#10151c"/><stop offset="1" stop-color="#1c2633"/></linearGradient></defs>
<rect width="{W}" height="{H}" fill="url(#bg)"/>
<rect x="0" y="0" width="12" height="{H}" fill="{color}"/>
<g transform="translate(1150,120)"><path class="sh" d="{SHIELD}" fill="none" stroke="{color}" stroke-width="7"/><path d="M-18,4 L-4,18 L22,-14" fill="none" stroke="{color}" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/></g>
<text x="96" y="86" class="meta">PHISHING KALKANI · KISA KLİP</text>
<rect x="96" y="108" rx="14" width="{24 + 12 * len(clip['category'])}" height="34" fill="{color}"/>
<text x="110" y="132" class="badge">{escape(clip['category'])}</text>
<text x="96" y="218" class="t">{escape(clip['title'])}</text>
{''.join(bullet_svg)}
<rect x="96" y="668" width="1088" height="8" rx="4" fill="#2b3646"/>
<rect class="bar" x="96" y="668" width="1088" height="8" rx="4" fill="{color}"/>
<text x="1184" y="650" class="meta" text-anchor="end">{escape(clip['clip_id'])} · {duration:.0f} sn</text>
</svg>
"""


def loop_card(clip: dict) -> str:
    color = COLORS["loop"]
    tips = clip["bullets"]
    n = len(tips)
    cycle = 3.0 * n
    tip_svg = []
    for i, tip in enumerate(tips):
        tip_svg.append(
            f'<text x="640" y="600" text-anchor="middle" class="tip" style="animation-delay:{i * 3.0}s">{escape(tip)}</text>'
        )
    # each tip is visible for 1/n of the cycle
    vis = 100.0 / n
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{escape(clip['title'])}">
<title>{escape(clip['title'])}</title>
<style>
  text {{ font-family: {FONT}; fill: #f5f7fa; }}
  .h {{ font-size: 44px; font-weight: 700; }}
  .tip {{ font-size: 32px; fill: #cfd8dc; opacity: 0; animation: tip {cycle}s linear infinite; }}
  .ring {{ transform-box: fill-box; transform-origin: center; animation: spin 6s linear infinite; }}
  .sh {{ transform-box: fill-box; transform-origin: center; animation: pulse 1.8s ease-in-out infinite; }}
  .scan {{ animation: scan 2.2s ease-in-out infinite alternate; }}
  .d {{ animation: blink 1.2s infinite; }}
  .d2 {{ animation-delay: .2s; }} .d3 {{ animation-delay: .4s; }}
  @keyframes spin {{ to {{ transform: rotate(360deg); }} }}
  @keyframes pulse {{ 0%,100% {{ transform: scale(1); opacity: .9; }} 50% {{ transform: scale(1.08); opacity: 1; }} }}
  @keyframes scan {{ from {{ transform: translateY(-70px); }} to {{ transform: translateY(70px); }} }}
  @keyframes blink {{ 0%,100% {{ opacity: .2; }} 50% {{ opacity: 1; }} }}
  @keyframes tip {{ 0% {{ opacity: 0; }} 3% {{ opacity: 1; }} {vis - 3:.1f}% {{ opacity: 1; }} {vis:.1f}% {{ opacity: 0; }} 100% {{ opacity: 0; }} }}
</style>
<defs><radialGradient id="bg" cx=".5" cy=".45" r=".7"><stop offset="0" stop-color="#16243a"/><stop offset="1" stop-color="#0b1018"/></radialGradient>
<clipPath id="env"><rect x="-120" y="-80" width="240" height="160" rx="12"/></clipPath></defs>
<rect width="{W}" height="{H}" fill="url(#bg)"/>
<g transform="translate(640,300)">
  <circle class="ring" r="190" fill="none" stroke="{color}" stroke-width="4" stroke-dasharray="18 22" opacity=".7"/>
  <circle r="150" fill="none" stroke="#2b3646" stroke-width="2"/>
  <g transform="translate(-150,0)">
    <rect x="-120" y="-80" width="240" height="160" rx="12" fill="#1c2633" stroke="#90a4ae" stroke-width="4"/>
    <path d="M-120,-80 L0,10 L120,-80" fill="none" stroke="#90a4ae" stroke-width="4"/>
    <g clip-path="url(#env)"><rect class="scan" x="-120" y="-4" width="240" height="8" fill="{color}" opacity=".8"/></g>
  </g>
  <g transform="translate(130,0) scale(1.6)"><path class="sh" d="{SHIELD}" fill="#0f1a2b" stroke="{color}" stroke-width="5"/>
  <path d="M-16,4 L-4,16 L20,-12" fill="none" stroke="{color}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/></g>
</g>
<text x="610" y="90" text-anchor="middle" class="h">Kalkan tarıyor</text>
<g class="h"><text x="790" y="90" class="d">.</text><text x="806" y="90" class="d d2">.</text><text x="822" y="90" class="d d3">.</text></g>
{''.join(tip_svg)}
<text x="1184" y="690" text-anchor="end" style="font-size:20px;fill:#78909c">LOOP_00 · bekleme döngüsü</text>
</svg>
"""


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for clip in manifest["clips"]:
        if clip["category"] == "loop":
            svg = loop_card(clip)
            clip["duration_s"] = 9.0
            clip["loop"] = True
        else:
            dur = duration_for(clip["transcript"])
            clip["duration_s"] = dur
            svg = answer_card(clip, dur)
        (CLIPS / clip["file"]).write_text(svg, encoding="utf-8")
        print(f"wrote clips/{clip['file']:<16} {clip['duration_s']:>5}s")
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("updated clips/manifest.json")


if __name__ == "__main__":
    main()
