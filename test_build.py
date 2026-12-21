import datetime as dt
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import build  # noqa: E402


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
        self.assertEqual(build.plural(1, "adopté"), "adopté")
        self.assertEqual(build.plural(2, "adopté"), "adoptés")
        self.assertEqual(build.plural(0, "adopté"), "adopté")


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
        for cle, (libelle, singulier, pluriel, famille) in build.STATUTS.items():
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
        self.assertEqual(html.count(build.esc(build.NOTE_A_CONFIRMER)), 1)   # seulement pour la mesure non vérifiée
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


if __name__ == "__main__":
    unittest.main()
