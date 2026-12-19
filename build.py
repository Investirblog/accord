#!/usr/bin/env python3
"""Génère la page « L'accord de gouvernement en chiffres ».

Principe : récupérer les séries officielles (API Eurostat), les mettre en regard
des objectifs chiffrés de l'accord (config/objectifs.json) et écrire une page
HTML autonome dans site/ (aucune dépendance externe : bibliothèque standard).

Ordre de repli si l'API est injoignable : dernier jeu valide (data/cache.json),
puis valeurs initiales (data/seed.json). L'origine de chaque série est affichée.

Usage :
    python3 build.py                  # build normal
    python3 build.py --offline        # n'appelle pas l'API (cache, puis seed)
    python3 build.py --require-live   # code de sortie 2 si une série n'a pas pu
                                      # être récupérée en direct (pour la CI)
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
BROWSER = "https://ec.europa.eu/eurostat/databrowser/view/{jeu}/default/table?lang=fr"
UA = "accord-en-chiffres/1.0 (script de build)"
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]
MOINS = "\u2212"
NBSP = "\u00a0"
FLAGS = {"p": "provisoire", "b": "rupture de série", "e": "estimation"}


# --------------------------------------------------------------------------
# Lecture des données
# --------------------------------------------------------------------------

def load_json(path: Path, default=None):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def parse_jsonstat(obj: dict) -> dict:
    """Extrait {année: valeur}, drapeaux et date de mise à jour d'un JSON-stat Eurostat.

    On exige que toutes les dimensions sauf le temps soient de taille 1 : la
    requête doit isoler une seule série, sinon l'indexation à plat serait fausse.
    """
    ids, sizes = obj["id"], obj["size"]
    if not ids or ids[-1] != "time":
        raise ValueError("la dimension « time » doit être la dernière")
    for dim_id, size in zip(ids[:-1], sizes[:-1]):
        if size != 1:
            raise ValueError(f"dimension « {dim_id} » de taille {size} : filtre incomplet")

    index = obj["dimension"]["time"]["category"]["index"]
    if isinstance(index, dict):
        pos_to_label = {pos: label for label, pos in index.items()}
    else:
        pos_to_label = {pos: label for pos, label in enumerate(index)}

    values = obj.get("value", {})
    if isinstance(values, list):
        values = {str(i): v for i, v in enumerate(values) if v is not None}
    status = obj.get("status", {})
    if isinstance(status, list):
        status = {str(i): s for i, s in enumerate(status) if s}

    series, flags = {}, {}
    for pos, label in pos_to_label.items():
        raw = values.get(str(pos))
        if raw is None:
            continue
        year = int(str(label)[:4])
        series[year] = float(raw)
        flag = status.get(str(pos))
        if flag:
            flags[year] = flag
    if not series:
        raise ValueError("aucune valeur dans la réponse")
    updated = (obj.get("updated") or "")[:10] or None
    return {"series": series, "flags": flags, "maj": updated}


def fetch_live(source: dict, depuis: int, timeout: int = 30, retries: int = 3,
               opener=urllib.request.urlopen) -> dict:
    params = dict(source["params"])
    params.update({"format": "JSON", "lang": "EN", "sinceTimePeriod": str(depuis)})
    url = API + source["jeu"] + "?" + urllib.parse.urlencode(params)
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with opener(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            parsed = parse_jsonstat(payload)
            if len(parsed["series"]) < 3:
                raise ValueError("série trop courte")
            return parsed
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"échec après {retries} essais : {last_error}")


def resolve_data(indicateurs: list[dict], depuis: int, seed: dict, cache: dict,
                 today: dt.date, fetch=fetch_live, offline: bool = False):
    """Renvoie (données par indicateur, nouveau cache, liste des replis)."""
    out, new_cache, fallbacks = {}, {"indicateurs": {}}, []
    for ind in indicateurs:
        key = ind["id"]
        entry = None
        if not offline:
            try:
                live = fetch(ind["source"], depuis)
                entry = {
                    "series": {str(y): v for y, v in live["series"].items()},
                    "flags": {str(y): f for y, f in live["flags"].items()},
                    "maj": live["maj"],
                    "recupere": today.isoformat(),
                    "origine": "api",
                }
            except Exception as exc:  # noqa: BLE001 - on veut tout rattraper ici
                print(f"[avertissement] {key} : {exc}", file=sys.stderr)
        if entry is None:
            fallbacks.append(key)
            cached = (cache or {}).get("indicateurs", {}).get(key)
            if cached:
                entry = dict(cached, origine="cache")
            else:
                seeded = seed["indicateurs"][key]
                entry = dict(seeded, recupere=seed.get("recupere"), origine="seed")
        entry["series"] = {k: v for k, v in entry["series"].items() if int(k) >= depuis}
        entry["flags"] = {k: v for k, v in entry.get("flags", {}).items() if int(k) >= depuis}
        out[key] = entry
        if entry["origine"] == "api":
            new_cache["indicateurs"][key] = {k: entry[k] for k in ("series", "flags", "maj", "recupere")}
        elif (cache or {}).get("indicateurs", {}).get(key):
            new_cache["indicateurs"][key] = cache["indicateurs"][key]
    return out, new_cache, fallbacks


# --------------------------------------------------------------------------
# Mise en forme
# --------------------------------------------------------------------------

def esc(text) -> str:
    return html.escape(str(text), quote=True)


def num(x: float, dec: int = 1, signed: bool = False) -> str:
    x = round(x, dec)
    if x == 0:
        x = 0.0
    text = f"{abs(x):.{dec}f}".replace(".", ",")
    if x < 0:
        return MOINS + text
    return "+" + text if signed and x > 0 else text


def pct(x: float, dec: int = 1, signed: bool = False) -> str:
    return f"{num(x, dec, signed)}{NBSP}%"


def pts(x: float, dec: int = 1, signed: bool = False) -> str:
    return f"{num(x, dec, signed)}{NBSP}{'pt' if abs(round(x, dec)) < 2 else 'pts'}"


def date_fr(d: dt.date) -> str:
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def flag_text(flag: str) -> str:
    return ", ".join(FLAGS[c] for c in flag if c in FLAGS)


def parse_iso(text: str | None) -> dt.date | None:
    return dt.date.fromisoformat(text) if text else None


# --------------------------------------------------------------------------
# Calculs dérivés
# --------------------------------------------------------------------------

def derive(ind: dict, entry: dict) -> dict:
    series = {int(k): v for k, v in entry["series"].items()}
    last_year = max(series)
    last = series[last_year]
    depart = ind.get("depart")
    out = {"derniere_annee": last_year, "derniere_valeur": last}
    if depart in series:
        out["depart_valeur"] = series[depart]
        out["variation_depuis_depart"] = round(last - series[depart], 2)
        if last_year > depart:
            out["rythme_observe"] = round((last - series[depart]) / (last_year - depart), 2)
    obj = ind.get("objectif")
    if not obj:
        return out
    if obj["type"] == "seuil_min":
        ecart = round(obj["valeur"] - last, 2)  # > 0 : reste à parcourir
        restantes = obj["annee"] - last_year
        out.update(cible=obj["valeur"], ecart=ecart, annees_restantes=restantes)
        if ecart > 0 and restantes > 0:
            out["rythme_requis"] = round(ecart / restantes, 2)
    elif obj["type"] == "plafond_depart" and depart in series:
        out.update(cible=series[depart], ecart=round(last - series[depart], 2))
    return out


# --------------------------------------------------------------------------
# Rendu HTML
# --------------------------------------------------------------------------

def objective_label(ind: dict, derived: dict) -> str | None:
    obj = ind.get("objectif")
    if not obj:
        return None
    if obj["type"] == "seuil_min":
        return f"Objectif : {pct(obj['valeur'], 0)} en {obj['annee']}"
    return f"Niveau de {ind['depart']} : {pct(derived['cible'])}"


def render_chart_key(ind: dict) -> str:
    items = ['<span class="k k-dot"></span>Dernier chiffre']
    if ind.get("depart"):
        items.append(f'<span class="k k-ring"></span>Départ ({ind["depart"]})')
    obj = ind.get("objectif")
    if obj:
        name = "Objectif" if obj["type"] == "seuil_min" else f"Niveau de départ ({ind['depart']})"
        items.append(f'<span class="k k-dash"></span>{esc(name)}')
    return '<p class="key">' + " ".join(f"<span>{i}</span>" for i in items) + "</p>"


def render_stats(ind: dict, derived: dict) -> str:
    dec = ind["decimales"]
    obj = ind.get("objectif")
    cells = []
    if "depart_valeur" in derived:
        cells.append((f"Départ ({ind['depart']})", pct(derived["depart_valeur"], dec)))
    cells.append((f"Dernier chiffre ({derived['derniere_annee']})", pct(derived["derniere_valeur"], dec)))
    if obj and obj["type"] == "seuil_min":
        ecart = derived["ecart"]
        if ecart > 0:
            cells.append(("Reste à parcourir", pts(ecart, dec)))
        else:
            cells.append(("Objectif", f"atteint (+{num(abs(ecart), dec)}{NBSP}pt)"))
    elif obj and obj["type"] == "plafond_depart":
        cells.append(("Écart au niveau de départ", pts(derived["ecart"], dec, signed=True)))
    elif "variation_depuis_depart" in derived:
        cells.append((f"Variation depuis {ind['depart']}", pts(derived["variation_depuis_depart"], dec, signed=True)))
    body = "".join(f"<div><dt>{esc(k)}</dt><dd>{v}</dd></div>" for k, v in cells)
    return f'<dl class="stats">{body}</dl>'


def render_pace(ind: dict, derived: dict) -> str:
    obj = ind.get("objectif")
    if not obj or obj["type"] != "seuil_min":
        return ""
    parts = []
    if "rythme_requis" in derived:
        sign = "+" if obj["valeur"] >= derived["derniere_valeur"] else ""
        parts.append(
            f"Rythme requis à partir de {derived['derniere_annee']} : "
            f"<strong>{sign}{num(derived['rythme_requis'], 1)}{NBSP}pt/an</strong> "
            f"(moyenne linéaire jusqu'en {obj['annee']})"
        )
    if "rythme_observe" in derived:
        parts.append(
            f"Rythme observé depuis {ind['depart']} : "
            f"<strong>{num(derived['rythme_observe'], 1, signed=True)}{NBSP}pt/an</strong>"
        )
    return f'<p class="pace">{" · ".join(parts)}</p>' if parts else ""


def render_table(ind: dict, entry: dict) -> str:
    dec = ind["decimales"]
    rows = []
    for year in sorted(entry["series"], key=int):
        remark = flag_text(entry.get("flags", {}).get(year, ""))
        rows.append(f"<tr><th scope=\"row\">{year}</th><td>{pct(entry['series'][year], dec)}</td><td>{esc(remark)}</td></tr>")
    return (
        '<details class="table-view"><summary>Voir les données</summary>'
        '<div class="table-scroll"><table><thead><tr><th>Année</th><th>Valeur</th><th>Remarque</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div></details>"
    )


def origin_note(entry: dict) -> str:
    origine = entry["origine"]
    maj = parse_iso(entry.get("maj"))
    maj_txt = f", jeu de données mis à jour par Eurostat le {date_fr(maj)}" if maj else ""
    if origine == "api":
        return f"récupéré automatiquement{maj_txt}"
    recupere = parse_iso(entry.get("recupere"))
    quand = f" le {date_fr(recupere)}" if recupere else ""
    if origine == "cache":
        return f"dernier jeu valide conservé (récupéré{quand}){maj_txt} ; l'API n'a pas répondu à la dernière mise à jour"
    return f"valeurs initiales relevées{quand}{maj_txt} ; elles seront remplacées automatiquement dès la prochaine mise à jour"


def chart_aria(ind: dict, entry: dict) -> str:
    dec = ind["decimales"]
    years = sorted(entry["series"], key=int)
    first, last = years[0], years[-1]
    text = (f"Graphique en ligne : {ind['titre']}, de {pct(entry['series'][first], dec)} en {first} "
            f"à {pct(entry['series'][last], dec)} en {last}.")
    return text + " Les valeurs figurent dans le tableau « Voir les données »."


def render_card(ind: dict, entry: dict, derived: dict) -> str:
    obj = ind.get("objectif")
    head = ""
    if obj:
        head = (f'<p class="objectif"><span class="tag">Objectif de l\'accord</span> <strong>{esc(obj["libelle"])}</strong>'
                f' <span class="cite">« {esc(obj["citation"])} » ({esc(obj["page"])})</span></p>')
    elif ind.get("note_contexte"):
        head = f'<p class="objectif"><span class="tag">Contexte</span> {esc(ind["note_contexte"])}</p>'
    limits = "".join(f"<li>{esc(t)}</li>" for t in ind.get("limites", []))
    limits_html = f'<ul class="limites">{limits}</ul>' if limits else ""
    jeu = ind["source"]["jeu"]
    return f"""
<article class="card" id="{esc(ind['id'])}">
  <header><h3>{esc(ind['titre'])}</h3><p class="sub">{esc(ind['sous_titre'])}</p></header>
  {head}
  {render_stats(ind, derived)}
  {render_pace(ind, derived)}
  <div class="chart" data-chart="{esc(ind['id'])}" role="group" aria-label="{esc(chart_aria(ind, entry))}"></div>
  {render_chart_key(ind)}
  {render_table(ind, entry)}
  {limits_html}
  <p class="source">Source : {esc(ind['source']['libelle'])} (<a href="{esc(BROWSER.format(jeu=jeu))}" rel="noopener">{esc(jeu)}</a>) — {esc(origin_note(entry))}.</p>
</article>"""


def mesure_state(m: dict, today: dt.date) -> str:
    if m["statut"] == "constate":
        return "constate"
    if m["statut"] == "voir_carte":
        return "carte"
    return "passee" if parse_iso(m["echeance"]) < today else "avenir"


def render_mesures(config: dict, today: dt.date) -> tuple[str, int, int]:
    mesures = sorted(config["mesures"], key=lambda m: m["echeance"])
    rows, verified = [], 0
    for m in mesures:
        state = mesure_state(m, today)
        verified += state == "constate"
        chip = {
            "constate": "✓ Constaté",
            "carte": "↑ Voir l'indicateur",
            "passee": "? Échéance passée · à vérifier",
            "avenir": "· À venir",
        }[state]
        if state == "carte":
            chip = f'<a class="chip" href="#{esc(m["ancre"])}">{chip}</a>'
        else:
            chip = f'<span class="chip">{chip}</span>'
        detail = f'<p class="resume">{esc(m["resume"])}</p>' if m.get("resume") else ""
        sources = ""
        if m.get("sources"):
            links = ", ".join(f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["titre"])}</a>' for s in m["sources"])
            sources = f'<p class="sources">Sources : {links}</p>'
        rows.append(
            f'<tr id="m-{esc(m["id"])}"><td class="date">{esc(m["echeance_texte"])}</td>'
            f'<td><strong>{esc(m["titre"])}</strong> <span class="page">(accord, {esc(m["page"])})</span>{detail}{sources}</td>'
            f"<td>{chip}</td></tr>"
        )
    table = ('<div class="table-scroll"><table class="mesures"><thead><tr><th>Échéance</th><th>Engagement</th>'
             f"<th>Statut</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>")
    return table, verified, len(mesures)


def render_methode(site: dict, objectifs: dict) -> str:
    datasets = sorted({(i["source"]["jeu"], i["source"]["libelle"]) for i in objectifs["indicateurs"]})
    ds = "".join(f'<li><a href="{esc(BROWSER.format(jeu=j))}" rel="noopener">{esc(j)}</a> — {esc(l)}</li>' for j, l in datasets)
    return f"""
<ul class="methode">
  <li><strong>Point de départ.</strong> 2024 est la dernière année complète avant la législature, qui a débuté début 2025.</li>
  <li><strong>Rythmes requis.</strong> Ce sont des moyennes linéaires calculées par ce site, pas une trajectoire officielle ni une prévision.</li>
  <li><strong>Un écart n'est pas un verdict.</strong> Ces indicateurs dépendent de la conjoncture, des entités fédérées et de décisions antérieures. Le site ne désigne pas de responsable et ne prédit pas si un objectif sera atteint.</li>
  <li><strong>Périmètres.</strong> Quand l'indicateur ne recouvre pas exactement l'objectif (solde public, recettes), la carte le dit.</li>
  <li><strong>Mise à jour.</strong> Les séries sont récupérées chaque semaine sur l'API Eurostat. Si elle ne répond pas, le dernier jeu valide est conservé et son origine est indiquée sous chaque graphique.</li>
  <li><strong>Échéancier.</strong> « Constaté » signifie vérifié sur les sources citées, à la date indiquée. « À vérifier » signifie que le contrôle n'a pas encore été fait : aucune mesure n'est déclarée réalisée sans source.</li>
</ul>
<p class="sources-list"><strong>Texte de l'accord :</strong>
  <a href="{esc(site['accord']['page_officielle'])}" rel="noopener">page officielle</a> ·
  <a href="{esc(site['accord']['pdf'])}" rel="noopener">PDF utilisé pour les citations</a> (numéros de page du document).</p>
<p class="sources-list"><strong>Données :</strong> Eurostat, réutilisation libre avec mention de la source.</p>
<ul class="sources-list">{ds}</ul>"""


def render_footer(site: dict) -> str:
    tools = " · ".join(f'<a href="{esc(t["url"])}" rel="noopener">{esc(t["nom"])}</a>' for t in site.get("autres_outils", []))
    parts = []
    if tools:
        parts.append(f"<p>Autres outils gratuits : {tools}</p>")
    support = f' · <a href="{esc(site["ko_fi"])}" rel="noopener">Soutenir le projet</a>' if site.get("ko_fi") else ""
    parts.append(f"<p>Un outil gratuit de {esc(site['editeur'])}{support}</p>")
    return "".join(parts)


def js_payload(objectifs: dict, data: dict, derived: dict) -> dict:
    items = []
    for ind in objectifs["indicateurs"]:
        entry = data[ind["id"]]
        obj = ind.get("objectif")
        chart_obj = None
        if obj:
            if obj["type"] == "seuil_min":
                chart_obj = {"valeur": obj["valeur"], "libelle_ecart": "Écart à l'objectif"}
            else:
                chart_obj = {"valeur": derived[ind["id"]]["cible"], "libelle_ecart": "Écart au niveau de départ"}
            chart_obj["etiquette"] = objective_label(ind, derived[ind["id"]])
        items.append({
            "id": ind["id"],
            "decimales": ind["decimales"],
            "etendue_min": ind.get("etendue_min", 0),
            "depart": ind.get("depart"),
            "serie": [[int(y), v, flag_text(entry.get("flags", {}).get(y, ""))]
                      for y, v in sorted(entry["series"].items(), key=lambda kv: int(kv[0]))],
            "objectif": chart_obj,
            "aria": chart_aria(ind, entry),
        })
    return {"indicateurs": items}


def render_page(objectifs: dict, mesures: dict, site: dict, data: dict, today: dt.date) -> tuple[str, dict]:
    derived = {ind["id"]: derive(ind, data[ind["id"]]) for ind in objectifs["indicateurs"]}
    ordered = sorted(objectifs["indicateurs"], key=lambda i: bool(i.get("contexte")))  # contexte en dernier
    cards_main = "".join(render_card(i, data[i["id"]], derived[i["id"]]) for i in ordered)
    table, verified, total = render_mesures(mesures, today)
    verifie = date_fr(parse_iso(mesures["verifie_le"]))
    payload = json.dumps(js_payload(objectifs, data, derived), ensure_ascii=False).replace("</", "<\\/")

    template = (ROOT / "template" / "page.html").read_text(encoding="utf-8")
    css = (ROOT / "template" / "style.css").read_text(encoding="utf-8")
    js = (ROOT / "template" / "app.js").read_text(encoding="utf-8")
    goat = ""
    if site.get("goatcounter"):
        goat = (f'<script data-goatcounter="https://{esc(site["goatcounter"])}.goatcounter.com/count" '
                'async src="//gc.zgo.at/count.js"></script>')
    description = (f"{site['sous_titre']}. Indicateurs mis à jour automatiquement, sources et limites indiquées.")
    replacements = {
        "%%TITLE%%": esc(site["titre"]),
        "%%SUBTITLE%%": esc(site["sous_titre"]),
        "%%DESCRIPTION%%": esc(description),
        "%%MAJ%%": date_fr(today),
        "%%CARDS_MAIN%%": cards_main,
        "%%MESURES%%": table,
        "%%MESURES_RESUME%%": esc(
            f"{verified} engagement{'s' if verified > 1 else ''} constaté{'s' if verified > 1 else ''} "
            f"sur {total}, statuts vérifiés le {verifie}."),
        "%%METHODE%%": render_methode(site, objectifs),
        "%%FOOTER%%": render_footer(site),
        "%%GOATCOUNTER%%": goat,
        "%%DATA%%": payload,
        "%%CSS%%": css,
        "%%JS%%": js,
    }
    page = template
    for token, value in replacements.items():
        page = page.replace(token, value)
    return page, derived


# --------------------------------------------------------------------------
# Programme principal
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--offline", action="store_true", help="n'appelle pas l'API Eurostat")
    parser.add_argument("--require-live", action="store_true", help="échoue si une série n'est pas récupérée en direct")
    parser.add_argument("--today", help="date du build (AAAA-MM-JJ), pour les tests")
    parser.add_argument("--out", default="site", help="dossier de sortie (défaut : site)")
    args = parser.parse_args(argv)

    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    objectifs = load_json(ROOT / "config" / "objectifs.json")
    mesures = load_json(ROOT / "config" / "mesures.json")
    site = load_json(ROOT / "config" / "site.json")
    seed = load_json(ROOT / "data" / "seed.json")
    cache = load_json(ROOT / "data" / "cache.json", default={"indicateurs": {}})

    data, new_cache, fallbacks = resolve_data(
        objectifs["indicateurs"], objectifs["depuis"], seed, cache, today, offline=args.offline)
    page, derived = render_page(objectifs, mesures, site, data, today)

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    public = {
        "genere_le": today.isoformat(),
        "indicateurs": {
            key: {"origine": entry["origine"], "maj_eurostat": entry.get("maj"),
                  "series": {y: v for y, v in sorted(entry["series"].items(), key=lambda kv: int(kv[0]))},
                  "calculs": derived[key]}
            for key, entry in data.items()
        },
    }
    (out / "data.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.offline:
        (ROOT / "data" / "cache.json").write_text(json.dumps(new_cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for key, entry in data.items():
        print(f"{key}: {entry['origine']} (maj Eurostat {entry.get('maj')})")
    if args.require_live and fallbacks:
        print(f"Séries non récupérées en direct : {', '.join(fallbacks)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
