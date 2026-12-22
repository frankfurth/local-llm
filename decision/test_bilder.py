import io
import os
import unittest

import bilder

HIER = os.path.dirname(os.path.abspath(__file__))
JSON = os.path.join(HIER, "bilder.json")


@unittest.skipUnless(os.path.exists(JSON), "bilder.json liegt nicht bei (öffentliche Fassung)")
class TestBilder(unittest.TestCase):
    def test_deterministisch(self):
        for fall in bilder.bildfaelle(JSON):
            a = bilder.erzeuge(fall["images_param"])
            b = bilder.erzeuge(fall["images_param"])
            self.assertEqual(a, b, fall["id"])
            self.assertTrue(a.startswith(b"\x89PNG"), fall["id"])

    def test_bilder_verschieden(self):
        bytes_je_fall = {f["id"]: bilder.erzeuge(f["images_param"]) for f in bilder.bildfaelle(JSON)}
        self.assertEqual(len(set(bytes_je_fall.values())), len(bytes_je_fall))

    def test_25_faelle(self):
        faelle = bilder.bildfaelle(JSON)
        self.assertEqual(len(faelle), 25)
        self.assertEqual(sum(f["labels"]["dokument"] == "unklar" for f in faelle), 5)
        self.assertEqual(len({f["id"] for f in faelle}), 25)
        for art in ("rechnung", "kassenbon", "bescheinigung", "rezept", "screenshot"):
            self.assertEqual(sum(f["labels"]["dokument"] == art for f in faelle), 4, art)
        for f in faelle:
            self.assertEqual(f["art"], "bild")
            self.assertTrue(f["state"])
            self.assertEqual(f["unklar"], f["labels"]["dokument"] == "unklar")
            self.assertNotIn("images", f)

    def test_label_aus_param(self):
        faelle = {f["id"]: f for f in bilder.bildfaelle(JSON)}
        self.assertIs(faelle["b01"]["labels"]["betrag_hoch"], True)
        for f in faelle.values():
            eur = f["images_param"].get("betrag_eur")
            erwartet = None if eur is None else eur > 500
            self.assertIs(f["labels"]["betrag_hoch"], erwartet, f["id"])

    def test_beide_betragsklassen(self):
        labels = [f["labels"]["betrag_hoch"] for f in bilder.bildfaelle(JSON)]
        self.assertGreaterEqual(labels.count(True), 5)
        self.assertGreaterEqual(labels.count(False), 5)

    def test_grenze_500_nicht_hoch(self):
        self.assertIs(bilder.betrag_hoch({"betrag_eur": 500.0}), False)
        self.assertIs(bilder.betrag_hoch({"betrag_eur": 500.01}), True)
        self.assertIsNone(bilder.betrag_hoch({}))


if __name__ == "__main__":
    unittest.main()
