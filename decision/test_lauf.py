import base64
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import auswerten
import lauf
from schein_server import ScheinServer

TEXT = [
    {"id": "t001", "art": "text", "unklar": False, "state": "Bitte erstatten.",
     "labels": {"thema": "erstattung", "dringend": False, "ton": 1}},
    {"id": "t002", "art": "text", "unklar": False, "state": "FEHLER500 bitte",
     "labels": {"thema": "angebot", "dringend": None, "ton": 0}},
    {"id": "t003", "art": "text", "unklar": True, "state": "Pizza",
     "labels": {"thema": "unklar", "dringend": None, "ton": None}},
]
BILD = [{"id": "b01", "art": "rechnung", "titel": "Praxis", "zeilen": ["Rechnung"], "betrag": "900,00 EUR",
         "betrag_eur": 900.0}]


def antwort(body):
    if "FEHLER500" in body["state"]:
        return 500, {"error": "kaputt"}
    if "FORMAT" in body["state"]:
        return 200, {"answers": {}}
    aus = {}
    for name, q in body["questions"].items():
        if q["type"] == "choice":
            k = list(q["criteria"])
            rest = 0.3 / (len(k) - 1)
            aus[name] = {"choice": [] if "LISTE" in body["state"] else k[0],
                         "probabilities": {o: (0.7 if i == 0 else rest) for i, o in enumerate(k)}, "confidence": 0.2}
        elif q["type"] == "noul":
            aus[name] = {"noul": 0.3}
        else:
            aus[name] = {"score": 1.0, "probabilities": {"0": 0.1, "1": 0.6, "2": 0.2, "3": 0.1}, "confidence": 0.3}
    return 200, {"answers": aus}


class TestLauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.faelle = os.path.join(self.d, "faelle.jsonl")
        with open(self.faelle, "w", encoding="utf-8") as f:
            for fall in TEXT:
                f.write(json.dumps(fall, ensure_ascii=False) + "\n")
        self.bilder = os.path.join(self.d, "bilder.json")
        with open(self.bilder, "w", encoding="utf-8") as f:
            json.dump(BILD, f)
        self.srv = ScheinServer(antwort)
        self.out = os.path.join(self.d, "ergebnis.json")

    def tearDown(self):
        self.srv.stop()
        self.tmp.cleanup()

    def starte(self, *extra):
        argv = ["--base-url", self.srv.url, "--model", "m1", "--name", "zeile1", "--out", self.out,
                "--faelle", self.faelle, "--bilder", self.bilder] + list(extra)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return lauf.main(argv)

    def ergebnis(self):
        with open(self.out, encoding="utf-8") as f:
            return json.load(f)

    def test_zwei_laeufe_zeilen(self):
        self.assertEqual(self.starte("--laeufe", "2"), 0)
        erg = self.ergebnis()
        self.assertEqual(len(erg["zeilen"]), 2 * (3 * 3 + 1 * 2))
        meta = erg["meta"]
        for k in ("name", "model", "base_url", "start", "ende", "laeufe", "ollama_ps_vor", "ollama_ps_nach",
                  "ladezeit_s"):
            self.assertIn(k, meta)
        self.assertEqual(meta["name"], "zeile1")
        with open(self.out[:-5] + ".jsonl", encoding="utf-8") as f:
            self.assertEqual(len([z for z in f if z.strip()]), 22)

    def test_zeilenformat_ohne_state(self):
        self.starte("--laeufe", "1")
        zeilen = self.ergebnis()["zeilen"]
        felder = {"lauf", "fall", "art", "frage", "typ", "label", "wahl", "konfidenz", "server_konfidenz", "p",
                  "sekunden", "status", "kalt"}
        for z in zeilen:
            self.assertEqual(set(z), felder)
        self.assertNotIn("Bitte erstatten", json.dumps(zeilen))
        t1 = [z for z in zeilen if z["fall"] == "t001"]
        thema = next(z for z in t1 if z["frage"] == "thema")
        self.assertEqual((thema["wahl"], thema["konfidenz"], thema["label"]), ("kuendigung", 0.7, "erstattung"))
        ton = next(z for z in t1 if z["frage"] == "ton")
        self.assertEqual((ton["wahl"], ton["konfidenz"]), (1, 0.6))

    def test_bild_wird_gesendet(self):
        self.starte("--laeufe", "1")
        bild = [a["body"] for a in self.srv.anfragen if "images" in a["body"]]
        self.assertEqual(len(bild), 1)
        self.assertTrue(base64.b64decode(bild[0]["images"][0]).startswith(b"\x89PNG"))
        self.assertEqual(set(bild[0]["questions"]), {"dokument", "betrag_hoch"})
        zeilen = [z for z in self.ergebnis()["zeilen"] if z["fall"] == "b01"]
        self.assertEqual({z["art"] for z in zeilen}, {"bild"})
        self.assertIs(next(z for z in zeilen if z["frage"] == "betrag_hoch")["label"], True)

    def test_nur_text(self):
        self.starte("--laeufe", "1", "--nur-text")
        self.assertFalse(any("images" in a["body"] for a in self.srv.anfragen))
        self.assertEqual({z["art"] for z in self.ergebnis()["zeilen"]}, {"text"})

    def test_kalt(self):
        self.starte("--laeufe", "2", "--kalt-befehl", "true")
        zeilen = self.ergebnis()["zeilen"]
        kalt = [z for z in zeilen if z["kalt"]]
        self.assertEqual({(z["lauf"], z["fall"]) for z in kalt}, {(1, "t001")})
        self.assertEqual(len(kalt), 3)

    def test_kalt_fehlgeschlagen(self):
        self.starte("--laeufe", "1", "--kalt-befehl", "false")
        self.assertFalse(any(z["kalt"] for z in self.ergebnis()["zeilen"]))

    def test_ohne_kalt(self):
        self.starte("--laeufe", "1")
        self.assertFalse(any(z["kalt"] for z in self.ergebnis()["zeilen"]))

    def test_fehler_500_laeuft_weiter(self):
        self.starte("--laeufe", "1")
        zeilen = self.ergebnis()["zeilen"]
        t2 = [z for z in zeilen if z["fall"] == "t002"]
        self.assertEqual(len(t2), 3)
        self.assertTrue(all(z["status"] == 500 and z["wahl"] is None and z["p"] is None for z in t2))
        self.assertTrue(all(z["status"] == 200 for z in zeilen if z["fall"] == "t003"))

    def test_format(self):
        with open(self.faelle, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": "t004", "art": "text", "unklar": False, "state": "FORMAT",
                                "labels": {"thema": "angebot", "dringend": False, "ton": 1}}) + "\n")
        self.starte("--laeufe", "1", "--nur-text")
        t4 = [z for z in self.ergebnis()["zeilen"] if z["fall"] == "t004"]
        self.assertTrue(t4 and all(z["status"] == "format" and z["wahl"] is None for z in t4))

    def test_falscher_typ_ist_format(self):
        with open(self.faelle, "a", encoding="utf-8") as f:
            f.write(json.dumps({"id": "t005", "art": "text", "unklar": False, "state": "LISTE statt Text",
                                "labels": {"thema": "angebot", "dringend": False, "ton": 1}}) + "\n")
        self.assertEqual(self.starte("--laeufe", "1", "--nur-text"), 0)
        zeilen = self.ergebnis()["zeilen"]
        t5 = [z for z in zeilen if z["fall"] == "t005"]
        self.assertTrue(t5 and all(z["status"] == "format" and z["wahl"] is None for z in t5))
        self.assertTrue(all(z["status"] == 200 for z in zeilen if z["fall"] in ("t001", "t003")))

    def test_abbruch_zwischenstand(self):
        echt = lauf.frage
        zaehler = {"n": 0}

        def frage_mit_abbruch(*a, **k):
            zaehler["n"] += 1
            if zaehler["n"] == 3:
                raise RuntimeError("Strom weg")
            return echt(*a, **k)

        with mock.patch.object(lauf, "frage", frage_mit_abbruch):
            with self.assertRaises(RuntimeError):
                self.starte("--laeufe", "1")
        with open(self.out[:-5] + ".jsonl", encoding="utf-8") as f:
            zeilen = [json.loads(z) for z in f if z.strip()]
        self.assertEqual([z["fall"] for z in zeilen], ["t001"] * 3 + ["t002"] * 3)
        self.assertFalse(os.path.exists(self.out))

    def test_ueberschreibt_nichts(self):
        with open(self.out[:-5] + ".jsonl", "w") as f:
            f.write("alt\n")
        self.assertNotEqual(self.starte("--laeufe", "1"), 0)
        with open(self.out[:-5] + ".jsonl") as f:
            self.assertEqual(f.read(), "alt\n")

    def test_schluessel_aus_umgebung(self):
        with mock.patch.dict(os.environ, {"TEST_SCHLUESSEL": "ge42"}):
            self.starte("--laeufe", "1", "--nur-text", "--schluessel-env", "TEST_SCHLUESSEL")
        self.assertEqual({a["auth"] for a in self.srv.anfragen}, {"Bearer ge42"})
        self.assertNotIn("ge42", json.dumps(self.ergebnis()))

    def test_schluessel_env_fehlt(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GIBT_ES_NICHT", None)
            self.assertNotEqual(self.starte("--laeufe", "1", "--schluessel-env", "GIBT_ES_NICHT"), 0)
        self.assertEqual(self.srv.anfragen, [])

    def test_ladezeit_und_ollama_ps(self):
        with mock.patch.object(lauf, "ollama_ps", side_effect=["VOR", "NACH"]):
            self.starte("--laeufe", "1", "--nur-text", "--ladezeit", "42.5", "--ollama-ps")
        meta = self.ergebnis()["meta"]
        self.assertEqual((meta["ladezeit_s"], meta["ollama_ps_vor"], meta["ollama_ps_nach"]), (42.5, "VOR", "NACH"))

    def test_ps_befehl_fremder_host(self):
        """`ollama ps` läuft per docker exec auf einem anderen Host, nicht lokal."""
        skript = os.path.join(self.d, "ps.sh")
        with open(skript, "w") as f:
            f.write('#!/bin/sh\necho "PS $*"\n')
        os.chmod(skript, 0o755)
        self.starte("--laeufe", "1", "--nur-text", "--ollama-ps", "--ps-befehl", f"{skript} im container")
        meta = self.ergebnis()["meta"]
        self.assertEqual((meta["ollama_ps_vor"], meta["ollama_ps_nach"]), ("PS im container\n",) * 2)
        self.assertEqual(meta["ps_befehl"], f"{skript} im container")

    def test_auswertung_liest_ergebnis(self):
        self.starte("--laeufe", "2")
        md, js = os.path.join(self.d, "a.md"), os.path.join(self.d, "a.json")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(auswerten.main([self.out, self.out, "--md", md, "--json", js]), 0)
        with open(js, encoding="utf-8") as f:
            erg = json.load(f)
        self.assertEqual(erg["referenz"]["fehlerquoten"], {"1": 0.25, "2": 0.25})
        v = erg["vergleiche"][0]
        self.assertEqual(v["urteil"], "ausgesetzt")
        self.assertIn("Referenz ungültig, Wiederholung", v["gruende"])
        with open(md, encoding="utf-8") as f:
            self.assertIn("ausgesetzt", f.read())


if __name__ == "__main__":
    unittest.main()
