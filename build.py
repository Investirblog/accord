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
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import i18n
from i18n import tr, trn

ROOT = Path(__file__).resolve().parent
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
APERCU = ROOT / "assets" / "apercu.png"   # image d'aperçu pour les réseaux sociaux (1200 × 630)
LANGUE_NOMS = {"fr": "Français", "nl": "Nederlands"}   # chacune dans sa propre langue


def apercu_path(langue: str) -> Path:
    """Image d'aperçu de la langue : apercu.png (français), apercu-nl.png (néerlandais)."""
    return APERCU if langue == "fr" else APERCU.with_name(f"{APERCU.stem}-{langue}{APERCU.suffix}")


def chemin_langue(langue: str) -> str:
    """Chemin de la page d'une langue sur le site : « / » pour le français, « /nl/ » pour le néerlandais."""
    return "/" if langue == "fr" else f"/{langue}/"
APERCU_LARGEUR, APERCU_HAUTEUR = 1200, 630
BROWSER = "https://ec.europa.eu/eurostat/databrowser/view/{jeu}/default/table?lang={langue}"
WB_API = "https://api.worldbank.org/v2/country/{pays}/indicator/{indicateur}?format=json&per_page=200&date={debut}:{fin}"
WB_SITE = "https://data.worldbank.org/indicator/{indicateur}?locations={pays}"
FOURNISSEURS = ("eurostat", "worldbank")   # noms affichés : clés « fournisseur.* » de i18n.py
MAX_PANNES = 2   # échecs consécutifs d'un fournisseur avant de renoncer à ses autres séries de comparaison
UA = "govmonitor/1.1 (script de build)"
MOINS = "\u2212"
NBSP = "\u00a0"
FLAGS = ("p", "b", "e")   # drapeaux Eurostat affichés ; libellés : clés « flag.* » de i18n.py
LANGUES = i18n.LANGS      # français (page d'accueil) puis néerlandais (/nl/)
EUROSTAT_LANG = {"fr": "fr", "nl": "en"}   # le navigateur de données Eurostat n'existe pas en néerlandais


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


def nom_fournisseur(fournisseur: str) -> str:
    return tr(f"fournisseur.{fournisseur}")


def source_ref(source: dict) -> tuple[str, str]:
    """(texte, adresse) du lien vers le jeu de données d'origine."""
    if source_fournisseur(source) == "worldbank":
        return source["indicateur"], WB_SITE.format(indicateur=source["indicateur"], pays=source["pays"])
    return source["jeu"], BROWSER.format(jeu=source["jeu"], langue=EUROSTAT_LANG[i18n.lang()])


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
                print(f"[avertissement] comparaison {key}/{code} : {nom_fournisseur(fournisseur)} ne répond pas, "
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
# Traduction du contenu éditorial
# --------------------------------------------------------------------------

def fusion(base: dict, extra: dict) -> dict:
    """Copie de base où les valeurs de extra prennent la place de celles de base.
    Les dictionnaires se fusionnent récursivement ; les listes et les valeurs simples sont remplacées."""
    out = copy.deepcopy(base)
    for cle, valeur in extra.items():
        if isinstance(valeur, dict) and isinstance(out.get(cle), dict):
            out[cle] = fusion(out[cle], valeur)
        else:
            out[cle] = copy.deepcopy(valeur)
    return out


def localiser(objectifs: dict, mesures: dict, site: dict, langue: str, trads: dict | None):
    """Applique la traduction de la langue au contenu (objectifs, mesures, site).

    Le français est la source : il est rendu tel quel. Ce qui n'est pas traduit reste en français,
    et test_build.py vérifie que la traduction est complète. Ne sont jamais traduits : les chiffres,
    les identifiants, les adresses, les citations de l'accord et leurs numéros de page."""
    trad = (trads or {}).get(langue)
    if langue == "fr" or not trad:
        return objectifs, mesures, site
    obj = copy.deepcopy(objectifs)
    for pays in obj.get("pays", []):
        pays.update(trad.get("pays", {}).get(pays["code"], {}))
    for theme in obj["themes"]:
        theme["nom"] = trad.get("themes", {}).get(theme["id"], theme["nom"])
    obj["indicateurs"] = [fusion(i, trad.get("indicateurs", {}).get(i["id"], {})) for i in obj["indicateurs"]]
    mes = copy.deepcopy(mesures)
    for m in mes["mesures"]:
        t = dict(trad.get("mesures", {}).get(m["id"], {}))
        titres = t.pop("sources_titres", None)
        m.update(t)
        for source, titre in zip(m.get("sources", []), titres or []):
            source["titre"] = titre
    return obj, mes, fusion(site, trad.get("site", {}))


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
    return f"{num(x, dec, signed)}{NBSP}{tr('unit.pt') if abs(round(x, dec)) < 2 else tr('unit.pts')}"


def date_fr(d: dt.date) -> str:
    """Date en toutes lettres dans la langue courante (« 1er janvier 2026 » / « 1 januari 2026 »)."""
    jour = tr("date.premier") if d.day == 1 else str(d.day)
    return f"{jour} {i18n.MOIS[i18n.lang()][d.month - 1]} {d.year}"


def flag_text(flag: str) -> str:
    return ", ".join(tr(f"flag.{c}") for c in flag if c in FLAGS)


def parse_iso(text: str | None) -> dt.date | None:
    return dt.date.fromisoformat(text) if text else None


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
        return f"{num(x, 1, True)}{NBSP}{f['unite']}{tr('unit.par_an')}"
    return f"{num(x, 1, True)}{NBSP}{tr('unit.pt_an')}"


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

# clé : famille de couleur (ok = vert, ko = rouge, na = neutre). Les mots viennent de i18n.py.
FAMILLES = {
    "atteint": "ok",
    "dans_les_temps": "ok",
    "en_retard": "ko",
    "pas_encore": "na",
    "pas_atteint": "na",
}


def statut_textes(cle: str) -> tuple[str, str, str, str]:
    """(libellé, résumé au singulier, résumé au pluriel, famille de couleur) dans la langue courante."""
    return (tr(f"statut.{cle}.libelle"), tr(f"statut.{cle}.un"), tr(f"statut.{cle}.many"), FAMILLES[cle])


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
        out = {"cle": cle, "libelle": libelle or tr(f"statut.{cle}.libelle"), "famille": FAMILLES[cle], "detail": detail}
        if ecart_ligne is not None:
            out["ecart_ligne"] = ecart_ligne
        return out

    mesure = tr("statut.d.mesure", valeur=val(ind, dernier), annee=annee_dernier)
    pas_encore = res("pas_encore", tr("statut.d.pas_encore", depart=depart))

    if kind == "plafond_depart":
        if annee_dernier <= depart:
            return pas_encore
        if d["ecart"] <= 0:
            return res("atteint", tr("statut.d.respecte", mesure=mesure, depart=depart, valdep=val(ind, depart_valeur)),
                       libelle=tr("statut.respecte"))
        return res("en_retard", tr("statut.d.depasse", mesure=mesure, ecart=delta(ind, d["ecart"]), depart=depart,
                                   valdep=val(ind, depart_valeur)), libelle=tr("statut.depasse"))

    quand = tr("statut.d.quand", annee=annee) if annee else ""
    if d["ecart"] <= 0:
        return res("atteint", tr("statut.d.atteint", mesure=mesure, objectif=val_pretty(ind, obj["valeur"]), quand=quand))
    if annee_dernier <= depart:
        return pas_encore
    if not annee:
        return res("pas_atteint", tr("statut.d.pas_atteint", mesure=mesure, ecart=delta(ind, d["ecart"])))
    if annee_dernier >= annee:
        return res("en_retard", tr("statut.d.echeance", annee=annee, mesure=mesure, objectif=val_pretty(ind, obj["valeur"])))
    ligne = depart_valeur + (obj["valeur"] - depart_valeur) * (annee_dernier - depart) / (annee - depart)
    avance = (dernier - ligne) if kind == "seuil_min" else (ligne - dernier)
    avance = round(avance, dec)   # on juge ce que le lecteur voit : pas d'écart « invisible »
    repere = tr("statut.d.repere", mesure=mesure, ligne=val(ind, ligne), depart=depart, annee=annee)
    if avance > 0:
        return res("dans_les_temps", tr("statut.d.avance", repere=repere, delta=delta(ind, avance)), ecart_ligne=avance)
    if avance == 0:
        return res("dans_les_temps", tr("statut.d.sur_ligne", mesure=mesure, depart=depart, annee=annee), ecart_ligne=0.0)
    return res("en_retard", tr("statut.d.retard", repere=repere, delta=delta(ind, -avance)), ecart_ligne=avance)


# --------------------------------------------------------------------------
# Rendu HTML
# --------------------------------------------------------------------------

def objective_label(ind: dict, derived: dict) -> str | None:
    obj = ind.get("objectif")
    if not obj:
        return None
    if obj["type"] == "plafond_depart":
        return tr("obj.niveau_depart", depart=ind["depart"], valeur=val(ind, derived["cible"]))
    quand = tr("obj.en", annee=obj["annee"]) if obj.get("annee") else tr("obj.sans_echeance")
    return tr("obj.label", valeur=val_pretty(ind, obj["valeur"]), quand=quand)


def theme_name(objectifs: dict, theme_id: str) -> str:
    for t in objectifs["themes"]:
        if t["id"] == theme_id:
            return t["nom"]
    return theme_id


def render_chart_key(ind: dict, derived: dict) -> str:
    items = [f'<span class="k k-dot"></span>{tr("key.dernier")}']
    if ind.get("depart") and derived["derniere_annee"] > ind["depart"]:
        items.append(f'<span class="k k-ring"></span>{tr("key.depart", annee=ind["depart"])}')
    obj = ind.get("objectif")
    if obj:
        name = tr("key.objectif") if obj["type"] != "plafond_depart" else tr("key.niveau_depart", annee=ind["depart"])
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
        f'<li class="statut mini st-{FAMILLES[cle]} s-{cle}">{icone(cle)}<strong>{n}</strong>'
        f'<span>{esc(statut_textes(cle)[1] if n <= 1 else statut_textes(cle)[2])}</span></li>'
        for cle in FAMILLES if (n := comptes.get(cle, 0)))
    return (f'<div class="statut-resume"><p class="lead">{trn("resume.lead", total)}</p><ul>{puces}</ul>'
            f'<p class="note">{tr("resume.note")}</p></div>')


def render_stats(ind: dict, derived: dict) -> str:
    obj = ind.get("objectif")
    cells = []
    if "variation_depuis_depart" in derived or "reference_valeur" not in derived:
        if "depart_valeur" in derived:
            cells.append((tr("stats.depart", annee=ind["depart"]), val(ind, derived["depart_valeur"])))
    else:
        cells.append((tr("stats.reference", annee=ind["reference_annee"]), val(ind, derived["reference_valeur"])))
    dernier = val(ind, derived["derniere_valeur"])
    if tone(derived):
        dernier = f'<span class="{tone(derived).strip()}">{dernier}</span>'
    cells.append((tr("stats.dernier", annee=derived["derniere_annee"]), dernier))
    if obj and obj["type"] in ("seuil_min", "seuil_max"):
        ecart = derived["ecart"]
        if ecart > 0:
            cells.append((tr("stats.reste"), delta(ind, ecart)))
        else:
            cells.append((tr("stats.marge", delta=delta(ind, abs(ecart))), tr("stats.atteint")))
    elif obj and obj["type"] == "plafond_depart":
        cells.append((tr("stats.ecart_depart"), delta(ind, derived["ecart"], signed=True)))
    elif "variation_depuis_depart" in derived:
        cells.append((tr("stats.variation", depart=ind["depart"]), delta(ind, derived["variation_depuis_depart"], signed=True)))
    body = "".join(f"<div><dt>{esc(k)}</dt><dd>{v}</dd></div>" for k, v in cells)
    return f'<dl class="stats">{body}</dl>'


def render_pace(ind: dict, derived: dict) -> str:
    obj = ind.get("objectif")
    if not obj or obj["type"] not in ("seuil_min", "seuil_max") or not obj.get("annee"):
        return ""
    parts = []
    if "rythme_requis" in derived:
        parts.append(tr("pace.requis", annee=derived["derniere_annee"],
                        rate=rate(ind, derived["rythme_requis"]), fin=obj["annee"]))
    if "rythme_observe" in derived:
        parts.append(tr("pace.observe", depart=ind["depart"], rate=rate(ind, derived["rythme_observe"])))
    return f'<p class="pace">{" · ".join(parts)}</p>' if parts else ""


def render_table(ind: dict, entry: dict) -> str:
    rows = []
    for year in sorted(entry["series"], key=int):
        remark = flag_text(entry.get("flags", {}).get(year, ""))
        rows.append(f"<tr><th scope=\"row\">{year}</th><td>{val(ind, entry['series'][year])}</td><td>{esc(remark)}</td></tr>")
    return (
        f'<details class="table-view"><summary>{tr("table.voir")}</summary>'
        f'<div class="table-scroll"><table><thead><tr><th>{tr("table.annee")}</th><th>{tr("table.valeur")}</th>'
        f'<th>{tr("table.remarque")}</th></tr></thead>'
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


def classe_pays(pays: dict) -> str:
    """Classe CSS de la couleur du pays (be, fr, nl, de, ue). Ne dépend pas de la langue du nom court."""
    return pays.get("classe") or pays["court"].lower()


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
        f'<span><span class="k k-line c-{esc(classe_pays(p))}{" agrege" if p.get("agrege") else ""}"></span>{esc(p["nom"])}</span>'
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
        f'<details class="table-view"><summary>{tr("cmp.voir")}</summary>'
        f'<div class="table-scroll"><table><thead><tr><th>{tr("table.annee")}</th>' + entetes + "</tr></thead>"
        f"<tbody>{''.join(lignes)}</tbody></table></div></details>")
    notes = []
    if any(p.get("agrege") for p in pays):
        notes.append(tr("cmp.note_agrege"))
    if len({max(p["series"]) for p in pays}) > 1:
        notes.append(tr("cmp.note_dates"))
    if utilises:
        notes.append(" · ".join(f"{c}{tr('sep.colon')}{tr('flag.' + c)}" for c in FLAGS if c in utilises) + ".")
    if cfg.get("note"):
        notes.append(cfg["note"])
    notes_html = f'<p class="cmp-note">{esc(" ".join(notes))}</p>' if notes else ""
    hors_ligne = [p["nom"] for p in pays if p["origine"] != "api"]
    if hors_ligne:
        origine = tr("cmp.origine_cache", pays=", ".join(hors_ligne))
    else:
        origine = tr("cmp.origine_ok")
    jeu, jeu_url = source_ref(cfg.get("source") or ind["source"])
    libelle = (cfg.get("source") or ind["source"])["libelle"]
    aria = tr("cmp.aria", titre=titre, noms=noms)
    return f"""
  <section class="compare" aria-label="{esc(tr("cmp.section_aria", titre=titre))}">
    <h4>{tr("cmp.titre")}</h4>
    <p class="cmp-sub">{esc(titre)}</p>
    <div class="chart cmp" data-compare="{esc(ind['id'])}" role="group" aria-label="{esc(aria)}"></div>
    <p class="key cmp-key">{cle}</p>
    {tableau}
    {notes_html}
    <p class="source">{tr("src.label")}{esc(libelle)} (<a href="{esc(jeu_url)}" rel="noopener">{esc(jeu)}</a>). {esc(origine)}</p>
  </section>"""


def origin_note(entry: dict, source: dict | None = None) -> str:
    origine = entry["origine"]
    maj = parse_iso(entry.get("maj"))
    nom = nom_fournisseur(source_fournisseur(source or {}))
    maj_txt = tr("orig.maj", nom=nom, date=date_fr(maj)) if maj else ""
    if origine == "api":
        return tr("orig.api", maj=maj_txt)
    recupere = parse_iso(entry.get("recupere"))
    quand = tr("orig.quand", date=date_fr(recupere)) if recupere else ""
    if origine == "cache":
        return tr("orig.cache", quand=quand, maj=maj_txt)
    return tr("orig.seed", quand=quand, maj=maj_txt)


def chart_aria(ind: dict, entry: dict) -> str:
    years = sorted(entry["series"], key=int)
    first, last = years[0], years[-1]
    text = tr("chart.aria", titre=ind["titre"], debut=val(ind, entry["series"][first]), an0=first,
              fin=val(ind, entry["series"][last]), an1=last)
    return text + tr("chart.aria_suite")


def render_card(ind: dict, entry: dict, derived: dict, objectifs: dict, pays: list[dict] | None = None) -> str:
    obj = ind.get("objectif")
    head = ""
    if obj:
        head = (f'<p class="objectif"><span class="tag">{tr("card.objectif")}</span> <strong>{esc(obj["libelle"])}</strong>'
                f' <span class="cite">{tr("card.cite", citation=esc(obj["citation"]), page=esc(obj["page"]))}</span></p>')
    elif ind.get("note_contexte"):
        head = f'<p class="objectif"><span class="tag">{tr("card.contexte")}</span> {esc(ind["note_contexte"])}</p>'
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
  <p class="source">{tr("src.label")}{esc(ind['source']['libelle'])} (<a href="{esc(jeu_url)}" rel="noopener">{esc(jeu)}</a>) — {esc(origin_note(entry, ind["source"]))}.</p>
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
        return tr("tile.contexte")
    if obj["type"] == "plafond_depart":
        return tr("tile.niveau", depart=ind["depart"], valeur=val(ind, d["cible"]),
                  ecart=delta(ind, d["ecart"], signed=True))
    quand = tr("obj.en", annee=obj["annee"]) if obj.get("annee") else ""
    reste = tr("tile.reste", delta=delta(ind, d["ecart"])) if d["ecart"] > 0 else tr("tile.atteint")
    return tr("tile.goal", valeur=val_pretty(ind, obj["valeur"]), quand=quand, reste=reste)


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


# Statuts de l'échéancier, dans l'ordre de la légende. Libellé et sens : clés « state.* » de i18n.py.
STATES = ("constate", "adopte", "en_cours", "avenir", "a_confirmer", "carte", "sans_date")


def state_label(key: str) -> str:
    return tr(f"state.{key}")


def state_sens(key: str) -> str:
    return tr(f"state.{key}.sens")


def note_a_confirmer() -> str:
    return tr("tl.note_a_confirmer")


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
    label = state_label(state)
    if state == "carte":
        chip = f'<a class="chip st-{state}" href="#{esc(m["ancre"])}">{esc(label)} ↑</a>'
    else:
        chip = f'<span class="chip st-{state}">{esc(label)}</span>'
    extra = ""
    if m.get("resume"):
        extra += f'<p class="resume">{esc(m["resume"])}</p>'
    if state == "a_confirmer":
        extra += f'<p class="note">{esc(note_a_confirmer())}</p>'
    if m.get("sources"):
        links = ", ".join(f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["titre"])}</a>' for s in m["sources"])
        extra += f'<p class="sources">{tr("src.sources", liens=links)}</p>'
    return (
        f'<li class="tl-item st-{state}" id="m-{esc(m["id"])}" data-state="{state}">'
        '<span class="tl-mark" aria-hidden="true"></span>'
        f'<div class="tl-date"><span class="cap">{tr("tl.echeance")}</span>{esc(m["echeance_texte"])}</div>'
        f'<div class="tl-body"><h4>{esc(m["titre"])} <span class="page">{tr("tl.page", page=esc(m["page"]))}</span></h4>'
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
                f'<li class="tl-today"><span class="pill">{tr("tl.today", date=esc(date_fr(today)))}</span></li>')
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
        groups.append((tr("tl.sans_echeance"), rows))

    body = "".join(
        f'<section class="tl-group"><h3 class="tl-year">{esc(label)}</h3><ol class="tl-list">{"".join(rows)}</ol></section>'
        for label, rows in groups)
    return f'<div class="tl" id="frise">{body}</div>', counts


def render_filters(counts: dict) -> str:
    chips = "".join(
        f'<button type="button" class="fchip st-{key}" data-filter="{key}" aria-pressed="false" '
        f'title="{esc(state_sens(key))}"><span class="tl-mark" aria-hidden="true"></span>'
        f'{esc(state_label(key))} <span class="n">{counts[key]}</span></button>'
        for key in STATES if counts[key])
    sep = tr("sep.colon")
    legend = " · ".join(f"<strong>{esc(state_label(k))}</strong>{sep}{esc(state_sens(k))}" for k in STATES if counts[k])
    return (f'<div class="filters" role="group" aria-label="{esc(tr("filters.aria"))}"'
            f' data-msg-un="{esc(tr("filters.msg_un"))}" data-msg-n="{esc(tr("filters.msg_n"))}"'
            f' data-msg-tous="{esc(tr("filters.msg_tous"))}">{chips}</div>'
            f'<p class="legend">{legend}</p>'
            f'<p class="filter-hint js-only">{tr("filters.hint")}</p>'
            '<p class="sr-only" id="filter-status" aria-live="polite"></p>')


def mesures_resume(total: int, verifie: str) -> str:
    return tr("mesures.resume", total=total, date=verifie)


def render_banner(site: dict) -> str:
    b = site.get("bandeau")
    if not b:
        return ""
    links = ", ".join(f'<a href="{esc(s["url"])}" rel="noopener">{esc(s["titre"])}</a>' for s in b.get("sources", []))
    src = f' <span class="src">{tr("src.sources", liens=links)}.</span>' if links else ""
    return (f'<aside class="banner" aria-label="{esc(tr("banner.aria"))}"><p><strong>{esc(b["titre"])}</strong> '
            f'{esc(b["texte"])}{src}</p></aside>')


def render_methode(site: dict, objectifs: dict) -> str:
    sep = tr("sep.colon")
    ds = "".join(
        f'<li>{esc(i["titre"])}{sep}<a href="{esc(source_ref(i["source"])[1])}" rel="noopener">{esc(source_ref(i["source"])[0])}</a>'
        f' — {esc(i["source"]["libelle"])}</li>' for i in objectifs["indicateurs"])
    cles = ("depart", "pastilles", "rythmes", "verdict", "voisins", "perimetres", "choix", "maj", "echeancier",
            "texte", "non_suivi", "langue")
    items = "\n".join(f"  <li>{tr('methode.' + c)}</li>" for c in cles if tr("methode." + c))
    accord = tr("methode.accord", page=esc(site["accord"]["page_officielle"]), pdf=esc(site["accord"]["pdf"]))
    return f"""
<ul class="methode">
{items}
</ul>
<p class="sources-list">{accord}</p>
<p class="sources-list">{tr("methode.donnees")}</p>
<ul class="sources-list">{ds}</ul>"""


def render_footer(site: dict) -> str:
    tools = " · ".join(f'<a href="{esc(t["url"])}" rel="noopener">{esc(t["nom"])}</a>' for t in site.get("autres_outils", []))
    parts = []
    if tools:
        parts.append(f"<p>{tr('footer.outils', outils=tools)}</p>")
    support = f' · <a href="{esc(site["ko_fi"])}" rel="noopener">{tr("footer.soutien")}</a>' if site.get("ko_fi") else ""
    parts.append(f"<p>{tr('footer.editeur', editeur=esc(site['editeur']), soutien=support)}</p>")
    if site.get("goatcounter"):
        parts.append(f'<p class="small">{tr("footer.audience")}</p>')
    return "".join(parts)


def render_langue() -> str:
    """Lien vers la même page dans l'autre langue (adresse relative : marche aussi hors ligne)."""
    autre = "nl" if i18n.lang() == "fr" else "fr"
    href = "nl/" if i18n.lang() == "fr" else "../"
    nom = LANGUE_NOMS[autre]
    return (f'<a class="lang" href="{href}" hreflang="{autre}" lang="{autre}" title="{esc(nom)}" '
            f'aria-label="{esc(nom)}"><span aria-hidden="true">{autre.upper()}</span></a>')


def render_social(site: dict, apercu_existe: bool | None = None) -> str:
    """Balises de partage (Facebook, X, LinkedIn, Substack…), lien canonique et versions linguistiques.

    Il faut des adresses absolues : sans `url` dans site.json, on n'écrit rien."""
    base = (site.get("url") or "").rstrip("/")
    if not base:
        return ""
    langue = i18n.lang()
    adresse = base + chemin_langue(langue)
    titre = f"{site['marque']} — {site['titre']}"
    description = tr("social.description", sous_titre=site["sous_titre"])
    tags = [f'<link rel="canonical" href="{esc(adresse)}">']
    tags += [f'<link rel="alternate" hreflang="{l}" href="{esc(base + chemin_langue(l))}">' for l in LANGUES]
    tags += [
        f'<link rel="alternate" hreflang="x-default" href="{esc(base + chemin_langue("fr"))}">',
        '<meta property="og:type" content="website">',
        f'<meta property="og:site_name" content="{esc(site["marque"])}">',
        f'<meta property="og:locale" content="{tr("social.locale")}">',
    ]
    tags += [f'<meta property="og:locale:alternate" content="{i18n.text("social.locale", l)}">'
             for l in LANGUES if l != langue]
    tags.append(f'<meta property="og:url" content="{esc(adresse)}">')
    image_path = apercu_path(langue)
    if apercu_existe is None:
        apercu_existe = image_path.exists()
    if apercu_existe:
        alt = tr("social.alt", titre=titre)
        image = f"{base}/{image_path.name}"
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
                chart_obj = {"valeur": d["cible"], "libelle_ecart": tr("chart.ecart_depart")}
            else:
                chart_obj = {"valeur": obj["valeur"], "libelle_ecart": tr("chart.ecart_objectif")}
            chart_obj["etiquette"] = objective_label(ind, d)
        comparaison = None
        pays = pays_disponibles(objectifs, (comparaisons or {}).get(ind["id"]))
        if render_comparaison(ind, pays):
            ci = comparaison_ind(ind)
            comparaison = {
                "titre": (ind.get("comparaison") or {}).get("titre") or ind["sous_titre"],
                "decimales": ci["decimales"], "format": ci["format"],
                "pays": [{"code": p["code"], "nom": p["nom"], "court": p["court"], "classe": classe_pays(p),
                          "agrege": bool(p.get("agrege")),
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
    textes = {"touch": tr("js.touch"), "arrows": tr("js.arrows"), "compare": tr("js.compare"),
              "pt": tr("unit.pt"), "pts": tr("unit.pts")}
    return {"t": textes, "indicateurs": items}


def render_hero_stats(objectifs: dict, mesures: dict) -> str:
    n_obj = sum(1 for i in objectifs["indicateurs"] if i.get("objectif"))
    n_mes = len(mesures["mesures"])
    items = [
        (str(n_obj), trn("hero.objectifs", n_obj)),
        (str(n_mes), trn("hero.engagements", n_mes)),
        (tr("hero.hebdo"), tr("hero.maj")),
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
    template = re.sub(r"%%T:([a-z_.]+)%%", lambda m: tr(m.group(1)), template)   # textes fixes du gabarit
    css = (ROOT / "style.css").read_text(encoding="utf-8")
    js = (ROOT / "app.js").read_text(encoding="utf-8")
    goat = ""
    if site.get("goatcounter"):
        goat = (f'<script data-goatcounter="https://{esc(site["goatcounter"])}.goatcounter.com/count" '
                'async src="//gc.zgo.at/count.js"></script>')
    replacements = {
        "%%LANG%%": i18n.lang(),
        "%%BRAND%%": esc(site["marque"]),
        "%%TITLE%%": esc(site["titre"]),
        "%%SUBTITLE%%": esc(site["sous_titre"]),
        "%%DESCRIPTION%%": esc(tr("social.description", sous_titre=site["sous_titre"])),
        "%%SOCIAL%%": render_social(site),
        "%%LANGSWITCH%%": render_langue(),
        "%%HERO_STATS%%": render_hero_stats(objectifs, mesures),
        "%%MAJ%%": tr("page.maj", date=date_fr(today)),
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
    trads = {langue: load_json(ROOT / f"traduction_{langue}.json") for langue in LANGUES if langue != "fr"}

    out = ROOT / args.out
    derived = None
    try:
        for langue in LANGUES:
            i18n.set_lang(langue)
            obj_l, mes_l, site_l = localiser(objectifs, mesures, site, langue, trads)
            page, derive_l = render_page(obj_l, mes_l, site_l, data, today, comparaisons)
            dossier = out if langue == "fr" else out / langue
            dossier.mkdir(parents=True, exist_ok=True)
            (dossier / "index.html").write_text(page, encoding="utf-8")
            if apercu_path(langue).exists():
                shutil.copyfile(apercu_path(langue), out / apercu_path(langue).name)
            if langue == "fr":
                derived = derive_l   # data.json reste en français
    finally:
        i18n.set_lang("fr")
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
