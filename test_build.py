import datetime as dt
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402
import i18n  # noqa: E402


def jsonstat(index, values, status=None, extra_dims=None):
    ids = ["freq", "unit", "geo", "time"]
    sizes = [1, 1, 1, len(index) if not isinstance(index, dict) else len(index)]
    if extra_dims:
        ids = ["age"] + ids
        sizes = [extra_dims] + sizes
    obj = {
        "version": "2.0", "class": "dataset", "updated": "2026-12-10T11:00:00+0100",
        "id": ids, "size": sizes,
        "dimension": {"time": {"category": {"index": index}}},
        "value": values,
    }
    if status is not None:
        obj["status"] = status
    return obj


class ParseJsonStat(unittest.TestCase):
    def test_index_dict_value_dict(self):
        obj = jsonstat({"2023": 0, "2024": 1, "2025": 2}, {"0": 72.1, "1": 72.3, "2": 72.8}, {"1": "p"})
        out = build.parse_jsonstat(obj)
        self.assertEqual(out["series"], {2023: 72.1, 2024: 72.3, 2025: 72.8})
        self.assertEqual(out["flags"], {2024: "p"})
        self.assertEqual(out["maj"], "2026-12-10")

    def test_index_list_value_list_with_gap(self):
        obj = jsonstat(["2022", "2023", "2024"], [1.0, None, 3.0], ["", "", "b"])
        out = build.parse_jsonstat(obj)
        self.assertEqual(out["series"], {2022: 1.0, 2024: 3.0})
        self.assertEqual(out["flags"], {2024: "b"})

    def test_sparse_positions_use_the_position_not_the_order(self):
        # une année manquante au milieu : la valeur « 2 » appartient à la 3e année
        obj = jsonstat({"2022": 0, "2023": 1, "2024": 2}, {"0": 10.0, "2": 30.0})
        self.assertEqual(build.parse_jsonstat(obj)["series"], {2022: 10.0, 2024: 30.0})

    def test_rejects_unfiltered_dimension(self):
        obj = jsonstat({"2023": 0, "2024": 1}, {"0": 1, "1": 2}, extra_dims=2)
        with self.assertRaises(ValueError):
            build.parse_jsonstat(obj)

    def test_rejects_empty(self):
        with self.assertRaises(ValueError):
            build.parse_jsonstat(jsonstat({"2023": 0}, {}))


class Formatting(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(build.num(72.84), "72,8")
        self.assertEqual(build.num(-5.2), "\u22125,2")
        self.assertEqual(build.num(-0.04), "0,0")
        self.assertEqual(build.num(2.0, signed=True), "+2,0")
        self.assertEqual(build.pct(80, 0), "80\u00a0%")

    def test_points_plural(self):
        self.assertEqual(build.pts(1.9), "1,9\u00a0pt")
        self.assertEqual(build.pts(7.2), "7,2\u00a0pts")
        self.assertEqual(build.pts(-0.8, signed=True), "\u22120,8\u00a0pt")

    def test_dates(self):
        self.assertEqual(build.date_fr(dt.date(2026, 1, 1)), "1er janvier 2026")
        self.assertEqual(build.date_fr(dt.date(2026, 12, 19)), "19 décembre 2026")

    def test_value_formats(self):
        pct = {"decimales": 1}
        nombre = {"decimales": 0, "format": {"type": "nombre", "unite": "décès"}}
        self.assertEqual(build.val(pct, 72.8), "72,8\u00a0%")
        self.assertEqual(build.val(nombre, 470), "470\u00a0décès")
        self.assertEqual(build.val_pretty(pct, 80), "80\u00a0%")
        self.assertEqual(build.val_pretty(pct, 3.2), "3,2\u00a0%")
        self.assertEqual(build.delta(pct, 7.2), "7,2\u00a0pts")
        self.assertEqual(build.delta(nombre, 147), "147\u00a0décès")
        self.assertEqual(build.rate(pct, 1.8), "+1,8\u00a0pt/an")
        self.assertEqual(build.rate(nombre, -24.5), "\u221224,5\u00a0décès/an")

    def test_plural(self):
        from i18n import trn
        self.assertEqual(trn("hero.engagements", 1), "engagement listé")
        self.assertEqual(trn("hero.engagements", 2), "engagements listés")
        self.assertEqual(trn("hero.engagements", 0), "engagement listé")


IND_EMPLOI = {"id": "emploi", "decimales": 1, "depart": 2024,
              "objectif": {"type": "seuil_min", "valeur": 80, "annee": 2029}}
IND_RECETTES = {"id": "recettes", "decimales": 1, "depart": 2024,
                "objectif": {"type": "plafond_depart", "annee": 2029}}
IND_DETTE = {"id": "dette", "decimales": 1, "depart": 2024, "objectif": None}
IND_ROUTES = {"id": "routes", "decimales": 0, "depart": 2024, "reference_annee": 2019,
              "format": {"type": "nombre", "unite": "décès"},
              "objectif": {"type": "seuil_max", "valeur": 323, "annee": 2030}}
IND_INVEST = {"id": "investissement", "decimales": 1, "depart": 2024,
              "objectif": {"type": "seuil_min", "valeur": 3, "annee": None}}


class Derive(unittest.TestCase):
    def test_seuil_min(self):
        entry = {"series": {"2024": 72.3, "2025": 72.8}}
        d = build.derive(IND_EMPLOI, entry)
        self.assertEqual(d["ecart"], 7.2)
        self.assertEqual(d["annees_restantes"], 4)
        self.assertEqual(d["rythme_requis"], 1.8)
        self.assertEqual(d["rythme_observe"], 0.5)

    def test_objectif_atteint_pas_de_rythme_requis(self):
        d = build.derive(IND_EMPLOI, {"series": {"2024": 79.0, "2026": 81.0}})
        self.assertLess(d["ecart"], 0)
        self.assertNotIn("rythme_requis", d)

    def test_seuil_max_dernier_chiffre_egal_au_depart(self):
        # routes : 2025 pas encore publié, le dernier chiffre est celui de l'année de départ
        d = build.derive(IND_ROUTES, {"series": {"2019": 646, "2023": 501, "2024": 470}})
        self.assertEqual(d["ecart"], 147)
        self.assertEqual(d["annees_restantes"], 6)
        self.assertEqual(d["rythme_requis"], -24.5)  # il faut descendre : rythme négatif
        self.assertEqual(d["reference_valeur"], 646)
        self.assertNotIn("rythme_observe", d)         # un seul point depuis le départ
        self.assertNotIn("variation_depuis_depart", d)

    def test_seuil_max_atteint(self):
        d = build.derive(IND_ROUTES, {"series": {"2024": 470, "2027": 300}})
        self.assertLess(d["ecart"], 0)
        self.assertNotIn("rythme_requis", d)

    def test_objectif_sans_echeance(self):
        d = build.derive(IND_INVEST, {"series": {"2024": 3.1, "2025": 3.2}})
        self.assertEqual(d["ecart"], -0.2)
        self.assertIsNone(d["annees_restantes"])
        self.assertNotIn("rythme_requis", d)
        d = build.derive(IND_INVEST, {"series": {"2024": 2.6, "2025": 2.7}})
        self.assertEqual(d["ecart"], 0.3)
        self.assertNotIn("rythme_requis", d)  # sans échéance, pas de rythme à calculer

    def test_plafond_depart(self):
        d = build.derive(IND_RECETTES, {"series": {"2024": 49.7, "2025": 49.0}})
        self.assertEqual(d["cible"], 49.7)
        self.assertEqual(d["ecart"], -0.7)

    def test_contexte_sans_objectif(self):
        d = build.derive(IND_DETTE, {"series": {"2024": 103.9, "2025": 107.9}})
        self.assertNotIn("ecart", d)
        self.assertEqual(d["variation_depuis_depart"], 4.0)

    def test_type_inconnu(self):
        ind = dict(IND_EMPLOI, objectif={"type": "bizarre", "valeur": 1, "annee": 2030})
        with self.assertRaises(ValueError):
            build.derive(ind, {"series": {"2024": 1.0, "2025": 2.0}})


class Statut(unittest.TestCase):
    def st(self, ind, series):
        return build.derive(ind, {"series": series}).get("statut")

    def test_atteint_quand_le_dernier_chiffre_depasse_l_objectif(self):
        s = self.st(IND_EMPLOI, {"2024": 79.0, "2026": 81.0})
        self.assertEqual((s["cle"], s["famille"]), ("atteint", "ok"))
        s = self.st(IND_ROUTES, {"2024": 470, "2027": 300})   # seuil_max : en dessous = atteint
        self.assertEqual(s["cle"], "atteint")

    def test_atteint_pile_sur_l_objectif(self):
        self.assertEqual(self.st(IND_EMPLOI, {"2024": 79.0, "2026": 80.0})["cle"], "atteint")

    def test_dans_les_temps_et_en_retard_selon_la_ligne_droite(self):
        # départ 72,3 en 2024, objectif 80 en 2029 : ligne droite = 73,84 en 2025
        s = self.st(IND_EMPLOI, {"2024": 72.3, "2025": 74.0})
        self.assertEqual((s["cle"], s["famille"]), ("dans_les_temps", "ok"))
        self.assertEqual(s["ecart_ligne"], 0.2)
        self.assertIn("73,8\u00a0%", s["detail"])
        self.assertIn("0,2\u00a0pt d'avance", s["detail"])
        s = self.st(IND_EMPLOI, {"2024": 72.3, "2025": 72.8})
        self.assertEqual((s["cle"], s["famille"]), ("en_retard", "ko"))
        self.assertEqual(s["ecart_ligne"], -1.0)
        self.assertIn("1,0\u00a0pt de retard", s["detail"])

    def test_seuil_max_la_ligne_descend(self):
        # départ 470 en 2024, objectif 323 en 2030 : la ligne vaut 445,5 en 2025
        self.assertEqual(self.st(IND_ROUTES, {"2024": 470, "2025": 440})["cle"], "dans_les_temps")
        self.assertEqual(self.st(IND_ROUTES, {"2024": 470, "2025": 460})["cle"], "en_retard")

    def test_ecart_invisible_compte_comme_sur_la_ligne(self):
        # 73,84 attendu, 73,8 relevé : l'écart arrondi est nul, donc pas de « retard » invisible
        s = self.st(IND_EMPLOI, {"2024": 72.3, "2025": 73.8})
        self.assertEqual(s["cle"], "dans_les_temps")
        self.assertEqual(s["ecart_ligne"], 0.0)
        self.assertIn("sur la ligne droite", s["detail"])

    def test_pas_encore_mesurable_sans_chiffre_apres_le_depart(self):
        s = self.st(IND_ROUTES, {"2019": 646, "2024": 470})
        self.assertEqual((s["cle"], s["famille"]), ("pas_encore", "na"))
        self.assertEqual(self.st(IND_RECETTES, {"2023": 49.0, "2024": 49.7})["cle"], "pas_encore")

    def test_echeance_passee_non_atteinte_est_en_retard(self):
        s = self.st(IND_EMPLOI, {"2024": 72.3, "2029": 78.0})
        self.assertEqual(s["cle"], "en_retard")
        self.assertIn("échéance (2029) est passée", s["detail"])

    def test_objectif_sans_echeance_non_atteint(self):
        s = self.st(IND_INVEST, {"2024": 2.6, "2025": 2.7})
        self.assertEqual((s["cle"], s["famille"]), ("pas_atteint", "na"))
        self.assertEqual(self.st(IND_INVEST, {"2024": 3.1, "2025": 3.2})["cle"], "atteint")

    def test_plafond_respecte_ou_depasse(self):
        s = self.st(IND_RECETTES, {"2024": 49.7, "2025": 49.2})
        self.assertEqual((s["cle"], s["libelle"], s["famille"]), ("atteint", "Respecté", "ok"))
        s = self.st(IND_RECETTES, {"2024": 49.7, "2025": 50.1})
        self.assertEqual((s["cle"], s["libelle"], s["famille"]), ("en_retard", "Dépassé", "ko"))
        self.assertIn("0,4\u00a0pt au-dessus", s["detail"])

    def test_pas_de_statut_sans_objectif(self):
        self.assertIsNone(self.st(IND_DETTE, {"2024": 103.9, "2025": 107.9}))

    def test_le_statut_se_recalcule_quand_les_donnees_changent(self):
        avant = self.st(IND_EMPLOI, {"2024": 72.3, "2025": 72.8})
        apres = self.st(IND_EMPLOI, {"2024": 72.3, "2025": 72.8, "2026": 75.5})   # ligne 2026 = 75,38
        self.assertEqual((avant["cle"], apres["cle"]), ("en_retard", "dans_les_temps"))

    def test_chaque_statut_a_une_icone_et_un_libelle(self):
        for cle in build.FAMILLES:
            libelle, singulier, pluriel, famille = build.statut_textes(cle)
            self.assertIn(cle, build.ICONES)
            self.assertIn(famille, ("ok", "ko", "na"))
            self.assertTrue(libelle and singulier and pluriel)

    def test_pastille_porte_icone_et_mot(self):
        d = build.derive(IND_EMPLOI, {"series": {"2024": 72.3, "2025": 72.8}})
        grande = build.render_statut(d, detail=True)
        self.assertIn("<svg", grande)
        self.assertIn("En retard", grande)
        self.assertIn("1,0\u00a0pt de retard", grande)
        petite = build.render_statut(d, detail=False)
        self.assertIn("<svg", petite)
        self.assertIn("En retard", petite)
        self.assertNotIn("ligne droite", petite)
        self.assertEqual(build.render_statut({}, detail=True), "")

    def test_dernier_chiffre_colore_seulement_si_le_statut_a_une_couleur(self):
        d = build.derive(IND_EMPLOI, {"series": {"2024": 72.3, "2025": 72.8}})
        self.assertIn('class="tone-ko"', build.render_stats(IND_EMPLOI, d))
        d = build.derive(IND_EMPLOI, {"series": {"2024": 72.3, "2025": 74.0}})
        self.assertIn('class="tone-ok"', build.render_stats(IND_EMPLOI, d))
        d = build.derive(IND_ROUTES, {"series": {"2019": 646, "2024": 470}})
        self.assertNotIn("tone-", build.render_stats(IND_ROUTES, d))   # gris : pas de couleur
        d = build.derive(IND_DETTE, {"series": {"2024": 103.9, "2025": 107.9}})
        self.assertNotIn("tone-", build.render_stats(IND_DETTE, d))

    def test_resume_compte_les_statuts(self):
        objectifs = {"indicateurs": [IND_EMPLOI, IND_INVEST, IND_ROUTES, IND_DETTE]}
        derived = {
            "emploi": build.derive(IND_EMPLOI, {"series": {"2024": 72.3, "2025": 72.8}}),
            "investissement": build.derive(IND_INVEST, {"series": {"2024": 3.1, "2025": 3.2}}),
            "routes": build.derive(IND_ROUTES, {"series": {"2019": 646, "2024": 470}}),
            "dette": build.derive(IND_DETTE, {"series": {"2024": 103.9, "2025": 107.9}}),
        }
        html = build.render_statut_resume(objectifs, derived)
        self.assertIn("3 objectifs chiffrés comparés", html)     # la dette (contexte) n'est pas comptée
        self.assertIn("<strong>1</strong><span>atteint ou respecté</span>", html)
        self.assertIn("<strong>1</strong><span>en retard ou dépassé</span>", html)
        self.assertIn("<strong>1</strong><span>pas encore mesurable</span>", html)
        self.assertNotIn("dans les temps", html)                 # les statuts à zéro sont omis
        self.assertEqual(build.render_statut_resume({"indicateurs": [IND_DETTE]}, {"dette": derived["dette"]}), "")


PAYS = [
    {"code": "BE", "nom": "Belgique", "court": "BE", "wb": "BE"},
    {"code": "FR", "nom": "France", "court": "FR", "wb": "FR"},
    {"code": "NL", "nom": "Pays-Bas", "court": "NL", "wb": "NL"},
    {"code": "EU27_2020", "nom": "Union européenne", "court": "UE", "wb": "EUU", "agrege": True},
]
SRC_EMPLOI = {"jeu": "lfsa_ergan", "params": {"geo": "BE", "age": "Y20-64"}, "libelle": "Eurostat"}
SRC_WB = {"fournisseur": "worldbank", "indicateur": "MS.MIL.XPND.GD.ZS", "pays": "BE", "libelle": "Banque mondiale"}


def objectifs_comparaison(**comparaison):
    ind = {"id": "emploi", "titre": "Emploi", "sous_titre": "20-64 ans, en % de la population", "decimales": 1,
           "source": SRC_EMPLOI, "comparaison": comparaison}
    return {"depuis": 2019, "pays": PAYS, "indicateurs": [ind]}


def live(series, flags=None):
    return {"series": dict(series), "flags": flags or {}, "maj": "2026-12-10"}


class Comparaison(unittest.TestCase):
    DATA = {"emploi": {"series": {"2024": 72.3, "2025": 72.8}, "flags": {}, "maj": "2026-12-10", "origine": "api"}}
    TODAY = dt.date(2026, 12, 21)

    def test_source_pays_eurostat_ne_modifie_pas_l_original(self):
        s = build.source_pays(SRC_EMPLOI, PAYS[1])
        self.assertEqual(s["params"]["geo"], "FR")
        self.assertEqual(s["params"]["age"], "Y20-64")
        self.assertEqual(SRC_EMPLOI["params"]["geo"], "BE")

    def test_source_pays_banque_mondiale_utilise_le_code_wb(self):
        self.assertEqual(build.source_pays(SRC_WB, PAYS[3])["pays"], "EUU")
        self.assertEqual(build.source_pays(SRC_WB, PAYS[1])["pays"], "FR")

    def test_recupere_chaque_pays_et_reprend_la_serie_belge_de_la_carte(self):
        appels = []

        def fetch(source, depuis):
            appels.append(source["params"]["geo"])
            return live({2024: 1.0, 2025: 2.0, 2018: 9.9})

        comp, cache = build.resolve_comparaisons(
            objectifs_comparaison(), 2019, self.DATA, {}, self.TODAY, fetch=fetch)
        self.assertEqual(appels, ["FR", "NL", "EU27_2020"])      # pas la Belgique : sa série est déjà là
        e = comp["emploi"]
        self.assertEqual(set(e), {"BE", "FR", "NL", "EU27_2020"})
        self.assertEqual(e["BE"]["series"], {"2024": 72.3, "2025": 72.8})
        self.assertEqual(e["FR"]["origine"], "api")
        self.assertNotIn("2018", e["FR"]["series"])               # avant le début de la fenêtre
        self.assertEqual(set(cache["emploi"]), {"FR", "NL", "EU27_2020"})
        self.assertEqual(cache["emploi"]["FR"]["recupere"], "2026-12-21")

    def test_une_comparaison_en_autre_unite_recupere_aussi_la_belgique(self):
        appels = []

        def fetch(source, depuis):
            appels.append((source["params"]["geo"], source["params"]["unit"]))
            return live({2023: 4.3, 2024: 4.0, 2022: 4.6})

        obj = objectifs_comparaison(source={"jeu": "sdg_11_40", "params": {"geo": "BE", "unit": "RT"}, "libelle": "E"})
        comp, _ = build.resolve_comparaisons(obj, 2019, self.DATA, {}, self.TODAY, fetch=fetch)
        self.assertIn(("BE", "RT"), appels)
        self.assertEqual(comp["emploi"]["BE"]["series"]["2024"], 4.0)    # et non la série de la carte

    def test_panne_sur_un_pays_cache_puis_absent(self):
        def fetch(source, depuis):
            if source["params"]["geo"] in ("FR", "EU27_2020"):
                raise RuntimeError("panne")
            return live({2024: 1.0, 2025: 2.0, 2023: 0.5})

        cache = {"comparaisons": {"emploi": {"FR": {"series": {"2024": 70.0, "2025": 71.0}, "flags": {},
                                                       "maj": "2026-10-01", "recupere": "2026-12-14"}}}}
        comp, new_cache = build.resolve_comparaisons(
            objectifs_comparaison(), 2019, self.DATA, cache, self.TODAY, fetch=fetch)
        e = comp["emploi"]
        self.assertEqual(e["FR"]["origine"], "cache")
        self.assertEqual(e["FR"]["series"]["2025"], 71.0)
        self.assertNotIn("EU27_2020", e)                           # ni API ni cache : pas de valeur inventée
        self.assertEqual(e["NL"]["origine"], "api")
        self.assertIn("FR", new_cache["emploi"])                   # le cache reste conservé
        self.assertNotIn("EU27_2020", new_cache["emploi"])

    def test_un_fournisseur_en_panne_n_est_pas_interroge_indefiniment(self):
        appels = []

        def fetch(source, depuis):
            appels.append(source["pays"])
            raise RuntimeError("délai dépassé")

        obj = objectifs_comparaison()
        obj["indicateurs"][0]["source"] = SRC_WB
        comp, cache = build.resolve_comparaisons(obj, 2019, self.DATA, {}, self.TODAY, fetch=fetch)
        self.assertEqual(len(appels), build.MAX_PANNES)           # FR, NL ; DE/UE ne sont pas tentés
        self.assertEqual(set(comp["emploi"]), {"BE"})
        self.assertEqual(cache, {})

    def test_un_succes_remet_le_compteur_de_pannes_a_zero(self):
        etat = {"n": 0}

        def fetch(source, depuis):
            etat["n"] += 1
            if etat["n"] == 1:
                raise RuntimeError("une panne isolée")
            return live({2023: 1.0, 2024: 2.0, 2025: 3.0})

        comp, _ = build.resolve_comparaisons(objectifs_comparaison(), 2019, self.DATA, {}, self.TODAY, fetch=fetch)
        self.assertEqual(set(comp["emploi"]), {"BE", "NL", "EU27_2020"})   # FR a échoué, les autres passent

    def test_hors_ligne_n_appelle_rien_et_lit_le_cache(self):
        def fetch(source, depuis):
            raise AssertionError("aucun appel attendu")

        cache = {"comparaisons": {"emploi": {"NL": {"series": {"2024": 80.0, "2025": 81.0}, "flags": {},
                                                       "maj": None, "recupere": "2026-12-14"}}}}
        comp, _ = build.resolve_comparaisons(
            objectifs_comparaison(), 2019, self.DATA, cache, self.TODAY, fetch=fetch, offline=True)
        self.assertEqual(set(comp["emploi"]), {"BE", "NL"})

    def test_indicateur_sans_cle_comparaison_n_est_pas_compare(self):
        obj = objectifs_comparaison()
        del obj["indicateurs"][0]["comparaison"]
        comp, cache = build.resolve_comparaisons(obj, 2019, self.DATA, {}, self.TODAY, fetch=lambda s, d: live({}))
        self.assertEqual((comp, cache), ({}, {}))

    def _pays(self, **series_par_code):
        entries = {code: {"series": ser, "flags": {}, "origine": "api"} for code, ser in series_par_code.items()}
        return build.pays_disponibles({"pays": PAYS}, entries)

    def test_pays_disponibles_suit_l_ordre_de_la_configuration(self):
        pays = self._pays(EU27_2020={"2024": 1.0}, BE={"2024": 2.0}, FR={})
        self.assertEqual([p["code"] for p in pays], ["BE", "EU27_2020"])    # FR : série vide, ignorée
        self.assertEqual(pays[0]["series"], {2024: 2.0})

    def test_pas_de_graphique_sans_belgique_ou_avec_un_seul_pays(self):
        ind = objectifs_comparaison()["indicateurs"][0]
        self.assertEqual(build.render_comparaison(ind, self._pays(BE={"2024": 1.0})), "")
        self.assertEqual(build.render_comparaison(ind, self._pays(FR={"2024": 1.0}, NL={"2024": 2.0})), "")

    def test_rendu_legende_tableau_et_notes(self):
        obj = objectifs_comparaison(note="Mise en garde propre à l'indicateur.")
        ind = obj["indicateurs"][0]
        entries = {
            "BE": {"series": {"2024": 72.3, "2025": 72.8}, "flags": {}, "origine": "api"},
            "FR": {"series": {"2024": 75.0, "2025": 75.4}, "flags": {"2024": "bd"}, "origine": "api"},
            "NL": {"series": {"2024": 83.0}, "flags": {}, "origine": "cache"},
            "EU27_2020": {"series": {"2024": 76.0, "2025": 76.1}, "flags": {}, "origine": "api"},
        }
        html = build.render_comparaison(ind, build.pays_disponibles(obj, entries))
        self.assertIn('data-compare="emploi"', html)
        self.assertIn("Et chez nos voisins ?", html)
        self.assertIn("<th>Union européenne</th>", html)
        self.assertIn("<td>—</td>", html)                       # NL n'a pas de chiffre 2025
        self.assertIn("<td>75,0\u00a0%<sup", html)               # le drapeau « rupture de série » est signalé
        self.assertIn("b : rupture de série.", html)
        self.assertNotIn("d : ", html)                          # « d » (définition différente) n'est pas un drapeau connu
        self.assertIn("États membres, agrégat calculé par la source", html)
        self.assertIn("pas publié leur dernier chiffre à la même date", html)
        self.assertIn("Mise en garde propre", html)
        self.assertIn(build.esc("pour Pays-Bas, l'API n'a pas répondu"), html)   # origine « cache » annoncée, pas cachée
        self.assertIn("lfsa_ergan", html)

    def test_unite_de_la_comparaison_dans_le_tableau(self):
        obj = objectifs_comparaison(titre="Décès pour 100 000 habitants", decimales=1,
                                    format={"type": "nombre", "unite": "pour 100 000 hab."})
        ind = obj["indicateurs"][0]
        entries = {"BE": {"series": {"2024": 4.0}, "flags": {}, "origine": "api"},
                   "FR": {"series": {"2024": 4.6}, "flags": {}, "origine": "api"}}
        html = build.render_comparaison(ind, build.pays_disponibles(obj, entries))
        self.assertIn("<td>4,0</td>", html)                    # pas de « % » ni d'unité répétée dans chaque cellule
        self.assertIn("Décès pour 100 000 habitants", html)

    def test_charge_utile_js_ne_contient_la_comparaison_que_si_elle_s_affiche(self):
        obj = objectifs_comparaison()
        derived = {"emploi": build.derive(obj["indicateurs"][0], self.DATA["emploi"])}
        comps = {"emploi": {"BE": dict(self.DATA["emploi"]),
                            "FR": {"series": {"2024": 75.0, "2025": 75.4}, "flags": {}, "origine": "api"}}}
        item = build.js_payload(obj, self.DATA, derived, comps)["indicateurs"][0]
        self.assertEqual([p["court"] for p in item["comparaison"]["pays"]], ["BE", "FR"])
        self.assertEqual(item["comparaison"]["pays"][1]["serie"], [[2024, 75.0], [2025, 75.4]])
        self.assertEqual(item["comparaison"]["format"], {"type": "pct"})
        self.assertIsNone(build.js_payload(obj, self.DATA, derived, {"emploi": {"BE": dict(self.DATA["emploi"])}})["indicateurs"][0]["comparaison"])
        self.assertIsNone(build.js_payload(obj, self.DATA, derived)["indicateurs"][0]["comparaison"])

    def test_configuration_des_pays(self):
        cfg = build.load_json(ROOT / "objectifs.json")
        pays = cfg["pays"]
        self.assertEqual(pays[0]["code"], "BE")                      # la Belgique d'abord : c'est elle qu'on regarde
        self.assertEqual(len({p["code"] for p in pays}), len(pays))
        self.assertEqual(len({p["court"] for p in pays}), len(pays))
        for p in pays:
            self.assertTrue(all(p.get(k) for k in ("code", "nom", "court", "wb")))
        self.assertTrue(next(p for p in pays if p["code"] == "EU27_2020")["agrege"])
        self.assertLessEqual(len([p for p in pays if not p.get("agrege")]), 4)   # 4 teintes validées au maximum
        for ind in cfg["indicateurs"]:
            comp = ind.get("comparaison")
            if comp and comp.get("source"):
                self.assertTrue(comp["source"]["libelle"])
                self.assertIn("geo", comp["source"]["params"])
            if comp and comp.get("format"):
                self.assertIn(comp["format"]["type"], ("pct", "nombre"))


class Rendering(unittest.TestCase):
    def test_stats_objectif_atteint(self):
        d = build.derive(IND_INVEST, {"series": {"2024": 3.1, "2025": 3.2}})
        html = build.render_stats(IND_INVEST, d)
        self.assertIn("atteint", html)
        self.assertIn("marge 0,2\u00a0pt", html)
        self.assertIn("Départ (2024)", html)

    def test_stats_reference_quand_dernier_chiffre_est_le_depart(self):
        d = build.derive(IND_ROUTES, {"series": {"2019": 646, "2024": 470}})
        html = build.render_stats(IND_ROUTES, d)
        self.assertIn("Référence (2019)", html)
        self.assertIn("646\u00a0décès", html)
        self.assertIn("Reste à parcourir", html)
        self.assertIn("147\u00a0décès", html)

    def test_pace_negative_for_seuil_max(self):
        d = build.derive(IND_ROUTES, {"series": {"2019": 646, "2024": 470}})
        self.assertIn("\u221224,5\u00a0décès/an", build.render_pace(IND_ROUTES, d))
        d = build.derive(IND_INVEST, {"series": {"2024": 2.6, "2025": 2.7}})
        self.assertEqual(build.render_pace(IND_INVEST, d), "")

    def test_objective_labels(self):
        d = build.derive(IND_EMPLOI, {"series": {"2024": 72.3, "2025": 72.8}})
        self.assertEqual(build.objective_label(IND_EMPLOI, d), "Objectif : 80\u00a0% en 2029")
        d = build.derive(IND_INVEST, {"series": {"2024": 3.1, "2025": 3.2}})
        self.assertEqual(build.objective_label(IND_INVEST, d), "Objectif : 3\u00a0% (sans échéance)")
        d = build.derive(IND_RECETTES, {"series": {"2024": 49.7, "2025": 49.0}})
        self.assertEqual(build.objective_label(IND_RECETTES, d), "Niveau de 2024 : 49,7\u00a0%")

    def test_measure_states(self):
        today = dt.date(2026, 12, 20)
        st = lambda **kw: build.mesure_state(kw, today)
        self.assertEqual(st(statut="constate"), "constate")
        self.assertEqual(st(statut="adopte", echeance="2027-01-01"), "adopte")
        self.assertEqual(st(statut="voir_carte"), "carte")
        self.assertEqual(st(statut="a_verifier", echeance=None), "sans_date")
        self.assertEqual(st(statut="a_verifier", echeance="2026-12-31"), "avenir")
        self.assertEqual(st(statut="a_verifier", echeance="2026-01-01"), "a_confirmer")
        self.assertEqual(st(statut="en_cours", echeance="2025-12-31"), "en_cours")

    def _mesure(self, id_, echeance, statut="a_verifier", **kw):
        return dict({"id": id_, "titre": id_.upper(), "page": "p. 1", "echeance": echeance,
                     "echeance_texte": echeance or "sans date", "statut": statut}, **kw)

    def test_timeline_orders_by_date_with_today_marker(self):
        cfg = {"mesures": [self._mesure("futur", "2027-01-01"), self._mesure("passe", "2026-03-01"),
                           self._mesure("sans", None)]}
        html, counts = build.render_timeline(cfg, dt.date(2026, 12, 20))
        order = [html.index(x) for x in ('id="m-passe"', "Aujourd'hui", 'id="m-futur"', 'id="m-sans"')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(html.count('class="tl-today"'), 1)
        self.assertIn(">2026<", html)
        self.assertIn(">2027<", html)
        self.assertIn("Sans échéance précisée", html)
        self.assertEqual((counts["a_confirmer"], counts["avenir"], counts["sans_date"]), (1, 1, 1))

    def test_timeline_today_marker_when_everything_is_past_or_future(self):
        past = {"mesures": [self._mesure("a", "2025-06-01")]}
        html, _ = build.render_timeline(past, dt.date(2026, 12, 20))
        self.assertLess(html.index('id="m-a"'), html.index("Aujourd'hui"))
        future = {"mesures": [self._mesure("b", "2030-06-01")]}
        html, _ = build.render_timeline(future, dt.date(2026, 12, 20))
        self.assertLess(html.index("Aujourd'hui"), html.index('id="m-b"'))

    def test_timeline_explains_unconfirmed_past_deadlines(self):
        cfg = {"mesures": [self._mesure("x", "2025-12-31"), self._mesure("y", "2025-12-31", statut="constate",
               sources=[{"titre": "S", "url": "https://example.org"}])]}
        html, _ = build.render_timeline(cfg, dt.date(2026, 12, 20))
        self.assertEqual(html.count(build.esc(build.note_a_confirmer())), 1)   # seulement pour la mesure non vérifiée
        self.assertIn('data-state="constate"', html)

    def test_filters_show_only_used_states_with_counts(self):
        html = build.render_filters({k: 0 for k in build.STATES} | {"constate": 4, "avenir": 10})
        self.assertIn('data-filter="constate"', html)
        self.assertIn('data-filter="avenir"', html)
        self.assertNotIn('data-filter="adopte"', html)
        self.assertIn('class="n">10<', html)

    def test_summary_sentence(self):
        self.assertEqual(build.mesures_resume(24, "20 décembre 2026"),
                         "24 engagements listés, statuts vérifiés le 20 décembre 2026.")

    def test_banner(self):
        site = {"bandeau": {"titre": "T.", "texte": "Texte <b>", "sources": [{"titre": "S", "url": "https://x.org"}]}}
        html = build.render_banner(site)
        self.assertIn("Texte &lt;b&gt;", html)   # échappé
        self.assertIn('href="https://x.org"', html)
        self.assertEqual(build.render_banner({}), "")

    def test_social_tags_use_absolute_urls_and_the_preview_image(self):
        site = {"marque": "GovMonitor", "titre": "Titre <1>", "sous_titre": "Sous-titre.", "url": "https://exemple.org/"}
        tags = build.render_social(site, apercu_existe=True)
        self.assertIn('<link rel="canonical" href="https://exemple.org/">', tags)
        self.assertIn('<meta property="og:image" content="https://exemple.org/apercu.png">', tags)
        self.assertIn('<meta property="og:image:width" content="1200">', tags)
        self.assertIn('<meta property="og:image:height" content="630">', tags)
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', tags)
        self.assertIn("Titre &lt;1&gt;", tags)  # échappé
        self.assertIn('content="summary"', build.render_social(site, apercu_existe=False))
        self.assertNotIn("og:image", build.render_social(site, apercu_existe=False))
        self.assertEqual(build.render_social({"marque": "M", "titre": "T", "sous_titre": "S"}), "")  # sans url : rien

    def test_footer_mentions_the_audience_measure_only_when_enabled(self):
        base = {"editeur": "Éditeur"}
        self.assertNotIn("GoatCounter", build.render_footer(base))
        self.assertIn("sans cookie", build.render_footer({**base, "goatcounter": "govmonitor"}))

    def test_sparkline_is_fixed_size_and_ends_on_last_point(self):
        svg = build.sparkline({"series": {"2023": 1.0, "2024": 2.0, "2025": 1.5}})
        self.assertIn('viewBox="0 0 132 34"', svg)
        self.assertEqual(svg.count("<circle"), 1)


class Fallbacks(unittest.TestCase):
    SEED = {"recupere": "2026-12-19", "indicateurs": {
        "a": {"series": {"2018": 1.0, "2019": 2.0, "2020": 3.0}, "flags": {}, "maj": "2026-10-01"}}}
    INDS = [{"id": "a", "source": {"jeu": "x", "params": {}}}]
    TODAY = dt.date(2026, 12, 20)

    def test_live_wins_and_is_cached(self):
        live = {"series": {2019: 5.0, 2020: 6.0, 2021: 7.0}, "flags": {2021: "p"}, "maj": "2026-12-01"}
        data, cache, fb = build.resolve_data(self.INDS, 2019, self.SEED, {}, self.TODAY, fetch=lambda *a: live)
        self.assertEqual(data["a"]["origine"], "api")
        self.assertEqual(data["a"]["series"]["2021"], 7.0)
        self.assertEqual(cache["indicateurs"]["a"]["recupere"], "2026-12-20")
        self.assertEqual(fb, [])

    def failing(self, *a):
        raise RuntimeError("503")

    def test_cache_then_seed(self):
        cache = {"indicateurs": {"a": {"series": {"2019": 9.0, "2020": 9.5}, "flags": {}, "maj": "x", "recupere": "2026-11-01"}}}
        data, new_cache, fb = build.resolve_data(self.INDS, 2019, self.SEED, cache, self.TODAY, fetch=self.failing)
        self.assertEqual(data["a"]["origine"], "cache")
        self.assertEqual(new_cache["indicateurs"]["a"], cache["indicateurs"]["a"])  # cache conservé tel quel
        self.assertEqual(fb, ["a"])
        data, _, _ = build.resolve_data(self.INDS, 2019, self.SEED, {}, self.TODAY, fetch=self.failing)
        self.assertEqual(data["a"]["origine"], "seed")
        self.assertNotIn("2018", data["a"]["series"])  # fenêtre commune appliquée

    def test_offline_never_calls_fetch(self):
        def boom(*a):
            raise AssertionError("ne doit pas être appelé")
        data, _, _ = build.resolve_data(self.INDS, 2019, self.SEED, {}, self.TODAY, fetch=boom, offline=True)
        self.assertEqual(data["a"]["origine"], "seed")


class FetchLive(unittest.TestCase):
    def test_retries_then_parses(self):
        payload = json.dumps(jsonstat({"2023": 0, "2024": 1, "2025": 2}, {"0": 1.0, "1": 2.0, "2": 3.0})).encode()
        calls = []

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return payload

        def opener(request, timeout):
            calls.append(request.full_url)
            if len(calls) == 1:
                raise TimeoutError("lent")
            return Resp()

        original = build.time.sleep
        build.time.sleep = lambda s: None
        try:
            out = build.fetch_live({"jeu": "lfsa_ergan", "params": {"geo": "BE"}}, 2019, opener=opener)
        finally:
            build.time.sleep = original
        self.assertEqual(len(calls), 2)
        self.assertIn("lfsa_ergan", calls[0])
        self.assertIn("sinceTimePeriod=2019", calls[0])
        self.assertEqual(out["series"][2025], 3.0)


class WorldBank(unittest.TestCase):
    PAYLOAD = [
        {"page": 1, "pages": 1, "per_page": 200, "total": 4, "lastupdated": "2026-12-16"},
        [
            {"date": "2025", "value": 2.0088938712},
            {"date": "2024", "value": 1.2760212539},
            {"date": "2023", "value": None},          # année sans valeur : ignorée
            {"date": "2022", "value": 1.1670931399},
        ],
    ]

    def test_parse_keeps_values_and_update_date(self):
        out = build.parse_worldbank(self.PAYLOAD)
        self.assertEqual(out["series"], {2025: 2.0089, 2024: 1.276, 2022: 1.1671})
        self.assertEqual(out["flags"], {})
        self.assertEqual(out["maj"], "2026-12-16")

    def test_parse_rejects_error_answers(self):
        erreur = [{"message": [{"id": "120", "key": "Invalid value", "value": "paramètre invalide"}]}]
        for mauvais in (erreur, [], {"a": 1}, [{"lastupdated": "x"}, None], [{"lastupdated": "x"}, [{"date": "2024", "value": None}]]):
            with self.assertRaises(ValueError):
                build.parse_worldbank(mauvais)

    def test_fetch_live_calls_the_world_bank_api(self):
        calls = []

        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(WorldBank.PAYLOAD).encode()

        def opener(request, timeout):
            calls.append(request.full_url)
            return Resp()

        source = {"fournisseur": "worldbank", "indicateur": "MS.MIL.XPND.GD.ZS", "pays": "BE"}
        out = build.fetch_live(source, 2019, opener=opener)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].startswith("https://api.worldbank.org/v2/country/BE/indicator/MS.MIL.XPND.GD.ZS?"))
        self.assertIn("format=json", calls[0])
        self.assertIn("date=2019:", calls[0])
        self.assertEqual(out["series"][2025], 2.0089)

    def test_source_ref_and_origin_note_name_the_right_provider(self):
        wb = {"fournisseur": "worldbank", "indicateur": "MS.MIL.XPND.GD.ZS", "pays": "BE"}
        eu = {"jeu": "lfsa_ergan", "params": {}}
        self.assertEqual(build.source_ref(wb)[0], "MS.MIL.XPND.GD.ZS")
        self.assertIn("worldbank.org", build.source_ref(wb)[1])
        self.assertEqual(build.source_ref(eu)[0], "lfsa_ergan")
        self.assertIn("eurostat", build.source_ref(eu)[1])
        entry = {"origine": "api", "maj": "2026-12-16"}
        self.assertIn("par la Banque mondiale le 16 décembre 2026", build.origin_note(entry, wb))
        self.assertIn("par Eurostat le 16 décembre 2026", build.origin_note(entry, eu))


class Config(unittest.TestCase):
    """Garde-fous sur les fichiers de configuration versionnés."""

    @classmethod
    def setUpClass(cls):
        cls.obj = build.load_json(ROOT / "objectifs.json")
        cls.mes = build.load_json(ROOT / "mesures.json")
        cls.seed = build.load_json(ROOT / "seed.json")

    def test_seed_covers_every_indicator_and_window(self):
        for ind in self.obj["indicateurs"]:
            series = self.seed["indicateurs"][ind["id"]]["series"]
            self.assertTrue(all(int(y) >= self.obj["depuis"] for y in series), ind["id"])
            self.assertIn(str(ind["depart"]), series, ind["id"])
            if ind.get("reference_annee"):
                self.assertIn(str(ind["reference_annee"]), series, ind["id"])

    def test_indicators_are_well_formed(self):
        themes = {t["id"] for t in self.obj["themes"]}
        ids = [i["id"] for i in self.obj["indicateurs"]]
        self.assertEqual(len(ids), len(set(ids)))
        for ind in self.obj["indicateurs"]:
            self.assertIn(ind["theme"], themes, ind["id"])
            self.assertIn(ind.get("format", {"type": "pct"})["type"], ("pct", "nombre"), ind["id"])
            if ind.get("format", {}).get("type") == "nombre":
                self.assertTrue(ind["format"]["unite"], ind["id"])
            if ind["objectif"]:
                self.assertIn(ind["objectif"]["type"], ("seuil_min", "seuil_max", "plafond_depart"), ind["id"])
            else:
                self.assertTrue(ind.get("contexte"), ind["id"])  # sans objectif : carte de contexte

    def test_every_objective_has_a_page_and_quote(self):
        for ind in self.obj["indicateurs"]:
            if ind["objectif"]:
                self.assertTrue(ind["objectif"]["page"].startswith("p. "))
                self.assertTrue(ind["objectif"]["citation"])
                self.assertLess(len(ind["objectif"]["citation"].split()), 16)  # citations courtes

    def test_verified_measures_have_sources(self):
        for m in self.mes["mesures"]:
            if m["statut"] in ("constate", "adopte", "en_cours"):
                self.assertTrue(m["sources"], m["id"])
                self.assertTrue(all(s["url"].startswith("https://") for s in m["sources"]), m["id"])

    def test_measures_are_well_formed(self):
        statuts = {"constate", "adopte", "en_cours", "a_verifier", "voir_carte"}
        for m in self.mes["mesures"]:
            self.assertIn(m["statut"], statuts, m["id"])
            self.assertTrue(m["page"].startswith("p. "), m["id"])
            self.assertTrue(m["echeance_texte"], m["id"])
            if m.get("echeance"):
                dt.date.fromisoformat(m["echeance"])

    def test_measure_ids_unique_and_anchors_exist(self):
        ids = [m["id"] for m in self.mes["mesures"]]
        self.assertEqual(len(ids), len(set(ids)))
        cards = {i["id"] for i in self.obj["indicateurs"]}
        for m in self.mes["mesures"]:
            if m["statut"] == "voir_carte":
                self.assertIn(m["ancre"], cards)

    def test_site_config_has_brand_and_title(self):
        site = build.load_json(ROOT / "site.json")
        for key in ("marque", "titre", "sous_titre", "editeur"):
            self.assertTrue(site[key], key)


class FullBuild(unittest.TestCase):
    def test_offline_build_is_complete(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rc = build.main(["--offline", "--today", "2026-12-19", "--out", tmp, "--cache", str(Path(tmp) / "pas-de-cache.json")])
            self.assertEqual(rc, 0)
            page = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            data = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))
        self.assertNotIn("%%", page)  # aucun gabarit non remplacé
        needles = (
            "GovMonitor", "72,8\u00a0%", "80\u00a0%", "\u22125,2\u00a0%", "49,2\u00a0%", "108,1\u00a0%",
            "1,8\u00a0pt/an", "3,2\u00a0%", "470\u00a0décès", "147\u00a0décès", "\u221224,5\u00a0décès/an",
            "Objectif : 323\u00a0décès en 2030", "Référence (2019)", "atteint",
        )
        for needle in needles:
            self.assertIn(needle, page)
        cles = [i["id"] for i in build.load_json(ROOT / "objectifs.json")["indicateurs"]]
        self.assertIn("defense", cles)
        for key in cles:
            self.assertIn(f'id="{key}"', page)   # carte
            self.assertIn(f'href="#{key}"', page)  # tuile de la vue d'ensemble
        self.assertEqual(page.count('class="spark"'), len(cles))
        # la carte « défense » vient de la Banque mondiale, pas d'Eurostat
        self.assertIn("MS.MIL.XPND.GD.ZS", page)
        self.assertIn("data.worldbank.org/indicator/MS.MIL.XPND.GD.ZS?locations=BE", page)
        libelle = next(i for i in build.load_json(ROOT / "objectifs.json")["indicateurs"] if i["id"] == "defense")["objectif"]["libelle"]
        self.assertIn(build.esc(libelle), page.replace("\u00a0", " "))
        # chaque objectif chiffré affiche sa pastille sur la tuile et sur la carte, et le bandeau les compte
        avec_objectif = [i for i in build.load_json(ROOT / "objectifs.json")["indicateurs"] if i.get("objectif")]
        self.assertEqual(page.count('class="statut mini'), len(avec_objectif) + len(
            {d["calculs"]["statut"]["cle"] for d in data["indicateurs"].values() if "statut" in d["calculs"]}))
        self.assertEqual(page.count('<div class="statut st-'), len(avec_objectif))
        self.assertIn('class="statut-resume"', page)
        self.assertIn("Pastilles « atteint », « dans les temps », « en retard »", page)
        self.assertNotIn("statut", data["indicateurs"]["dette"]["calculs"])
        self.assertEqual(data["indicateurs"]["emploi"]["origine"], "seed")
        self.assertEqual(data["indicateurs"]["routes"]["calculs"]["ecart"], 147)

    def test_goatcounter_and_social_preview_in_the_built_page(self):
        import struct
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            build.main(["--offline", "--today", "2026-12-19", "--out", tmp, "--cache", str(Path(tmp) / "pas-de-cache.json")])
            page = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            image = (Path(tmp) / "apercu.png").read_bytes()
        self.assertIn('<script data-goatcounter="https://govmonitor.goatcounter.com/count" '
                      'async src="//gc.zgo.at/count.js"></script>', page)
        self.assertIn('<meta property="og:image" content="https://govmonitor.netlify.app/apercu.png">', page)
        self.assertIn('<link rel="canonical" href="https://govmonitor.netlify.app/">', page)
        self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
        largeur, hauteur = struct.unpack(">II", image[16:24])   # en-tête IHDR
        self.assertEqual((largeur, hauteur), (1200, 630))
        self.assertLess(len(image), 1_000_000)  # reste léger pour les partages

    def test_build_avec_comparaison_dans_le_cache(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cache = {"indicateurs": {}, "comparaisons": {"emploi": {
                "FR": {"series": {"2024": 75.0, "2025": 75.4}, "flags": {}, "maj": "2026-12-10", "recupere": "2026-12-21"},
                "NL": {"series": {"2024": 83.0, "2025": 83.2}, "flags": {}, "maj": "2026-12-10", "recupere": "2026-12-21"}}}}
            cache_path = Path(tmp) / "cache.json"
            cache_path.write_text(json.dumps(cache), encoding="utf-8")
            rc = build.main(["--offline", "--today", "2026-12-21", "--out", tmp, "--cache", str(cache_path)])
            self.assertEqual(rc, 0)
            page = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            data = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))
        self.assertEqual(page.count('class="compare"'), 1)                 # seul l'emploi a des voisins dans ce cache
        self.assertEqual(page.count('data-compare="'), 1)
        self.assertIn("Pays-Bas", page)
        raw = page.split('id="data">', 1)[1].split("</script>", 1)[0]
        by_id = {i["id"]: i for i in json.loads(raw)["indicateurs"]}
        self.assertEqual([p["court"] for p in by_id["emploi"]["comparaison"]["pays"]], ["BE", "FR", "NL"])
        self.assertIsNone(by_id["deficit"]["comparaison"])
        self.assertEqual(set(data["comparaisons"]["emploi"]), {"BE", "FR", "NL"})
        self.assertEqual(data["comparaisons"]["emploi"]["FR"]["series"]["2025"], 75.4)
        self.assertNotIn("%%", page)

    def test_payload_for_charts(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            build.main(["--offline", "--today", "2026-12-19", "--out", tmp, "--cache", str(Path(tmp) / "pas-de-cache.json")])
            page = (Path(tmp) / "index.html").read_text(encoding="utf-8")
        raw = page.split('id="data">', 1)[1].split("</script>", 1)[0]
        payload = json.loads(raw)
        by_id = {i["id"]: i for i in payload["indicateurs"]}
        self.assertEqual(by_id["routes"]["format"], {"type": "nombre", "unite": "décès"})
        self.assertEqual(by_id["routes"]["objectif"]["valeur"], 323)
        self.assertEqual(by_id["recettes"]["objectif"]["libelle_ecart"], "Écart au niveau de départ")
        self.assertEqual(by_id["emploi"]["objectif"]["libelle_ecart"], "Écart à l'objectif")
        self.assertIsNone(by_id["dette"]["objectif"])
        self.assertEqual(by_id["emploi"]["serie"][-1][:2], [2025, 72.8])


class Traduction(unittest.TestCase):
    """Catalogue de l'interface (i18n.py) et traduction du contenu (traduction_nl.json)."""

    @classmethod
    def setUpClass(cls):
        cls.obj = build.load_json(ROOT / "objectifs.json")
        cls.mes = build.load_json(ROOT / "mesures.json")
        cls.site = build.load_json(ROOT / "site.json")
        cls.nl = build.load_json(ROOT / "traduction_nl.json")

    def tearDown(self):
        i18n.set_lang("fr")

    def test_chaque_cle_existe_dans_les_deux_langues_avec_les_memes_parametres(self):
        import string
        champs = lambda t: sorted(n for _, n, _, _ in string.Formatter().parse(t) if n)  # noqa: E731
        for cle, textes in i18n.UI.items():
            self.assertEqual(set(textes), set(i18n.LANGS), cle)
            self.assertEqual(champs(textes["fr"]), champs(textes["nl"]), cle)
            if cle != "methode.langue":   # seule entrée vide en français : la note sur la langue des sources
                self.assertTrue(textes["fr"].strip() and textes["nl"].strip(), cle)

    def test_les_cles_utilisees_par_le_code_existent(self):
        import re
        code = (ROOT / "build.py").read_text(encoding="utf-8") + (ROOT / "page.html").read_text(encoding="utf-8")
        directes = re.findall(r"\btr\(\s*[\"\']([a-z_.]+)[\"\']", code) + re.findall(r"%%T:([a-z_.]+)%%", code)
        for cle in directes:
            if not cle.endswith("."):   # « flag. » + lettre : clés construites, vérifiées plus bas
                self.assertIn(cle, i18n.UI)
        for cle in re.findall(r"\btrn\(\s*[\"\']([a-z_.]+)[\"\']", code):
            self.assertIn(cle + ".one", i18n.UI)
            self.assertIn(cle + ".other", i18n.UI)
        for cle in build.FAMILLES:
            for suffixe in ("libelle", "un", "many"):
                self.assertIn(f"statut.{cle}.{suffixe}", i18n.UI)
        for cle in build.STATES:
            self.assertIn(f"state.{cle}", i18n.UI)
            self.assertIn(f"state.{cle}.sens", i18n.UI)
        for cle in build.FLAGS:
            self.assertIn(f"flag.{cle}", i18n.UI)
        for cle in build.FOURNISSEURS:
            self.assertIn(f"fournisseur.{cle}", i18n.UI)

    def test_mois_complets(self):
        for langue in i18n.LANGS:
            self.assertEqual(len(i18n.MOIS[langue]), 12)

    def test_traduction_des_indicateurs_complete(self):
        t = self.nl["indicateurs"]
        self.assertEqual(set(t), {i["id"] for i in self.obj["indicateurs"]})
        for ind in self.obj["indicateurs"]:
            n = t[ind["id"]]
            for cle in ("titre", "sous_titre"):
                self.assertTrue(n.get(cle), (ind["id"], cle))
            self.assertTrue(n["source"]["libelle"], ind["id"])
            self.assertEqual(len(n["limites"]), len(ind["limites"]), ind["id"])
            if ind.get("objectif"):
                self.assertTrue(n["objectif"]["libelle"], ind["id"])
            if ind.get("note_contexte"):
                self.assertTrue(n["note_contexte"], ind["id"])
            if ind.get("format"):
                self.assertTrue(n["format"]["unite"], ind["id"])
            cmp_fr, cmp_nl = ind.get("comparaison") or {}, n.get("comparaison") or {}
            for cle in ("titre", "note"):
                self.assertEqual(bool(cmp_fr.get(cle)), bool(cmp_nl.get(cle)), (ind["id"], cle))
            if cmp_fr.get("format"):
                self.assertTrue(cmp_nl["format"]["unite"], ind["id"])
            if cmp_fr.get("source"):
                self.assertTrue(cmp_nl["source"]["libelle"], ind["id"])

    def test_traduction_ne_contient_que_des_cles_connues(self):
        autorises = {"titre", "sous_titre", "source", "objectif", "limites", "format", "note_contexte", "comparaison"}
        for cle, n in self.nl["indicateurs"].items():
            self.assertLessEqual(set(n), autorises, cle)
            self.assertLessEqual(set(n.get("objectif", {})), {"libelle"}, cle)
            self.assertLessEqual(set(n.get("source", {})), {"libelle"}, cle)
            self.assertLessEqual(set(n.get("format", {})), {"unite"}, cle)
            self.assertLessEqual(set(n.get("comparaison", {})), {"titre", "note", "format", "source"}, cle)

    def test_traduction_des_mesures_complete(self):
        t = self.nl["mesures"]
        self.assertEqual(set(t), {m["id"] for m in self.mes["mesures"]})
        for m in self.mes["mesures"]:
            n = t[m["id"]]
            self.assertTrue(n["titre"] and n["echeance_texte"], m["id"])
            self.assertEqual(bool(m.get("resume")), bool(n.get("resume")), m["id"])
            if "sources_titres" in n:   # facultatif : les noms de médias gardent leur nom d'origine
                self.assertEqual(len(n["sources_titres"]), len(m.get("sources", [])), m["id"])
            self.assertLessEqual(set(n), {"titre", "echeance_texte", "resume", "sources_titres"}, m["id"])

    def test_traduction_des_pays_themes_et_site(self):
        self.assertEqual(set(self.nl["pays"]), {p["code"] for p in self.obj["pays"]})
        for p in self.nl["pays"].values():
            self.assertTrue(p["nom"] and p["court"])
        self.assertEqual(set(self.nl["themes"]), {t["id"] for t in self.obj["themes"]})
        self.assertTrue(self.nl["site"]["titre"] and self.nl["site"]["sous_titre"])
        self.assertTrue(self.nl["site"]["bandeau"]["titre"] and self.nl["site"]["bandeau"]["texte"])

    def test_chaque_pays_a_une_classe_de_couleur(self):
        for p in self.obj["pays"]:
            self.assertEqual(build.classe_pays(p), p["classe"])
        self.assertEqual(len({p["classe"] for p in self.obj["pays"]}), len(self.obj["pays"]))

    def test_localiser_francais_inchange_et_neerlandais_sans_effet_de_bord(self):
        avant = json.dumps([self.obj, self.mes, self.site], sort_keys=True)
        o, m, s = build.localiser(self.obj, self.mes, self.site, "fr", {"nl": self.nl})
        self.assertIs(o, self.obj)
        o, m, s = build.localiser(self.obj, self.mes, self.site, "nl", {"nl": self.nl})
        self.assertEqual(json.dumps([self.obj, self.mes, self.site], sort_keys=True), avant)
        self.assertEqual(o["themes"][0]["nom"], "Werkgelegenheid")
        ind = {i["id"]: i for i in o["indicateurs"]}
        self.assertEqual(ind["routes"]["format"]["unite"], "doden")
        self.assertEqual(ind["routes"]["source"]["params"]["unit"], "NR")           # le reste est conservé
        self.assertEqual(ind["emploi"]["objectif"]["citation"], "atteindre 80 % d'ici à 2029")   # citation : version française
        self.assertEqual(ind["emploi"]["objectif"]["valeur"], 80)
        self.assertEqual(ind["routes"]["comparaison"]["source"]["params"]["unit"], "RT")
        self.assertEqual({p["code"]: p["court"] for p in o["pays"]}["EU27_2020"], "EU")
        mes = {x["id"]: x for x in m["mesures"]}
        self.assertEqual(mes["plus-values"]["sources"][1]["titre"], "FOD Financiën")
        self.assertEqual(mes["plus-values"]["sources"][1]["url"], self.mes["mesures"][0]["sources"][1]["url"])
        self.assertEqual(s["url"], self.site["url"])
        self.assertEqual(s["bandeau"]["sources"], self.site["bandeau"]["sources"])

    def test_fusion(self):
        base = {"a": {"x": 1, "y": 2}, "l": [1, 2], "n": None}
        self.assertEqual(build.fusion(base, {"a": {"y": 3}, "l": [9], "n": {"k": 1}}),
                         {"a": {"x": 1, "y": 3}, "l": [9], "n": {"k": 1}})
        self.assertEqual(base["a"]["y"], 2)

    def test_formats_neerlandais(self):
        i18n.set_lang("nl")
        self.assertEqual(build.date_fr(dt.date(2026, 1, 1)), "1 januari 2026")
        self.assertEqual(build.date_fr(dt.date(2026, 12, 19)), "19 december 2026")
        pct = {"decimales": 1}
        nombre = {"decimales": 0, "format": {"type": "nombre", "unite": "doden"}}
        self.assertEqual(build.pts(1.0), "1,0\u00a0ppt")
        self.assertEqual(build.pts(2.5), "2,5\u00a0ppt")
        self.assertEqual(build.rate(pct, 1.8), "+1,8\u00a0ppt/jaar")
        self.assertEqual(build.rate(nombre, -24.5), "\u221224,5\u00a0doden/jaar")
        self.assertEqual(build.mesures_resume(24, "20 december 2026"),
                         "24 verbintenissen opgelijst, statussen gecontroleerd op 20 december 2026.")
        i18n.set_lang("fr")
        self.assertEqual(build.date_fr(dt.date(2026, 1, 1)), "1er janvier 2026")

    def test_statut_en_neerlandais(self):
        i18n.set_lang("nl")
        o, _, _ = build.localiser(self.obj, self.mes, self.site, "nl", {"nl": self.nl})
        emploi = next(i for i in o["indicateurs"] if i["id"] == "emploi")
        d = build.derive(emploi, {"series": {"2024": 72.3, "2025": 72.8}})
        self.assertEqual(d["statut"]["libelle"], "Achter op schema")
        self.assertIn("1,0\u00a0ppt achterstand", d["statut"]["detail"])
        self.assertEqual(d["statut"]["famille"], "ko")   # la couleur ne dépend pas de la langue
        self.assertEqual(build.render_statut_resume(o, {"emploi": d} | {i["id"]: {} for i in o["indicateurs"] if i["id"] != "emploi"}).count("<li"), 1)

    def test_les_pages_des_deux_langues(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            serie = {"series": {"2024": 75.0, "2025": 75.4}, "flags": {}, "maj": "2026-12-10", "recupere": "2026-12-21"}
            cache_path = Path(tmp) / "cache.json"
            cache_path.write_text(json.dumps({"indicateurs": {}, "comparaisons": {"emploi": {
                "FR": serie, "NL": serie, "EU27_2020": serie}}}), encoding="utf-8")
            rc = build.main(["--offline", "--today", "2026-12-21", "--out", tmp, "--cache", str(cache_path)])
            self.assertEqual(rc, 0)
            fr = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            nl = (Path(tmp) / "nl" / "index.html").read_text(encoding="utf-8")
            data = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))
            self.assertTrue((Path(tmp) / "apercu-nl.png").exists() == build.apercu_path("nl").exists())
        self.assertEqual(i18n.lang(), "fr")   # main remet le français
        for page in (fr, nl):
            self.assertNotIn("%%", page)
            for l in ("fr", "nl"):
                self.assertIn(f'<link rel="alternate" hreflang="{l}"', page)
            self.assertIn('hreflang="x-default" href="https://govmonitor.netlify.app/"', page)
        self.assertIn('<html lang="fr">', fr)
        self.assertIn('<html lang="nl">', nl)
        self.assertIn('<link rel="canonical" href="https://govmonitor.netlify.app/">', fr)
        self.assertIn('<link rel="canonical" href="https://govmonitor.netlify.app/nl/">', nl)
        self.assertIn('href="nl/" hreflang="nl"', fr)       # adresses relatives : la bascule marche aussi hors ligne
        self.assertIn('href="../" hreflang="fr"', nl)
        self.assertIn('og:locale" content="nl_BE"', nl)
        self.assertIn('og:locale:alternate" content="fr_BE"', nl)
        # le néerlandais est complet : titre, statuts, unités, échéancier, méthode
        for attendu in ("Het Arizona-akkoord getoetst aan de cijfers", "Achter op schema", "1,0\u00a0ppt achterstand",
                        "Verkeersdoden", "doden/jaar", "Tijdlijn van de verbintenissen", "Vandaag · 21 december 2026",
                        "Methode en beperkingen", "En bij onze buren?", "Frankrijk", "Europese Unie", "Vergelijkingsgegevens bekijken",
                        "Franse versie, p. 15",
                        'lang="fr">« atteindre 80 % d\'ici à 2029 »', "tegen 2029", "Bronnen: ", 'data-msg-n=" verbintenissen weergegeven"',
                        "Taal van de bronnen", "databrowser/view/lfsa_ergan/default/table?lang=en"):
            self.assertIn(attendu.replace("\u00a0", "\u00a0"), nl.replace("&#x27;", "'").replace("&quot;", '"'))
        visible = re.sub(r"<(script|style)\b.*?</\1>", "", nl, flags=re.S)   # les commentaires du CSS et du JS restent français
        for francais in ("Méthode et limites", "Échéancier", "Et chez nos voisins", "Dernier chiffre", "Voir les données",
                         "Sans échéance", "Objectif de l'accord", "Mise à jour"):
            self.assertNotIn(francais, visible)
        self.assertIn("Échéancier des engagements", fr)
        self.assertIn("Et chez nos voisins ?", fr)
        self.assertIn("table?lang=fr", fr)
        # les deux pages partagent les mêmes séries ; data.json reste en français
        def charge(page):
            raw = page.split('id="data">', 1)[1].split("</script>", 1)[0]
            return json.loads(raw)
        pf, pn = charge(fr), charge(nl)
        self.assertEqual([[pt[:2] for pt in i["serie"]] for i in pf["indicateurs"]],
                         [[pt[:2] for pt in i["serie"]] for i in pn["indicateurs"]])   # seules les remarques changent de langue
        self.assertIn("reeksbreuk", json.dumps(pn, ensure_ascii=False))
        self.assertEqual({i["id"]: i["objectif"]["valeur"] for i in pf["indicateurs"] if i["objectif"]},
                         {i["id"]: i["objectif"]["valeur"] for i in pn["indicateurs"] if i["objectif"]})
        self.assertEqual(pn["t"]["pts"], "ppt")
        self.assertEqual(pf["t"]["pts"], "pts")
        by_id = {i["id"]: i for i in pn["indicateurs"]}
        self.assertEqual(by_id["routes"]["format"]["unite"], "doden")
        self.assertEqual(by_id["emploi"]["objectif"]["libelle_ecart"], "Afwijking van de doelstelling")
        pays = {p["code"]: p for p in by_id["emploi"]["comparaison"]["pays"]}
        self.assertEqual(pays["EU27_2020"]["court"], "EU")
        self.assertEqual(pays["EU27_2020"]["classe"], "ue")   # la classe CSS ne dépend pas du nom court
        self.assertIn("c-ue agrege", nl)
        self.assertEqual(data["indicateurs"]["emploi"]["calculs"]["statut"]["libelle"], "En retard")


if __name__ == "__main__":
    unittest.main()
