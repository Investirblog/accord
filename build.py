#!/usr/bin/env python3
"""Génère la page « GovMonitor — L'accord Arizona à l'épreuve des chiffres ».

Principe : récupérer les séries officielles (API Eurostat, et Banque mondiale pour la défense), les mettre en regard
des objectifs chiffrés de l'accord (objectifs.json) et écrire une page HTML
autonome dans site/ (aucune dépendance externe : bibliothèque standard).

Ordre de repli si l'API est injoignable : dernier jeu valide (cache.json),
puis valeurs initiales (seed.json). L'origine de chaque série est affichée.

Usage :
    python3 build.py                  # build normal
    python3 build.py --offline        # n'appelle pas l'API (cache, puis seed)
    python3 build.py --require-live   # code de sortie 2 si une série n'a pas pu
                                      # être récupérée en direct (pour la CI)
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import html
import json
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
APERCU = ROOT / "assets" / "apercu.png"   # image d'aperçu pour les réseaux sociaux (1200 × 630)
APERCU_LARGEUR, APERCU_HAUTEUR = 1200, 630
BROWSER = "https://ec.europa.eu/eurostat/databrowser/view/{jeu}/default/table?lang=fr"
WB_API = "https://api.worldbank.org/v2/country/{pays}/indicator/{indicateur}?format=json&per_page=200&date={debut}:{fin}"
WB_SITE = "https://data.worldbank.org/indicator/{indicateur}?locations={pays}"
FOURNISSEURS = {"eurostat": "Eurostat", "worldbank": "la Banque mondiale"}
MAX_PANNES = 2   # échecs consécutifs d'un fournisseur avant de renoncer à ses autres séries de comparaison
UA = "govmonitor/1.1 (script de build)"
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


def parse_worldbank(payload) -> dict:
    """Extrait {année: valeur} de la réponse JSON de l'API de la Banque mondiale.

    La réponse est une liste [métadonnées, observations]. En cas d'erreur, l'API renvoie
    un seul élément contenant « message » : on le refuse."""
    if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
        raise ValueError("réponse inattendue de la Banque mondiale")
    series = {}
    for obs in payload[1]:
        if obs.get("value") is None:
            continue
        series[int(str(obs["date"])[:4])] = round(float(obs["value"]), 4)
    if not series:
        raise ValueError("aucune valeur dans la réponse")
    updated = str((payload[0] or {}).get("lastupdated") or "")[:10] or None
    return {"series": series, "flags": {}, "maj": updated}


def fetch_live(source: dict, depuis: int, timeout: int = 30, retries: int = 3,
               opener=urllib.request.urlopen) -> dict:
    if source.get("fournisseur") == "worldbank":
        url = WB_API.format(pays=source["pays"], indicateur=source["indicateur"],
                            debut=depuis, fin=dt.date.today().year)
        parse = parse_worldbank
    else:
        params = dict(source["params"])
        params.update({"format": "JSON", "lang": "EN", "sinceTimePeriod": str(depuis)})
        url = API + source["jeu"] + "?" + urllib.parse.urlencode(params)
        parse = parse_jsonstat
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with opener(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            parsed = parse(payload)
            if len(parsed["series"]) < 3:
                raise ValueError("série trop courte")
            return parsed
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"échec après {retries} essais : {last_error}")


def source_fournisseur(source: dict) -> str:
    return source.get("fournisseur", "eurostat")


def source_ref(source: dict) -> tuple[str, str]:
    """(texte, adresse) du lien vers le jeu de données d'origine."""
    if source_fournisseur(source) == "worldbank":
        return source["indicateur"], WB_SITE.format(indicateur=source["indicateur"], pays=source["pays"])
    return source["jeu"], BROWSER.format(jeu=source["jeu"])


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


def source_pays(source: dict, pays: dict) -> dict:
    """La même source, pour un autre pays (Eurostat : paramètre geo ; Banque mondiale : code du pays)."""
    out = copy.deepcopy(source)
    if source_fournisseur(out) == "worldbank":
        out["pays"] = pays["wb"]
    else:
        out["params"]["geo"] = pays["code"]
    return out


def _entree_api(live: dict, today: dt.date) -> dict:
    return {"series": {str(y): v for y, v in live["series"].items()},
            "flags": {str(y): f for y, f in live["flags"].items()},
            "maj": live["maj"], "recupere": today.isoformat(), "origine": "api"}


def resolve_comparaisons(objectifs: dict, depuis: int, data: dict, cache: dict, today: dt.date,
                         fetch=fetch_live, offline: bool = False):
    """Séries des pays de comparaison : ({indicateur: {code pays: entrée}}, nouveau cache).

    Un indicateur est comparé si sa clé « comparaison » existe (un objet vide suffit : même source,
    autre pays). La Belgique reprend la série de la carte, sauf si la comparaison impose une autre
    unité (« source » dans la clé). Il n'y a pas de valeurs initiales pour les autres pays : sans API
    ni cache, un pays est simplement absent, et une panne n'empêche jamais la mise à jour des cartes."""
    out: dict = {}
    new_cache: dict = {}
    pannes: dict[str, int] = {}   # échecs consécutifs par fournisseur : on cesse d'insister quand il ne répond plus
    for ind in objectifs["indicateurs"]:
        cfg = ind.get("comparaison")
        if cfg is None:
            continue
        key = ind["id"]
        source = cfg.get("source") or ind["source"]
        entries: dict = {}
        for pays in objectifs["pays"]:
            code = pays["code"]
            if code == "BE" and "source" not in cfg:
                carte = data[key]
                entries[code] = {"series": dict(carte["series"]), "flags": dict(carte.get("flags", {})),
                                 "maj": carte.get("maj"), "origine": carte["origine"]}
                continue
            cached = ((cache or {}).get("comparaisons") or {}).get(key, {}).get(code)
            entry = None
            fournisseur = source_fournisseur(source)
            if not offline and pannes.get(fournisseur, 0) >= MAX_PANNES:
                print(f"[avertissement] comparaison {key}/{code} : {FOURNISSEURS[fournisseur]} ne répond pas, "
                      "on n'insiste pas pendant ce build", file=sys.stderr)
            elif not offline:
                try:
                    entry = _entree_api(fetch(source_pays(source, pays), depuis), today)
                    pannes[fournisseur] = 0
                except Exception as exc:  # noqa: BLE001 - une panne sur un pays ne doit rien bloquer
                    pannes[fournisseur] = pannes.get(fournisseur, 0) + 1
                    print(f"[avertissement] comparaison {key}/{code} : {exc}", file=sys.stderr)
            if entry is None and cached:
                entry = dict(cached, origine="cache")
            if entry is None:
                continue
            entry["series"] = {k: v for k, v in entry["series"].items() if int(k) >= depuis}
            entry["flags"] = {k: v for k, v in entry.get("flags", {}).items() if int(k) >= depuis}
            if not entry["series"]:
                continue
            entries[code] = entry
            new_cache.setdefault(key, {})[code] = {k: entry[k] for k in ("series", "flags", "maj", "recupere")}
        out[key] = entries
    return out, new_cache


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


def plural(n: int, singulier: str, pluriel: str | None = None) -> str:
    return singulier if n <= 1 else (pluriel or singulier + "s")


# Formats de valeur : « pct » (en % du PIB ou de la population) ou « nombre » (avec unité).

def fmt_of(ind: dict) -> dict:
    return ind.get("format") or {"type": "pct"}


def val(ind: dict, x: float, dec: int | None = None, signed: bool = False) -> str:
    dec = ind["decimales"] if dec is None else dec
    f = fmt_of(ind)
    if f["type"] == "nombre":
        return f"{num(x, dec, signed)}{NBSP}{f['unite']}"
    return pct(x, dec, signed)


def val_pretty(ind: dict, x: float) -> str:
    """Valeur sans décimale inutile (objectifs ronds : 80 %, 323 décès)."""
    return val(ind, x, dec=0 if round(x) == x else ind["decimales"])


def delta(ind: dict, x: float, signed: bool = False) -> str:
    f = fmt_of(ind)
    dec = ind["decimales"]
    if f["type"] == "nombre":
        return f"{num(x, dec, signed)}{NBSP}{f['unite']}"
    return pts(x, dec, signed)


def rate(ind: dict, x: float) -> str:
    f = fmt_of(ind)
    if f["type"] == "nombre":
        return f"{num(x, 1, True)}{NBSP}{f['unite']}/an"
    return f"{num(x, 1, True)}{NBSP}pt/an"


# --------------------------------------------------------------------------
# Calculs dérivés
# --------------------------------------------------------------------------

def _derive(ind: dict, entry: dict) -> dict:
    series = {int(k): v for k, v in entry["series"].items()}
    last_year = max(series)
    last = series[last_year]
    depart = ind.get("depart")
    out = {"derniere_annee": last_year, "derniere_valeur": last}
    ref = ind.get("reference_annee")
    if ref in series:
        out["reference_valeur"] = series[ref]
    if depart in series:
        out["depart_valeur"] = series[depart]
        if last_year > depart:
            out["variation_depuis_depart"] = round(last - series[depart], 2)
            out["rythme_observe"] = round((last - series[depart]) / (last_year - depart), 2)
    obj = ind.get("objectif")
    if not obj:
        return out
    kind = obj["type"]
    if kind == "plafond_depart":
        if depart in series:
            out.update(cible=series[depart], ecart=round(last - series[depart], 2))
        return out
    annee = obj.get("annee")
    restantes = (annee - last_year) if annee else None
    if kind == "seuil_min":      # il faut atteindre au moins la valeur
        ecart = round(obj["valeur"] - last, 2)
    elif kind == "seuil_max":    # il faut descendre au plus à la valeur
        ecart = round(last - obj["valeur"], 2)
    else:
        raise ValueError(f"type d'objectif inconnu : {kind}")
    out.update(cible=obj["valeur"], ecart=ecart, annees_restantes=restantes)
    if ecart > 0 and restantes and restantes > 0:
        step = ecart / restantes
        out["rythme_requis"] = round(step if kind == "seuil_min" else -step, 2)
    return out


def derive(ind: dict, entry: dict) -> dict:
    """Écarts, rythmes et statut. « ecart » > 0 signifie qu'il reste du chemin à parcourir."""
    out = _derive(ind, entry)
    s = statut(ind, out)
    if s:
        out["statut"] = s
    return out


# --------------------------------------------------------------------------
# Statut d'un objectif : règle mécanique, recalculée à chaque mise à jour
# --------------------------------------------------------------------------

# clé : (libellé, résumé au singulier, résumé au pluriel, famille de couleur)
STATUTS = {
    "atteint": ("Atteint", "atteint ou respecté", "atteints ou respectés", "ok"),
    "dans_les_temps": ("Dans les temps", "dans les temps", "dans les temps", "ok"),
    "en_retard": ("En retard", "en retard ou dépassé", "en retard ou dépassés", "ko"),
    "pas_encore": ("Pas encore mesurable", "pas encore mesurable", "pas encore mesurables", "na"),
    "pas_atteint": ("Pas encore atteint", "pas encore atteint, sans échéance", "pas encore atteints, sans échéance", "na"),
}


def statut(ind: dict, d: dict) -> dict | None:
    """Position du dernier chiffre par rapport à l'objectif.

    - « atteint » : le dernier chiffre est au niveau de l'objectif ou au-delà ;
    - sinon on trace une ligne droite entre la valeur de l'année de départ et l'objectif à son
      échéance : « dans les temps » si le dernier chiffre est du bon côté de cette ligne,
      « en retard » sinon (ou si l'échéance est passée) ;
    - « pas encore mesurable » : aucun chiffre postérieur à l'année de départ ;
    - « pas encore atteint » : objectif sans échéance, pas encore atteint.
    Pour un plafond (niveau de départ à ne pas dépasser) : « respecté » ou « dépassé ».
    La ligne droite est un repère calculé ici, pas une trajectoire officielle ni une prévision."""
    obj = ind.get("objectif")
    if not obj or "depart_valeur" not in d:
        return None
    dec = ind["decimales"]
    depart, annee_dernier, dernier = ind["depart"], d["derniere_annee"], d["derniere_valeur"]
    depart_valeur = d["depart_valeur"]
    kind, annee = obj["type"], obj.get("annee")

    def res(cle: str, detail: str, libelle: str | None = None, ecart_ligne: float | None = None) -> dict:
        out = {"cle": cle, "libelle": libelle or STATUTS[cle][0], "famille": STATUTS[cle][3], "detail": detail}
        if ecart_ligne is not None:
            out["ecart_ligne"] = ecart_ligne
        return out

    mesure = f"{val(ind, dernier)} en {annee_dernier}"
    pas_encore = res("pas_encore", f"Aucun chiffre postérieur à {depart} n'est encore publié : rien à comparer.")

    if kind == "plafond_depart":
        if annee_dernier <= depart:
            return pas_encore
        if d["ecart"] <= 0:
            return res("atteint", f"{mesure} : au niveau de {depart} ({val(ind, depart_valeur)}) ou en dessous.",
                       libelle="Respecté")
        return res("en_retard", f"{mesure} : {delta(ind, d['ecart'])} au-dessus du niveau de {depart} "
                                f"({val(ind, depart_valeur)}).", libelle="Dépassé")

    quand = f" d'ici {annee}" if annee else ""
    if d["ecart"] <= 0:
        return res("atteint", f"{mesure} : l'objectif de {val_pretty(ind, obj['valeur'])}{quand} est déjà atteint.")
    if annee_dernier <= depart:
        return pas_encore
    if not annee:
        return res("pas_atteint", f"{mesure}. L'accord ne fixe pas d'échéance : {delta(ind, d['ecart'])} à parcourir.")
    if annee_dernier >= annee:
        return res("en_retard", f"L'échéance ({annee}) est passée : {mesure}, objectif {val_pretty(ind, obj['valeur'])}.")
    ligne = depart_valeur + (obj["valeur"] - depart_valeur) * (annee_dernier - depart) / (annee - depart)
    avance = (dernier - ligne) if kind == "seuil_min" else (ligne - dernier)
    avance = round(avance, dec)   # on juge ce que le lecteur voit : pas d'écart « invisible »
    repere = f"{mesure}, contre {val(ind, ligne)} sur la ligne droite de {depart} à {annee}"
    if avance > 0:
        return res("dans_les_temps", f"{repere} : {delta(ind, avance)} d'avance.", ecart_ligne=avance)
    if avance == 0:
        return res("dans_les_temps", f"{mesure} : sur la ligne droite de {depart} à {annee}.", ecart_ligne=0.0)
    return res("en_retard", f"{repere} : {delta(ind, -avance)} de retard.", ecart_ligne=avance)


# --------------------------------------------------------------------------
# Rendu HTML
# --------------------------------------------------------------------------

def objective_label(ind: dict, derived: dict) -> str | None:
    obj = ind.get("objectif")
    if not obj:
        return None
    if obj["type"] == "plafond_depart":
        return f"Niveau de {ind['depart']} : {val(ind, derived['cible'])}"
    quand = f" en {obj['annee']}" if obj.get("annee") else " (sans échéance)"
    return f"Objectif : {val_pretty(ind, obj['valeur'])}{quand}"


def theme_name(objectifs: dict, theme_id: str) -> str:
    for t in objectifs["themes"]:
        if t["id"] == theme_id:
            return t["nom"]
    return theme_id


def render_chart_key(ind: dict, derived: dict) -> str:
    items = ['<span class="k k-dot"></span>Dernier chiffre']
    if ind.get("depart") and derived["derniere_annee"] > ind["depart"]:
        items.append(f'<span class="k k-ring"></span>Départ ({ind["depart"]})')
    obj = ind.get("objectif")
    if obj:
        name = "Objectif" if obj["type"] != "plafond_depart" else f"Niveau de départ ({ind['depart']})"
        items.append(f'<span class="k k-dash"></span>{esc(name)}')
    return '<p class="key">' + " ".join(f"<span>{i}</span>" for i in items) + "</p>"


# Icônes de statut : la forme porte le sens, la couleur le renforce (jamais la couleur seule).
ICONES = {
    "atteint": '<circle class="f" cx="8" cy="8" r="7"/><path class="w" d="M4.6 8.3l2.2 2.2 4.6-4.9"/>',
    "dans_les_temps": '<circle class="s" cx="8" cy="8" r="6.2"/><path class="s" d="M5.9 10.1l4.2-4.2M6.7 5.9h3.4v3.4"/>',
    "en_retard": '<path class="f fs" d="M8 2l6.2 11.2H1.8z"/><path class="w" d="M8 6.2v3.3"/><circle class="wf" cx="8" cy="11.5" r=".9"/>',
    "pas_encore": '<circle class="s dash" cx="8" cy="8" r="6.2"/><path class="s" d="M8 4.8V8l2.2 1.5"/>',
    "pas_atteint": '<circle class="s dash" cx="8" cy="8" r="6.2"/><path class="s" d="M8 4.8V8l2.2 1.5"/>',
}


def icone(cle: str) -> str:
    return f'<svg class="ico" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">{ICONES[cle]}</svg>'


def render_statut(d: dict, *, detail: bool) -> str:
    """Pastille de statut : icône + mot (+ phrase d'explication sur les grandes cartes)."""
    s = d.get("statut")
    if not s:
        return ""
    fam, cle = s["famille"], s["cle"]
    if not detail:
        return f'<p class="statut mini st-{fam} s-{cle}">{icone(cle)}<strong>{esc(s["libelle"])}</strong></p>'
    return (f'<div class="statut st-{fam} s-{cle}">{icone(cle)}'
            f'<p><strong>{esc(s["libelle"])}</strong> <span class="why">{esc(s["detail"])}</span></p></div>')


def tone(d: dict) -> str:
    """Classe de couleur du dernier chiffre : vert ou rouge seulement si le statut en porte une."""
    s = d.get("statut")
    return f" tone-{s['famille']}" if s and s["famille"] in ("ok", "ko") else ""


def render_statut_resume(objectifs: dict, derived: dict) -> str:
    comptes: dict[str, int] = {}
    for ind in objectifs["indicateurs"]:
        s = derived[ind["id"]].get("statut")
        if s:
            comptes[s["cle"]] = comptes.get(s["cle"], 0) + 1
    if not comptes:
        return ""
    total = sum(comptes.values())
    puces = "".join(
        f'<li class="statut mini st-{STATUTS[cle][3]} s-{cle}">{icone(cle)}<strong>{n}</strong>'
        f'<span>{esc(STATUTS[cle][1] if n <= 1 else STATUTS[cle][2])}</span></li>'
        for cle in STATUTS if (n := comptes.get(cle, 0)))
    return (f'<div class="statut-resume"><p class="lead">{total} {plural(total, "objectif chiffré", "objectifs chiffrés")} '
            f'comparé{"" if total <= 1 else "s"} à une statistique officielle :</p><ul>{puces}</ul>'
            '<p class="note">Position du dernier chiffre par rapport à l\'objectif, ou à une ligne droite '
            'entre 2024 et l\'échéance. C\'est un repère calculé par ce site, pas un verdict ni une prévision : '
            '<a href="#methode">comment c\'est calculé</a>.</p></div>')


def render_stats(ind: dict, derived: dict) -> str:
    obj = ind.get("objectif")
    cells = []
    if "variation_depuis_depart" in derived or "reference_valeur" not in derived:
        if "depart_valeur" in derived:
            cells.append((f"Départ ({ind['depart']})", val(ind, derived["depart_valeur"])))
    else:
        cells.append((f"Référence ({ind['reference_annee']})", val(ind, derived["reference_valeur"])))
    dernier = val(ind, derived["derniere_valeur"])
    if tone(derived):
        dernier = f'<span class="{tone(derived).strip()}">{dernier}</span>'
    cells.append((f"Dernier chiffre ({derived['derniere_annee']})", dernier))
    if obj and obj["type"] in ("seuil_min", "seuil_max"):
        ecart = derived["ecart"]
        if ecart > 0:
            cells.append(("Reste à parcourir", delta(ind, ecart)))
        else:
            cells.append((f"Objectif · marge {delta(ind, abs(ecart))}", "atteint"))
    elif obj and obj["type"] == "plafond_depart":
        cells.append(("Écart au niveau de départ", delta(ind, derived["ecart"], signed=True)))
    elif "variation_depuis_depart" in derived:
        cells.append((f"Variation depuis {ind['depart']}", delta(ind, derived["variation_depuis_depart"], signed=True)))
    body = "".join(f"<div><dt>{esc(k)}</dt><dd>{v}</dd></div>" for k, v in cells)
    return f'<dl class="stats">{body}</dl>'


def render_pace(ind: dict, derived: dict) -> str:
    obj = ind.get("objectif")
    if not obj or obj["type"] not in ("seuil_min", "seuil_max") or not obj.get("annee"):
        return ""
    parts = []
    if "rythme_requis" in derived:
        parts.append(
            f"Rythme requis à partir de {derived['derniere_annee']} : "
            f"<strong>{rate(ind, derived['rythme_requis'])}</strong> "
            f"(moyenne linéaire jusqu'en {obj['annee']})"
        )
    if "rythme_observe" in derived:
        parts.append(
            f"Rythme observé depuis {ind['depart']} : "
            f"<strong>{rate(ind, derived['rythme_observe'])}</strong>"
        )
    return f'<p class="pace">{" · ".join(parts)}</p>' if parts else ""


def render_table(ind: dict, entry: dict) -> str:
    rows = []
    for year in sorted(entry["series"], key=int):
        remark = flag_text(entry.get("flags", {}).get(year, ""))
        rows.append(f"<tr><th scope=\"row\">{year}</th><td>{val(ind, entry['series'][year])}</td><td>{esc(remark)}</td></tr>")
    return (
        '<details class="table-view"><summary>Voir les données</summary>'
        '<div class="table-scroll"><table><thead><tr><th>Année</th><th>Valeur</th><th>Remarque</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div></details>"
    )


# --------------------------------------------------------------------------
# Comparaison avec les autres pays
# --------------------------------------------------------------------------

def pays_disponibles(objectifs: dict, entries: dict | None) -> list[dict]:
    """Pays ayant une série, dans l'ordre de la configuration, avec leurs séries typées."""
    out = []
    for pays in objectifs.get("pays", []):
        entry = (entries or {}).get(pays["code"])
        if not entry or not entry.get("series"):
            continue
        out.append(dict(pays, series={int(y): v for y, v in entry["series"].items()},
                        flags={int(y): f for y, f in entry.get("flags", {}).items()},
                        origine=entry["origine"]))
    return out


def comparaison_ind(ind: dict) -> dict:
    """Format et décimales de la comparaison : ceux de la carte, sauf surcharge."""
    cfg = ind.get("comparaison") or {}
    return {"decimales": cfg.get("decimales", ind["decimales"]), "format": cfg.get("format") or fmt_of(ind)}


def cellule(ci: dict, x: float) -> str:
    """Valeur sans unité quand l'unité figure déjà dans le titre de la comparaison."""
    if ci["format"]["type"] == "nombre":
        return num(x, ci["decimales"])
    return pct(x, ci["decimales"])


def marqueurs(flag: str) -> str:
    return "".join(c for c in flag if c in FLAGS)


def render_comparaison(ind: dict, pays: list[dict]) -> str:
    """Graphique de comparaison (dessiné par app.js) + légende + tableau + notes.
    Il faut au moins deux séries, dont la Belgique, pour qu'il y ait quelque chose à comparer."""
    if len(pays) < 2 or not any(p["code"] == "BE" for p in pays):
        return ""
    cfg = ind.get("comparaison") or {}
    ci = comparaison_ind(ind)
    titre = cfg.get("titre") or ind["sous_titre"]
    noms = ", ".join(p["nom"] for p in pays)
    cle = "".join(
        f'<span><span class="k k-line c-{esc(p["court"].lower())}{" agrege" if p.get("agrege") else ""}"></span>{esc(p["nom"])}</span>'
        for p in pays)
    annees = sorted({y for p in pays for y in p["series"]})
    utilises: set[str] = set()
    lignes = []
    for y in annees:
        cells = []
        for p in pays:
            if y not in p["series"]:
                cells.append("<td>—</td>")
                continue
            m = marqueurs(p["flags"].get(y, ""))
            utilises.update(m)
            sup = f'<sup title="{esc(flag_text(m))}">{esc(m)}</sup>' if m else ""
            cells.append(f"<td>{cellule(ci, p['series'][y])}{sup}</td>")
        lignes.append(f'<tr><th scope="row">{y}</th>{"".join(cells)}</tr>')
    entetes = "".join(f"<th>{esc(p['nom'])}</th>" for p in pays)
    tableau = (
        '<details class="table-view"><summary>Voir les données de comparaison</summary>'
        '<div class="table-scroll"><table><thead><tr><th>Année</th>' + entetes + "</tr></thead>"
        f"<tbody>{''.join(lignes)}</tbody></table></div></details>")
    notes = []
    if any(p.get("agrege") for p in pays):
        notes.append("UE : l'Union européenne à 27 États membres, agrégat calculé par la source.")
    if len({max(p["series"]) for p in pays}) > 1:
        notes.append("Tous les pays n'ont pas publié leur dernier chiffre à la même date.")
    if utilises:
        notes.append(" · ".join(f"{c} : {FLAGS[c]}" for c in FLAGS if c in utilises) + ".")
    if cfg.get("note"):
        notes.append(cfg["note"])
    notes_html = f'<p class="cmp-note">{esc(" ".join(notes))}</p>' if notes else ""
    hors_ligne = [p["nom"] for p in pays if p["origine"] != "api"]
    if hors_ligne:
        origine = (f"Séries récupérées automatiquement ; pour {', '.join(hors_ligne)}, l'API n'a pas répondu "
                   "à la dernière mise à jour : derniers chiffres valides conservés.")
    else:
        origine = "Séries récupérées automatiquement à chaque mise à jour."
    jeu, jeu_url = source_ref(cfg.get("source") or ind["source"])
    libelle = (cfg.get("source") or ind["source"])["libelle"]
    aria = (f"Graphique en lignes : {titre} ({noms}). "
            "Les valeurs figurent dans le tableau « Voir les données de comparaison ».")
    return f"""
  <section class="compare" aria-label="Comparaison avec d'autres pays : {esc(titre)}">
    <h4>Et chez nos voisins ?</h4>
    <p class="cmp-sub">{esc(titre)}</p>
    <div class="chart cmp" data-compare="{esc(ind['id'])}" role="group" aria-label="{esc(aria)}"></div>
    <p class="key cmp-key">{cle}</p>
    {tableau}
    {notes_html}
    <p class="source">Source : {esc(libelle)} (<a href="{esc(jeu_url)}" rel="noopener">{esc(jeu)}</a>). {esc(origine)}</p>
  </section>"""


def origin_note(entry: dict, source: dict | None = None) -> str:
    origine = entry["origine"]
    maj = parse_iso(entry.get("maj"))
    nom = FOURNISSEURS[source_fournisseur(source or {})]
    maj_txt = f", jeu de données mis à jour par {nom} le {date_fr(maj)}" if maj else ""
    if origine == "api":
        return f"récupéré automatiquement{maj_txt}"
    recupere = parse_iso(entry.get("recupere"))
    quand = f" le {date_fr(recupere)}" if recupere else ""
    if origine == "cache":
        return f"dernier jeu valide conservé (récupéré{quand}){maj_txt} ; l'API n'a pas répondu à la dernière mise à jour"
    return f"valeurs initiales relevées{quand}{maj_txt} ; elles seront remplacées automatiquement dès la prochaine mise à jour"


def chart_aria(ind: dict, entry: dict) -> str:
    years = sorted(entry["series"], key=int)
    first, last = years[0], years[-1]
    text = (f"Graphique en ligne : {ind['titre']}, de {val(ind, entry['series'][first])} en {first} "
            f"à {val(ind, entry['series'][last])} en {last}.")
    return text + " Les valeurs figurent dans le tableau « Voir les données »."


def render_card(ind: dict, entry: dict, derived: dict, objectifs: dict, pays: list[dict] | None = None) -> str:
    obj = ind.get("objectif")
    head = ""
    if obj:
        head = (f'<p class="objectif"><span class="tag">Objectif de l\'accord</span> <strong>{esc(obj["libelle"])}</strong>'
                f' <span class="cite">« {esc(obj["citation"])} » ({esc(obj["page"])})</span></p>')
    elif ind.get("note_contexte"):
        head = f'<p class="objectif"><span class="tag">Contexte</span> {esc(ind["note_contexte"])}</p>'
    limits = "".join(f"<li>{esc(t)}</li>" for t in ind.get("limites", []))
    limits_html = f'<ul class="limites">{limits}</ul>' if limits else ""
    jeu, jeu_url = source_ref(ind["source"])
    return f"""
<article class="card th-{esc(ind['theme'])}" id="{esc(ind['id'])}">
  <header><p class="theme-tag"><span class="dot"></span>{esc(theme_name(objectifs, ind['theme']))}</p><h3>{esc(ind['titre'])}</h3><p class="sub">{esc(ind['sous_titre'])}</p></header>
  {head}
  {render_statut(derived, detail=True)}
  {render_stats(ind, derived)}
  {render_pace(ind, derived)}
  <div class="chart" data-chart="{esc(ind['id'])}" role="group" aria-label="{esc(chart_aria(ind, entry))}"></div>
  {render_chart_key(ind, derived)}
  {render_table(ind, entry)}{render_comparaison(ind, pays or [])}
  {limits_html}
  <p class="source">Source : {esc(ind['source']['libelle'])} (<a href="{esc(jeu_url)}" rel="noopener">{esc(jeu)}</a>) — {esc(origin_note(entry, ind["source"]))}.</p>
</article>"""


def sparkline(entry: dict, width: int = 132, height: int = 34, pad: int = 4) -> str:
    items = sorted(((int(y), v) for y, v in entry["series"].items()))
    vals = [v for _, v in items]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    n = len(items)
    pts_xy = []
    for i, (_, v) in enumerate(items):
        x = pad + i * (width - 2 * pad) / max(n - 1, 1)
        y = height - pad - (v - lo) / span * (height - 2 * pad)
        pts_xy.append((x, y))
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f} {y:.1f}" for i, (x, y) in enumerate(pts_xy))
    ex, ey = pts_xy[-1]
    return (f'<svg class="spark" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-hidden="true">'
            f'<path d="{path}" class="spark-line"/><circle cx="{ex:.1f}" cy="{ey:.1f}" r="3.2" class="spark-dot"/></svg>')


def tile_goal(ind: dict, d: dict) -> str:
    obj = ind.get("objectif")
    if not obj:
        return "Contexte : pas d'objectif chiffré"
    if obj["type"] == "plafond_depart":
        return f"Niveau de {ind['depart']} : {val(ind, d['cible'])} · écart {delta(ind, d['ecart'], signed=True)}"
    quand = f" en {obj['annee']}" if obj.get("annee") else ""
    reste = f"reste {delta(ind, d['ecart'])}" if d["ecart"] > 0 else "atteint"
    return f"Objectif {val_pretty(ind, obj['valeur'])}{quand} · {reste}"


def render_tiles(objectifs: dict, data: dict, derived: dict) -> str:
    out = []
    ordered = sorted(objectifs["indicateurs"], key=lambda i: bool(i.get("contexte")))
    for ind in ordered:
        d, entry = derived[ind["id"]], data[ind["id"]]
        out.append(
            f'<a class="tile th-{esc(ind["theme"])}" href="#{esc(ind["id"])}">'
            f'<p class="theme-tag"><span class="dot"></span>{esc(theme_name(objectifs, ind["theme"]))}</p>'
            f'<h3>{esc(ind["titre"])}</h3>'
            f'<p class="big{tone(d)}">{val(ind, d["derniere_valeur"])} <span class="when">{d["derniere_annee"]}</span></p>'
            f'{render_statut(d, detail=False)}'
            f'<p class="goal">{tile_goal(ind, d)}</p>'
            f'{sparkline(entry)}</a>'
        )
    return "".join(out)


# Statuts de l'échéancier : (libellé, sens). L'ordre est celui de la légende.
STATES = {
    "constate": ("Constaté", "vérifié sur des sources citées"),
    "adopte": ("Adopté", "voté, pas encore appliqué"),
    "en_cours": ("En cours", "mise en œuvre commencée"),
    "avenir": ("À venir", "échéance pas encore atteinte"),
    "a_confirmer": ("À confirmer", "échéance passée, pas encore vérifiée"),
    "carte": ("Suivi par un graphique", "voir les objectifs ci-dessus"),
    "sans_date": ("Sans échéance", "aucune date dans l'accord"),
}
NOTE_A_CONFIRMER = ("L'échéance annoncée est passée. Nous n'avons pas encore pu confirmer "
                    "si la mesure est en vigueur.")


def mesure_state(m: dict, today: dt.date) -> str:
    statut = m["statut"]
    if statut in ("constate", "adopte", "en_cours"):
        return statut
    if statut == "voir_carte":
        return "carte"
    if not m.get("echeance"):
        return "sans_date"
    return "a_confirmer" if parse_iso(m["echeance"]) < today else "avenir"


def render_timeline_item(m: dict, state: str) -> str:
    label = STATES[state][0]
    if state == "carte":
        chip = f'<a class="chip st-{state}" href="#{esc(m["ancre"])}">{esc(label)} ↑</a>'
    else:
        chip = f'<span class="chip st-{state}">{esc(label)}</span>'
    extra = ""
    if m.get("resume"):
        extra += f'<p class="resume">{esc(m["resume"])}</p>'
    if state == "a_confirmer":
        extra += f'<p class="note">{esc(NOTE_A_CONFIRMER)}</p>'
    if m.get("sources"):
        links = ", ".join(f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["titre"])}</a>' for s in m["sources"])
        extra += f'<p class="sources">Sources : {links}</p>'
    return (
        f'<li class="tl-item st-{state}" id="m-{esc(m["id"])}" data-state="{state}">'
        '<span class="tl-mark" aria-hidden="true"></span>'
        f'<div class="tl-date"><span class="cap">Échéance annoncée</span>{esc(m["echeance_texte"])}</div>'
        f'<div class="tl-body"><h4>{esc(m["titre"])} <span class="page">(accord, {esc(m["page"])})</span></h4>'
        f'<p class="status">{chip}</p>{extra}</div></li>'
    )


def render_timeline(config: dict, today: dt.date) -> tuple[str, dict]:
    """Frise chronologique par année, avec un repère « Aujourd'hui » placé entre les
    échéances passées et les échéances à venir. Les mesures sans date vont en fin de liste."""
    counts = {k: 0 for k in STATES}
    indexed = list(enumerate(config["mesures"]))
    dated = sorted((im for im in indexed if im[1].get("echeance")), key=lambda im: (im[1]["echeance"], im[0]))
    undated = [im for im in indexed if not im[1].get("echeance")]

    sequence, placed = [], False   # (année, kind, mesure)
    for _, m in dated:
        if not placed and parse_iso(m["echeance"]) > today:
            sequence.append((today.year, "today", None))
            placed = True
        sequence.append((parse_iso(m["echeance"]).year, "item", m))
    if not placed:
        sequence.append((today.year, "today", None))

    groups: list[tuple[str, list[str]]] = []
    for year, kind, m in sequence:
        if not groups or groups[-1][0] != str(year):
            groups.append((str(year), []))
        if kind == "today":
            groups[-1][1].append(
                f'<li class="tl-today"><span class="pill">Aujourd\'hui · {esc(date_fr(today))}</span></li>')
        else:
            state = mesure_state(m, today)
            counts[state] += 1
            groups[-1][1].append(render_timeline_item(m, state))
    if undated:
        rows = []
        for _, m in undated:
            state = mesure_state(m, today)
            counts[state] += 1
            rows.append(render_timeline_item(m, state))
        groups.append(("Sans échéance précisée", rows))

    body = "".join(
        f'<section class="tl-group"><h3 class="tl-year">{esc(label)}</h3><ol class="tl-list">{"".join(rows)}</ol></section>'
        for label, rows in groups)
    return f'<div class="tl" id="frise">{body}</div>', counts


def render_filters(counts: dict) -> str:
    chips = "".join(
        f'<button type="button" class="fchip st-{key}" data-filter="{key}" aria-pressed="false" '
        f'title="{esc(STATES[key][1])}"><span class="tl-mark" aria-hidden="true"></span>'
        f'{esc(STATES[key][0])} <span class="n">{counts[key]}</span></button>'
        for key in STATES if counts[key])
    legend = " · ".join(f"<strong>{esc(STATES[k][0])}</strong> : {esc(STATES[k][1])}" for k in STATES if counts[k])
    return (f'<div class="filters" role="group" aria-label="Filtrer par statut">{chips}</div>'
            f'<p class="legend">{legend}</p>'
            '<p class="filter-hint js-only">Touchez un statut pour filtrer la liste ; touchez-le à nouveau pour tout réafficher.</p>'
            '<p class="sr-only" id="filter-status" aria-live="polite"></p>')


def mesures_resume(total: int, verifie: str) -> str:
    return f"{total} engagements listés, statuts vérifiés le {verifie}."


def render_banner(site: dict) -> str:
    b = site.get("bandeau")
    if not b:
        return ""
    links = ", ".join(f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["titre"])}</a>' for s in b.get("sources", []))
    src = f' <span class="src">Sources : {links}.</span>' if links else ""
    return (f'<aside class="banner" aria-label="Contexte politique"><p><strong>{esc(b["titre"])}</strong> '
            f'{esc(b["texte"])}{src}</p></aside>')


def render_methode(site: dict, objectifs: dict) -> str:
    ds = "".join(
        f'<li>{esc(i["titre"])} : <a href="{esc(source_ref(i["source"])[1])}" rel="noopener">{esc(source_ref(i["source"])[0])}</a>'
        f' — {esc(i["source"]["libelle"])}</li>' for i in objectifs["indicateurs"])
    return f"""
<ul class="methode">
  <li><strong>Point de départ.</strong> 2024 est la dernière année complète avant la législature, qui a débuté début 2025.</li>
  <li><strong>Pastilles « atteint », « dans les temps », « en retard ».</strong> Elles sont recalculées par ce site à chaque mise à jour, avec une règle mécanique. « Atteint » : le dernier chiffre est au niveau de l'objectif ou au-delà. Sinon, on trace une ligne droite entre la valeur de 2024 et l'objectif à son échéance : « dans les temps » si le dernier chiffre est du bon côté de cette ligne, « en retard » s'il ne l'est pas (ou si l'échéance est passée). « Pas encore mesurable » : aucun chiffre postérieur à 2024 n'est publié. Pour les recettes, l'accord fixe un plafond (le niveau de 2024) : « respecté » ou « dépassé ». Cette ligne droite n'est ni une trajectoire officielle ni une prévision : l'effet d'une réforme est rarement linéaire, et un seul chiffre annuel peut être révisé. La couleur n'est jamais seule : chaque pastille porte une icône et un mot.</li>
  <li><strong>Rythmes requis.</strong> Ce sont des moyennes linéaires calculées par ce site, pas une trajectoire officielle ni une prévision.</li>
  <li><strong>Un écart n'est pas un verdict.</strong> Ces indicateurs dépendent de la conjoncture, des entités fédérées et de décisions antérieures. Le site ne désigne pas de responsable et ne prédit pas si un objectif sera atteint.</li>
  <li><strong>Comparaison avec les voisins.</strong> Sous chaque carte, un second graphique met la Belgique en regard de la France, des Pays-Bas, de l'Allemagne et de l'Union européenne (UE à 27, un agrégat calculé par la source), avec le même indicateur et la même source. L'objectif de l'accord ne figure que sur le graphique belge. Les pays n'ont ni les mêmes institutions ni le même périmètre public, et ne publient pas tous leur dernier chiffre à la même date : une différence de niveau n'indique ni une réussite ni un échec. Pour les routes, la comparaison se fait en décès pour 100 000 habitants, alors que l'objectif belge porte sur le nombre de décès. Si l'API ne répond pas pour un pays, le dernier jeu valide est conservé ; à défaut, le pays est absent du graphique.</li>
  <li><strong>Périmètres.</strong> Quand l'indicateur ne recouvre pas exactement l'objectif (solde public, recettes, investissements, défense), la carte le dit.</li>
  <li><strong>Choix de lecture.</strong> Quand l'accord ne précise pas une année de référence ou un agrégat, la carte indique le choix retenu et son effet.</li>
  <li><strong>Mise à jour.</strong> Les séries (Belgique et pays de comparaison) sont récupérées chaque semaine sur l'API d'Eurostat et, pour les dépenses de défense, sur celle de la Banque mondiale. Si une API ne répond pas, le dernier jeu valide est conservé et son origine est indiquée sous chaque graphique.</li>
  <li><strong>Échéancier.</strong> Chaque statut est vérifié à la main sur des sources citées, à la date indiquée. « Constaté » : la mesure est en vigueur. « Adopté » : votée, pas encore appliquée. « En cours » : mise en œuvre commencée. « À confirmer » : l'échéance annoncée est passée et le contrôle n'a pas encore été fait. Aucune mesure n'est déclarée réalisée sans source.</li>
  <li><strong>Ce site suit un texte, pas un gouvernement.</strong> Les statistiques se mettent à jour seules. La liste des objectifs et des mesures est tenue à la main à partir de l'accord de coalition du 31 janvier 2025 : elle reste valable quel que soit l'avenir du gouvernement, et un nouvel accord demanderait un nouveau travail de lecture.</li>
  <li><strong>Ce qui n'est pas suivi.</strong> Les engagements sans statistique officielle gratuite et exploitable (par exemple le rail belge, confidentiel chez Eurostat) apparaissent dans l'échéancier, sans courbe.</li>
</ul>
<p class="sources-list"><strong>Texte de l'accord :</strong>
  <a href="{esc(site['accord']['page_officielle'])}" rel="noopener">page officielle</a> ·
  <a href="{esc(site['accord']['pdf'])}" rel="noopener">PDF utilisé pour les citations</a> (numéros de page imprimés du document).</p>
<p class="sources-list"><strong>Données :</strong> Eurostat et Banque mondiale (d'après SIPRI pour la défense), réutilisation libre avec mention de la source.</p>
<ul class="sources-list">{ds}</ul>"""


def render_footer(site: dict) -> str:
    tools = " · ".join(f'<a href="{esc(t["url"])}" rel="noopener">{esc(t["nom"])}</a>' for t in site.get("autres_outils", []))
    parts = []
    if tools:
        parts.append(f"<p>Autres outils gratuits : {tools}</p>")
    support = f' · <a href="{esc(site["ko_fi"])}" rel="noopener">Soutenir le projet</a>' if site.get("ko_fi") else ""
    parts.append(f"<p>Un outil gratuit de {esc(site['editeur'])}{support}</p>")
    if site.get("goatcounter"):
        parts.append('<p class="small">Mesure d\'audience anonyme, sans cookie (<a href="https://www.goatcounter.com" rel="noopener">GoatCounter</a>).</p>')
    return "".join(parts)


def render_social(site: dict, apercu_existe: bool | None = None) -> str:
    """Balises de partage (Facebook, X, LinkedIn, Substack…) : lien canonique et image d'aperçu.

    Il faut des adresses absolues : sans `url` dans site.json, on n'écrit rien."""
    base = (site.get("url") or "").rstrip("/")
    if not base:
        return ""
    titre = f"{site['marque']} — {site['titre']}"
    description = f"{site['sous_titre']} Indicateurs mis à jour automatiquement, sources et limites indiquées."
    tags = [
        f'<link rel="canonical" href="{esc(base)}/">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:site_name" content="{esc(site["marque"])}">',
        '<meta property="og:locale" content="fr_BE">',
        f'<meta property="og:url" content="{esc(base)}/">',
    ]
    if apercu_existe is None:
        apercu_existe = APERCU.exists()
    if apercu_existe:
        alt = f"{titre} : trois mini-graphiques (taux d'emploi, solde public, morts sur les routes) avec leur objectif en pointillés."
        image = f"{base}/{APERCU.name}"
        tags += [
            f'<meta property="og:image" content="{esc(image)}">',
            f'<meta property="og:image:width" content="{APERCU_LARGEUR}">',
            f'<meta property="og:image:height" content="{APERCU_HAUTEUR}">',
            f'<meta property="og:image:alt" content="{esc(alt)}">',
            '<meta name="twitter:card" content="summary_large_image">',
            f'<meta name="twitter:image:alt" content="{esc(alt)}">',
        ]
    else:
        tags.append('<meta name="twitter:card" content="summary">')
    return "\n".join(tags)


def js_payload(objectifs: dict, data: dict, derived: dict, comparaisons: dict | None = None) -> dict:
    items = []
    for ind in objectifs["indicateurs"]:
        entry = data[ind["id"]]
        obj = ind.get("objectif")
        chart_obj = None
        if obj:
            d = derived[ind["id"]]
            if obj["type"] == "plafond_depart":
                chart_obj = {"valeur": d["cible"], "libelle_ecart": "Écart au niveau de départ"}
            else:
                chart_obj = {"valeur": obj["valeur"], "libelle_ecart": "Écart à l'objectif"}
            chart_obj["etiquette"] = objective_label(ind, d)
        comparaison = None
        pays = pays_disponibles(objectifs, (comparaisons or {}).get(ind["id"]))
        if render_comparaison(ind, pays):
            ci = comparaison_ind(ind)
            comparaison = {
                "titre": (ind.get("comparaison") or {}).get("titre") or ind["sous_titre"],
                "decimales": ci["decimales"], "format": ci["format"],
                "pays": [{"code": p["code"], "nom": p["nom"], "court": p["court"], "agrege": bool(p.get("agrege")),
                          "serie": [[y, v] for y, v in sorted(p["series"].items())]} for p in pays],
            }
        items.append({
            "id": ind["id"],
            "comparaison": comparaison,
            "decimales": ind["decimales"],
            "format": fmt_of(ind),
            "etendue_min": ind.get("etendue_min", 0),
            "depart": ind.get("depart"),
            "serie": [[int(y), v, flag_text(entry.get("flags", {}).get(y, ""))]
                      for y, v in sorted(entry["series"].items(), key=lambda kv: int(kv[0]))],
            "objectif": chart_obj,
            "aria": chart_aria(ind, entry),
        })
    return {"indicateurs": items}


def render_hero_stats(objectifs: dict, mesures: dict) -> str:
    n_obj = sum(1 for i in objectifs["indicateurs"] if i.get("objectif"))
    n_mes = len(mesures["mesures"])
    items = [
        (str(n_obj), plural(n_obj, "objectif chiffré suivi", "objectifs chiffrés suivis")),
        (str(n_mes), plural(n_mes, "engagement listé", "engagements listés")),
        ("1×/semaine", "mise à jour automatique des données"),
    ]
    return "".join(f"<li><strong>{esc(a)}</strong><span>{esc(b)}</span></li>" for a, b in items)


def render_page(objectifs: dict, mesures: dict, site: dict, data: dict, today: dt.date,
                comparaisons: dict | None = None) -> tuple[str, dict]:
    derived = {ind["id"]: derive(ind, data[ind["id"]]) for ind in objectifs["indicateurs"]}
    ordered = sorted(objectifs["indicateurs"], key=lambda i: bool(i.get("contexte")))  # contexte en dernier
    cards = "".join(render_card(i, data[i["id"]], derived[i["id"]], objectifs,
                                pays_disponibles(objectifs, (comparaisons or {}).get(i["id"]))) for i in ordered)
    table, counts = render_timeline(mesures, today)
    verifie = date_fr(parse_iso(mesures["verifie_le"]))
    payload = json.dumps(js_payload(objectifs, data, derived, comparaisons), ensure_ascii=False).replace("</", "<\\/")

    template = (ROOT / "page.html").read_text(encoding="utf-8")
    css = (ROOT / "style.css").read_text(encoding="utf-8")
    js = (ROOT / "app.js").read_text(encoding="utf-8")
    goat = ""
    if site.get("goatcounter"):
        goat = (f'<script data-goatcounter="https://{esc(site["goatcounter"])}.goatcounter.com/count" '
                'async src="//gc.zgo.at/count.js"></script>')
    replacements = {
        "%%BRAND%%": esc(site["marque"]),
        "%%TITLE%%": esc(site["titre"]),
        "%%SUBTITLE%%": esc(site["sous_titre"]),
        "%%DESCRIPTION%%": esc(f"{site['sous_titre']} Indicateurs mis à jour automatiquement, sources et limites indiquées."),
        "%%SOCIAL%%": render_social(site),
        "%%HERO_STATS%%": render_hero_stats(objectifs, mesures),
        "%%MAJ%%": date_fr(today),
        "%%STATUT_RESUME%%": render_statut_resume(objectifs, derived),
        "%%TILES%%": render_tiles(objectifs, data, derived),
        "%%CARDS_MAIN%%": cards,
        "%%MESURES%%": table,
        "%%FILTERS%%": render_filters(counts),
        "%%BANNER%%": render_banner(site),
        "%%MESURES_RESUME%%": esc(mesures_resume(len(mesures["mesures"]), verifie)),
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
    parser.add_argument("--offline", action="store_true", help="n'appelle aucune API")
    parser.add_argument("--require-live", action="store_true", help="échoue si une série n'est pas récupérée en direct")
    parser.add_argument("--today", help="date du build (AAAA-MM-JJ), pour les tests")
    parser.add_argument("--out", default="site", help="dossier de sortie (défaut : site)")
    parser.add_argument("--cache", default=str(ROOT / "cache.json"), help="fichier du dernier jeu valide (défaut : cache.json)")
    args = parser.parse_args(argv)

    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    objectifs = load_json(ROOT / "objectifs.json")
    mesures = load_json(ROOT / "mesures.json")
    site = load_json(ROOT / "site.json")
    seed = load_json(ROOT / "seed.json")
    cache_path = Path(args.cache)
    cache = load_json(cache_path, default={"indicateurs": {}})

    data, new_cache, fallbacks = resolve_data(
        objectifs["indicateurs"], objectifs["depuis"], seed, cache, today, offline=args.offline)
    comparaisons, cache_comparaisons = resolve_comparaisons(
        objectifs, objectifs["depuis"], data, cache, today, offline=args.offline,
        fetch=lambda source, depuis: fetch_live(source, depuis, timeout=15, retries=2))
    new_cache["comparaisons"] = cache_comparaisons
    page, derived = render_page(objectifs, mesures, site, data, today, comparaisons)

    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    if APERCU.exists():
        shutil.copyfile(APERCU, out / APERCU.name)
    public = {
        "genere_le": today.isoformat(),
        "indicateurs": {
            key: {"origine": entry["origine"], "maj_source": entry.get("maj"),
                  "series": {y: v for y, v in sorted(entry["series"].items(), key=lambda kv: int(kv[0]))},
                  "calculs": derived[key]}
            for key, entry in data.items()
        },
        "comparaisons": {
            key: {code: {"origine": e["origine"], "maj_source": e.get("maj"),
                         "series": {y: v for y, v in sorted(e["series"].items(), key=lambda kv: int(kv[0]))}}
                  for code, e in entries.items()}
            for key, entries in comparaisons.items()
        },
    }
    (out / "data.json").write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.offline:
        cache_path.write_text(json.dumps(new_cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for key, entry in data.items():
        print(f"{key}: {entry['origine']} (maj source {entry.get('maj')})")
    if args.require_live and fallbacks:
        print(f"Séries non récupérées en direct : {', '.join(fallbacks)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
