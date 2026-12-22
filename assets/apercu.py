"""Génère assets/apercu.png : l'image d'aperçu (1200 × 630) des partages sur les réseaux sociaux.

Les trois mini-graphiques reprennent les vraies séries de site/data.json ; l'objectif est
en pointillés. Aucun chiffre de série n'est écrit sur l'image (il vieillirait) : seuls les
objectifs de l'accord, qui ne changent pas, sont indiqués.

Usage (nécessite Playwright et Chrome) :
    python assets/apercu.py [--data site/data.json] [--chrome /usr/bin/google-chrome]
    python assets/apercu.py --lang nl        # écrit assets/apercu-nl.png (version néerlandaise)
"""
from __future__ import annotations

import argparse
import html
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
W, H = 1200, 630

# (id de l'indicateur, titre, objectif en toutes lettres, valeur de l'objectif), par langue
TUILES = {
    "fr": [
        ("emploi", "Taux d'emploi", "Objectif : 80 % en 2029", 80),
        ("deficit", "Solde public", "Objectif : −3 % en 2030", -3),
        ("routes", "Morts sur les routes", "Objectif : 323 décès en 2030", 323),
    ],
    "nl": [
        ("emploi", "Werkgelegenheidsgraad", "Doelstelling: 80 % in 2029", 80),
        ("deficit", "Overheidssaldo", "Doelstelling: −3 % in 2030", -3),
        ("routes", "Verkeersdoden", "Doelstelling: 323 doden in 2030", 323),
    ],
}
TEXTES = {
    "fr": ("L'accord Arizona<br>à l'épreuve des chiffres",
           "Les objectifs chiffrés de l'accord de coalition fédéral, comparés aux statistiques officielles. Sans verdict."),
    "nl": ("Het Arizona-akkoord<br>getoetst aan de cijfers",
           "De cijfermatige doelstellingen van het federale regeerakkoord, vergeleken met officiële statistieken. Zonder oordeel."),
}

# Palette du site, version sombre (la même que dans style.css)
PAGE, SURFACE, INK, INK2, GRID = "#0b0b0b", "#191919", "#efefef", "#9c9c9c", "#303030"
ACCENT, DECO, DECO2 = "#338ced", "#9887ef", "#e86aa6"


def sparkline(series: dict, cible: float, largeur: int = 304, hauteur: int = 70) -> str:
    pts = sorted((int(y), v) for y, v in series.items())
    lo = min(min(v for _, v in pts), cible)
    hi = max(max(v for _, v in pts), cible)
    marge = (hi - lo) * 0.10
    lo, hi = lo - marge, hi + marge
    pad = 8
    x0, x1 = pts[0][0], pts[-1][0]

    def X(y):
        return pad + (largeur - 2 * pad) * (y - x0) / (x1 - x0)

    def Y(v):
        return pad + (hauteur - 2 * pad) * (hi - v) / (hi - lo)

    ligne = " ".join(f"{'M' if i == 0 else 'L'}{X(y):.1f},{Y(v):.1f}" for i, (y, v) in enumerate(pts))
    ex, ey = X(pts[-1][0]), Y(pts[-1][1])
    yc = Y(cible)
    return (
        f'<svg width="{largeur}" height="{hauteur}" viewBox="0 0 {largeur} {hauteur}" aria-hidden="true">'
        f'<line x1="0" x2="{largeur}" y1="{yc:.1f}" y2="{yc:.1f}" stroke="{INK2}" stroke-width="2" stroke-dasharray="7 6"/>'
        f'<path d="{ligne}" fill="none" stroke="{ACCENT}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="7" fill="{ACCENT}" stroke="{SURFACE}" stroke-width="3"/>'
        "</svg>"
    )


def page_html(data: dict, lang: str = "fr") -> str:
    tuiles = ""
    titre_page, sous_titre = TEXTES[lang]
    for cle, titre, objectif, cible in TUILES[lang]:
        tuiles += (
            '<div class="tuile">'
            f'<div class="t">{html.escape(titre)}</div>'
            f'<div class="o">{html.escape(objectif)}</div>'
            f'{sparkline(data["indicateurs"][cle]["series"], cible)}'
            "</div>"
        )
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0}}
body{{width:{W}px;height:{H}px;overflow:hidden;background:{PAGE};color:{INK};
  font:400 30px/1.3 Inter,system-ui,sans-serif;position:relative;
  background-image:
    radial-gradient(55% 90% at 0% 0%, rgba(51,140,237,.30), transparent 70%),
    radial-gradient(50% 90% at 100% 0%, rgba(152,135,239,.24), transparent 70%),
    radial-gradient(45% 70% at 80% 100%, rgba(232,106,166,.16), transparent 70%)}}
.haut{{position:absolute;left:64px;right:64px;top:44px;display:flex;align-items:center;justify-content:space-between}}
.marque{{display:flex;align-items:center;gap:14px;font-weight:700;font-size:32px;letter-spacing:-.01em}}
.url{{color:{INK2};font-size:24px;font-weight:500}}
h1{{position:absolute;left:64px;top:106px;width:1060px;font-size:76px;line-height:1.05;font-weight:800;letter-spacing:-.025em}}
.ss{{position:absolute;left:64px;top:282px;width:900px;color:#b4b4b4;font-size:30px;line-height:1.35}}
.tuiles{{position:absolute;left:64px;right:64px;bottom:36px;display:flex;gap:20px}}
.tuile{{position:relative;flex:1;height:188px;padding:20px 20px 0;background:{SURFACE};border:1px solid {GRID};border-radius:16px}}
.tuile::before{{content:"";position:absolute;top:-1px;left:-1px;right:-1px;height:5px;border-radius:16px 16px 0 0;
  background:linear-gradient(90deg,{ACCENT},{DECO} 60%,{DECO2})}}
.t{{font-size:26px;font-weight:650;line-height:1.2}}
.o{{margin:2px 0 10px;color:{INK2};font-size:20px}}
svg{{display:block}}
</style><body>
<div class="haut">
  <div class="marque">
    <svg width="46" height="46" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#efefef"/>
      <rect x="6" y="17" width="5" height="9" rx="1.5" fill="{DECO2}"/><rect x="13.5" y="11" width="5" height="15" rx="1.5" fill="{DECO}"/>
      <rect x="21" y="6" width="5" height="20" rx="1.5" fill="{ACCENT}"/></svg>
    GovMonitor
  </div>
  <div class="url">govmonitor.netlify.app</div>
</div>
<h1>{titre_page}</h1>
<p class="ss">{html.escape(sous_titre)}</p>
<div class="tuiles">{tuiles}</div>
</body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=str(ROOT / "site" / "data.json"))
    ap.add_argument("--chrome", default="/usr/bin/google-chrome")
    ap.add_argument("--lang", default="fr", choices=sorted(TEXTES), help="langue de l'image (défaut : fr)")
    ap.add_argument("--out", help="fichier PNG (défaut : assets/apercu.png, ou assets/apercu-nl.png)")
    args = ap.parse_args()
    if not args.out:
        args.out = str(ROOT / "assets" / ("apercu.png" if args.lang == "fr" else f"apercu-{args.lang}.png"))

    from playwright.sync_api import sync_playwright

    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "apercu.html"
        src.write_text(page_html(data, args.lang), encoding="utf-8")
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=args.chrome, args=["--no-sandbox"])
            pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
            pg.goto(src.as_uri())
            pg.wait_for_timeout(300)
            pg.screenshot(path=args.out, clip={"x": 0, "y": 0, "width": W, "height": H})
            b.close()
    print("écrit :", args.out)


if __name__ == "__main__":
    main()
