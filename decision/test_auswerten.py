import json
import os
import subprocess
import sys
import tempfile
import unittest

import auswerten as aw

HIER = os.path.dirname(os.path.abspath(__file__))


def z(fall, frage="thema", label="erstattung", wahl="erstattung", konf=0.9, lauf=1, status=200, sek=0.5,
      kalt=False, typ=None, art="text", p=None):
    typ = typ or {"thema": "choice", "dringend": "noul", "ton": "score", "dokument": "choice",
                  "betrag_hoch": "noul"}[frage]
    ok = status == 200
    if p is None and ok:
        p = {wahl: konf} if typ != "noul" else (konf if wahl else 1 - konf)
    return {"lauf": lauf, "fall": fall, "art": art, "frage": frage, "typ": typ, "label": label,
            "wahl": wahl if ok else None, "konfidenz": konf if ok else None, "server_konfidenz": None,
            "p": p if ok else None, "sekunden": sek, "status": status, "kalt": kalt}


def fall3(fall, lauf=1, status=200, sek=0.5, kalt=False, richtig=True):
    """Ein Textfall mit drei Fragen (eine Anfrage)."""
    return [z(fall, "thema", "erstattung", "erstattung" if richtig else "angebot", 0.9, lauf, status, sek, kalt),
            z(fall, "dringend", False, False, 0.8, lauf, status, sek, kalt),
            z(fall, "ton", 1, 1, 0.7, lauf, status, sek, kalt)]


class TestEce(unittest.TestCase):
    def test_ece(self):
        self.assertEqual(aw.ece([(0.9, True)] * 9 + [(0.9, False)]), 0.0)
        self.assertEqual(aw.ece([(1.0, False)]), 1.0)
        self.assertIsNone(aw.ece([]))


class TestAbdeckung(unittest.TestCase):
    def paare(self):
        return [{"konfidenz": 1 - i / 20, "richtig": i < 8, "fall": f"t{i:03d}", "frage": "thema"} for i in range(10)]

    def test_oben_80(self):
        self.assertEqual(aw.treffer_bei_abdeckung(self.paare()), 1.0)
        self.assertEqual(aw.treffer_bei_abdeckung(self.paare(), anteil=1.0), 0.8)

    def test_gleichstand(self):
        zeilen = [{"konfidenz": 0.9, "richtig": i != 1, "fall": f"t{i:03d}", "frage": "thema"} for i in range(1, 6)]
        a = aw.treffer_bei_abdeckung(zeilen)
        b = aw.treffer_bei_abdeckung(list(reversed(zeilen)))
        self.assertEqual(a, 0.75)  # gewertet 4, darunter t001 (falsch)
        self.assertEqual(a, b)


class TestGemeinsam(unittest.TestCase):
    def test_label_null_nicht_in_n(self):
        zeilen = fall3("t001") + [z("t002", "dringend", None, True, 0.9)]
        self.assertEqual(aw.kennzahlen(zeilen)["n"], 3)

    def test_fehler_raus_bei_beiden(self):
        ref = fall3("t001") + fall3("t002")
        kand = fall3("t001", status=500) + fall3("t002")
        r, k = aw.gemeinsam(ref, kand, None)
        self.assertEqual({x["fall"] for x in r}, {"t002"})
        self.assertEqual({x["fall"] for x in k}, {"t002"})
        self.assertEqual(aw.fehlerquoten(kand), {1: 0.5})

    def test_format_ist_fehler(self):
        kand = fall3("t001", status="format") + fall3("t002") + fall3("t003") + fall3("t004")
        self.assertEqual(aw.fehlerquoten(kand), {1: 0.25})
        r, k = aw.gemeinsam(fall3("t001"), kand, None)
        self.assertEqual((r, k), ([], []))

    def test_art_filter(self):
        ref = fall3("t001") + [z("b01", "dokument", "rechnung", "rechnung", art="bild")]
        r, k = aw.gemeinsam(ref, ref, "text")
        self.assertEqual({x["art"] for x in r + k}, {"text"})


class TestKennzahlen(unittest.TestCase):
    def test_unklar(self):
        zeilen = [z("t001", label="unklar", wahl="unklar"), z("t002", label="unklar", wahl="unklar"),
                  z("t003", label="unklar", wahl="angebot"), z("t004", label="unklar", wahl="sonstiges"),
                  z("t005", label="angebot", wahl="unklar"), z("t006", label="angebot", wahl="angebot"),
                  z("b01", "dokument", "rechnung", "unklar", art="bild"),
                  z("b02", "dokument", "rechnung", "rechnung", art="bild")]
        k = aw.kennzahlen(zeilen)
        self.assertEqual(k["unklar_recall"], 0.5)
        self.assertEqual(k["unklar_fehlalarm"], 0.5)

    def test_nur_lauf_1(self):
        zeilen = fall3("t001") + fall3("t001", lauf=2, richtig=False)
        self.assertEqual(aw.kennzahlen(zeilen)["treffer"], 1.0)

    def test_brier_noul(self):
        zeilen = [z("t001", "dringend", True, True, 0.8), z("t002", "dringend", False, False, 0.6)]
        self.assertAlmostEqual(aw.kennzahlen(zeilen)["brier_noul"], (0.2 ** 2 + 0.4 ** 2) / 2)

    def test_referenz_ece(self):
        zeilen = [z("t001", konf=1.0), z("t002", konf=1.0, wahl="angebot"), z("t003", status=500),
                  z("t001", konf=1.0, wahl="angebot", lauf=2)]
        self.assertEqual(aw.referenz_ece(zeilen), 0.5)


class TestTempo(unittest.TestCase):
    def test_fehler_veraendern_median_nicht(self):
        gut = fall3("t001", sek=1.0) + fall3("t002", sek=1.2) + fall3("t003", sek=1.4)
        mit = gut + fall3("t004", status=500, sek=0.1) + fall3("t005", status=500, sek=0.1)
        self.assertEqual(aw.tempo(gut, "text")["warm_median"], 1.2)
        self.assertEqual(aw.tempo(mit, "text")["warm_median"], 1.2)

    def test_kalt(self):
        zeilen = fall3("t001", sek=9.0, kalt=True) + fall3("t002", sek=1.0) + fall3("t003", sek=1.0) \
            + fall3("t001", lauf=2, sek=1.0)
        t = aw.tempo(zeilen, "text")
        self.assertEqual(t["kalt"], 9.0)
        self.assertEqual(t["warm_median"], 1.0)
        self.assertEqual(t["warm_p95"], 1.0)

    def test_je_anfrage_einmal(self):
        zeilen = fall3("t001", sek=1.0) + [z("t002", sek=3.0)]  # 1 Anfrage mit 3 Zeilen, 1 mit 1 Zeile
        self.assertEqual(aw.tempo(zeilen, "text")["warm_median"], 2.0)


class TestStabilitaet(unittest.TestCase):
    def test_identisch(self):
        zeilen = fall3("t001") + fall3("t001", lauf=2)
        s = aw.stabilitaet(zeilen)
        self.assertEqual(s["stabil_gleich"], 1.0)
        self.assertEqual(s["stabil_max_dp"], 0.0)

    def test_unterschied(self):
        zeilen = fall3("t001") + [z("t001", "thema", "erstattung", "angebot", 0.6, lauf=2,
                                    p={"angebot": 0.6, "erstattung": 0.4}),
                                  z("t001", "dringend", False, False, 0.8, lauf=2),
                                  z("t001", "ton", 1, 1, 0.7, lauf=2)]
        s = aw.stabilitaet(zeilen)
        self.assertAlmostEqual(s["stabil_gleich"], 2 / 3)
        self.assertAlmostEqual(s["stabil_max_dp"], 0.6)


class TestBootstrap(unittest.TestCase):
    def test_identisch_und_fester_seed(self):
        ref = []
        for i in range(20):
            ref += fall3(f"t{i:03d}", richtig=i % 3 != 0)
        self.assertEqual(aw.bootstrap(ref, ref, "treffer"), (0.0, 0.0))
        kand = []
        for i in range(20):
            kand += fall3(f"t{i:03d}", richtig=i % 4 != 0)
        a = aw.bootstrap(ref, kand, "treffer80")
        self.assertEqual(a, aw.bootstrap(ref, kand, "treffer80"))
        self.assertLessEqual(a[0], a[1])


class TestWechselregel(unittest.TestCase):
    REF = {"treffer": 0.80, "treffer80": 0.85, "ece": 0.05}

    def regel(self, kand=None, median=1.9, fk=None, fr=None, bild_kand=None, bild_ref=None):
        k = dict(self.REF, treffer80=0.90)
        k.update(kand or {})
        return aw.wechselregel(k, self.REF, {"warm_median": median}, fk or {1: 0.0, 2: 0.0},
                               fr or {1: 0.0, 2: 0.0}, bild_kand, bild_ref)

    def test_erfuellt(self):
        self.assertEqual(self.regel(), (True, []))

    def test_tempo(self):
        ok, gruende = self.regel(median=2.0)
        self.assertFalse(ok)
        self.assertTrue(any("2 s" in g for g in gruende))

    def test_treffer80_knapp(self):
        self.assertFalse(self.regel({"treffer80": 0.899})[0])

    def test_treffer_unter_ref(self):
        self.assertFalse(self.regel({"treffer": 0.79})[0])

    def test_ece_hoeher(self):
        self.assertFalse(self.regel({"ece": 0.051})[0])

    def test_fehler_kandidat(self):
        ok, gruende = self.regel(fk={1: 0.03, 2: 0.0})
        self.assertFalse(ok)
        self.assertTrue(any("ungültig" in g for g in gruende))

    def test_fehler_referenz(self):
        ok, gruende = self.regel(fr={1: 0.03, 2: 0.0})
        self.assertFalse(ok)
        self.assertIn("Referenz ungültig, Wiederholung", gruende)

    def test_bild(self):
        self.assertFalse(self.regel(bild_kand={"treffer": 0.7}, bild_ref={"treffer": 0.8})[0])
        self.assertTrue(self.regel(bild_kand={"treffer": 0.8}, bild_ref={"treffer": 0.8})[0])

    def test_bild_ohne_referenzbilder_nicht_geprueft(self):
        self.assertEqual(self.regel(bild_kand={"treffer": 0.1}, bild_ref=None), (True, []))

    def test_urteil(self):
        self.assertEqual(aw.urteil(True, False), "zweites Modell für Text")
        self.assertEqual(aw.urteil(True, True), "Ersatz empfohlen")
        self.assertEqual(aw.urteil(False, False), "kein Wechsel")
        self.assertEqual(aw.urteil(False, True, ["Referenz ungültig, Wiederholung"]), "ausgesetzt")


class TestCli(unittest.TestCase):
    def schreibe(self, d, name, zeilen):
        pfad = os.path.join(d, f"{name}.json")
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump({"meta": {"name": name, "model": name}, "zeilen": zeilen}, f)
        return pfad

    def test_nur_referenz(self):
        with tempfile.TemporaryDirectory() as d:
            ref = self.schreibe(d, "ref", fall3("t001") + fall3("t001", lauf=2))
            md, js = os.path.join(d, "o.md"), os.path.join(d, "o.json")
            r = subprocess.run([sys.executable, os.path.join(HIER, "auswerten.py"), ref, "--md", md, "--json", js],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("kein Vergleich möglich", r.stdout)
            with open(md, encoding="utf-8") as f:
                self.assertIn("kein Vergleich möglich", f.read())

    def test_mit_kandidat_ohne_bild(self):
        with tempfile.TemporaryDirectory() as d:
            ref_z, kand_z = [], []
            for i in range(10):
                ref_z += fall3(f"t{i:03d}", richtig=i % 2 == 0)
                kand_z += fall3(f"t{i:03d}", sek=0.3)
            ref_z += [z("b01", "dokument", "rechnung", "rechnung", art="bild")]
            ref, kand = self.schreibe(d, "ref", ref_z), self.schreibe(d, "kand", kand_z)
            md, js = os.path.join(d, "o.md"), os.path.join(d, "o.json")
            r = subprocess.run([sys.executable, os.path.join(HIER, "auswerten.py"), ref, kand,
                                "--md", md, "--json", js], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(js, encoding="utf-8") as f:
                erg = json.load(f)
            v = erg["vergleiche"][0]
            self.assertEqual(v["name"], "kand")
            self.assertEqual(v["art"], "text")
            self.assertEqual(v["urteil"], "zweites Modell für Text")
            self.assertIn("treffer80", v["spanne"])

    def lauf_cli(self, d, ref_z, kand_z):
        ref, kand = self.schreibe(d, "ref", ref_z), self.schreibe(d, "kand", kand_z)
        md, js = os.path.join(d, "o.md"), os.path.join(d, "o.json")
        r = subprocess.run([sys.executable, os.path.join(HIER, "auswerten.py"), ref, kand, "--md", md, "--json", js],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(js, encoding="utf-8") as f:
            erg = json.load(f)
        with open(md, encoding="utf-8") as f:
            return erg["vergleiche"][0], f.read()

    def test_referenz_ohne_bilder(self):
        with tempfile.TemporaryDirectory() as d:
            ref_z, kand_z = [], []
            for i in range(10):
                ref_z += fall3(f"t{i:03d}", richtig=i % 2 == 0)
                kand_z += fall3(f"t{i:03d}", sek=0.3)
            kand_z += [z("b01", "dokument", "rechnung", "rechnung", art="bild")]
            v, md = self.lauf_cli(d, ref_z, kand_z)
            self.assertEqual(v["urteil"], "zweites Modell für Text")
            self.assertIn("Bildbedingung nicht prüfbar", v["hinweise"])
            self.assertIn("Bildbedingung nicht prüfbar", md)

    def test_referenz_ungueltig_ausgesetzt(self):
        with tempfile.TemporaryDirectory() as d:
            ref_z, kand_z = fall3("t099", status=500), []
            for i in range(10):
                ref_z += fall3(f"t{i:03d}")
                kand_z += fall3(f"t{i:03d}", sek=0.3)
            v, md = self.lauf_cli(d, ref_z, kand_z)
            self.assertEqual(v["urteil"], "ausgesetzt")
            self.assertFalse(v["empfohlen"])
            self.assertIn("**ausgesetzt**", md)


if __name__ == "__main__":
    unittest.main()
