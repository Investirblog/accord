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


IND_EMPLOI = {"id": "emploi", "depart": 2024, "objectif": {"type": "seuil_min", "valeur": 80, "annee": 2029}}
IND_RECETTES = {"id": "recettes", "depart": 2024, "objectif": {"type": "plafond_depart", "annee": 2029}}
IND_DETTE = {"id": "dette", "depart": 2024, "objectif": None}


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

    def test_plafond_depart(self):
        d = build.derive(IND_RECETTES, {"series": {"2024": 49.7, "2025": 49.0}})
        self.assertEqual(d["cible"], 49.7)
        self.assertEqual(d["ecart"], -0.7)

    def test_contexte_sans_objectif(self):
        d = build.derive(IND_DETTE, {"series": {"2024": 103.9, "2025": 107.9}})
        self.assertNotIn("ecart", d)
        self.assertEqual(d["variation_depuis_depart"], 4.0)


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

    def test_every_objective_has_a_page_and_quote(self):
        for ind in self.obj["indicateurs"]:
            if ind["objectif"]:
                self.assertTrue(ind["objectif"]["page"].startswith("p. "))
                self.assertTrue(ind["objectif"]["citation"])

    def test_verified_measures_have_sources(self):
        for m in self.mes["mesures"]:
            if m["statut"] == "constate":
                self.assertTrue(m["sources"], m["id"])
                self.assertTrue(all(s["url"].startswith("https://") for s in m["sources"]), m["id"])

    def test_measure_ids_unique_and_anchors_exist(self):
        ids = [m["id"] for m in self.mes["mesures"]]
        self.assertEqual(len(ids), len(set(ids)))
        cards = {i["id"] for i in self.obj["indicateurs"]}
        for m in self.mes["mesures"]:
            if m["statut"] == "voir_carte":
                self.assertIn(m["ancre"], cards)


class FullBuild(unittest.TestCase):
    def test_offline_build_is_complete(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rc = build.main(["--offline", "--today", "2026-12-19", "--out", tmp])
            self.assertEqual(rc, 0)
            page = (Path(tmp) / "index.html").read_text(encoding="utf-8")
            data = json.loads((Path(tmp) / "data.json").read_text(encoding="utf-8"))
        self.assertNotIn("%%", page)  # aucun gabarit non remplacé
        for needle in ("72,8\u00a0%", "80\u00a0%", "\u22125,2\u00a0%", "49,0\u00a0%", "107,9\u00a0%", "1,8\u00a0pt/an"):
            self.assertIn(needle, page)
        for anchor in ('id="emploi"', 'id="deficit"', 'id="recettes"', 'id="dette"', 'href="#emploi"', 'href="#deficit"'):
            self.assertIn(anchor, page)
        self.assertEqual(data["indicateurs"]["emploi"]["origine"], "seed")


if __name__ == "__main__":
    unittest.main()
