import json
import os
import re
import tempfile
import unittest

import faelle

HIER = os.path.dirname(os.path.abspath(__file__))
ENTWURF = os.path.join(HIER, "faelle-entwurf.jsonl")


def text_fall(**aenderung):
    fall = {"id": "t001", "art": "text", "unklar": False, "state": "Bitte erstatten Sie die Rechnung.",
            "labels": {"thema": "erstattung", "dringend": False, "ton": 1}}
    fall.update(aenderung)
    return fall


class TestKonstanten(unittest.TestCase):
    def test_themen_und_stufen(self):
        self.assertEqual(faelle.THEMEN, ["kuendigung", "erstattung", "angebot", "vertragsaenderung", "notfall",
                                         "beschwerde", "dokumente", "sonstiges", "unklar"])
        self.assertEqual(faelle.TON_STUFEN, ["freundlich", "neutral", "verärgert",
                                             "droht mit Folgen (Anwalt, Aufsicht, Kündigung)"])
        self.assertEqual(faelle.DOKUMENTE, ["rechnung", "kassenbon", "bescheinigung", "rezept", "screenshot",
                                            "unklar"])

    def test_fragen_text_format(self):
        q = faelle.fragen_text()
        self.assertEqual(set(q), {"thema", "dringend", "ton"})
        self.assertEqual(q["thema"]["type"], "choice")
        self.assertIsInstance(q["thema"]["criteria"], dict)
        self.assertEqual(list(q["thema"]["criteria"]), faelle.THEMEN)
        self.assertTrue(all(q["thema"]["criteria"].values()))
        self.assertEqual(q["dringend"]["type"], "noul")
        self.assertIn("heute", q["dringend"]["instructions"])
        self.assertEqual(q["ton"]["type"], "score")
        self.assertEqual(q["ton"]["criteria"], faelle.TON_STUFEN)

    def test_fragen_bild_format(self):
        q = faelle.fragen_bild()
        self.assertEqual(set(q), {"dokument", "betrag_hoch"})
        self.assertEqual(list(q["dokument"]["criteria"]), faelle.DOKUMENTE)
        self.assertEqual(q["betrag_hoch"]["type"], "noul")
        self.assertIn("500 EUR", q["betrag_hoch"]["instructions"])


class TestPruefe(unittest.TestCase):
    def test_gueltiger_fall(self):
        self.assertEqual(faelle.pruefe(text_fall()), [])

    def test_unbekanntes_thema(self):
        self.assertTrue(faelle.pruefe(text_fall(labels={"thema": "pizza", "dringend": False, "ton": 1})))

    def test_ton_ausserhalb(self):
        self.assertTrue(faelle.pruefe(text_fall(labels={"thema": "erstattung", "dringend": False, "ton": 4})))
        self.assertTrue(faelle.pruefe(text_fall(labels={"thema": "erstattung", "dringend": False, "ton": -1})))
        self.assertEqual(faelle.pruefe(text_fall(labels={"thema": "erstattung", "dringend": None, "ton": None})), [])

    def test_choice_ohne_unklar(self):
        fragen = faelle.fragen_text()
        del fragen["thema"]["criteria"]["unklar"]
        self.assertTrue(faelle.pruefe(text_fall(questions=fragen)))

    def test_unklar_ohne_label(self):
        self.assertTrue(faelle.pruefe(text_fall(unklar=True)))
        self.assertTrue(faelle.pruefe(text_fall(labels={"thema": "unklar", "dringend": None, "ton": None})))
        self.assertEqual(faelle.pruefe(text_fall(unklar=True,
                                                 labels={"thema": "unklar", "dringend": None, "ton": None})), [])

    def test_leerer_state(self):
        self.assertTrue(faelle.pruefe(text_fall(state="")))
        self.assertTrue(faelle.pruefe(text_fall(state="   ")))

    def test_bildfall(self):
        bild = {"id": "b01", "art": "bild", "unklar": False, "state": "Bild",
                "labels": {"dokument": "rechnung", "betrag_hoch": True}}
        self.assertEqual(faelle.pruefe(bild), [])
        self.assertTrue(faelle.pruefe(dict(bild, labels={"dokument": "foto", "betrag_hoch": True})))


class TestLade(unittest.TestCase):
    def test_lade_setzt_fragen(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            f.write(json.dumps(text_fall()) + "\n\n")
            pfad = f.name
        try:
            geladen = faelle.lade(pfad)
        finally:
            os.unlink(pfad)
        self.assertEqual(len(geladen), 1)
        self.assertEqual(geladen[0]["questions"], faelle.fragen_text())


@unittest.skipUnless(os.path.exists(ENTWURF), "Testsatz liegt nicht bei (öffentliche Fassung)")
class TestEntwurf(unittest.TestCase):
    def test_entwurf_gueltig(self):
        alle = faelle.lade(ENTWURF)
        fehler = {f["id"]: faelle.pruefe(f) for f in alle if faelle.pruefe(f)}
        self.assertEqual(fehler, {})
        text = [f for f in alle if f["art"] == "text"]
        self.assertGreaterEqual(len(text), 175)
        ids = [f["id"] for f in text]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(re.fullmatch(r"t\d{3}", i) for i in ids))
        self.assertGreaterEqual(sum(f["unklar"] for f in text), 0.2 * len(text))
        for thema in faelle.THEMEN[:-1]:
            self.assertGreaterEqual(sum(f["labels"]["thema"] == thema for f in text), 12, thema)


if __name__ == "__main__":
    unittest.main()
