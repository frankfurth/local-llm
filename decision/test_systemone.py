import base64
import socket
import unittest

from schein_server import ScheinServer
import systemone

CHOICE = {"type": "choice", "choice": "erstattung",
          "probabilities": {"erstattung": 0.8, "unklar": 0.2}, "confidence": 0.28}
NOUL = {"noul": 0.19}
SCORE = {"type": "score", "score": 1.1, "legend": {"0": "a", "1": "b", "2": "c", "3": "d"},
         "probabilities": {"2": 0.2, "0": 0.1, "1": 0.7, "3": 0.0}, "confidence": 0.4}
FRAGEN = {
    "thema": {"type": "choice", "instructions": "Thema?",
              "criteria": {"erstattung": "Rechnung", "unklar": "offen"}},
    "dringend": {"type": "noul", "instructions": "Heute?"},
    "ton": {"type": "score", "instructions": "Ton?", "criteria": ["a", "b", "c", "d"]},
}


def freier_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class TestFrage(unittest.TestCase):
    def test_frage_sendet_format(self):
        srv = ScheinServer(lambda b: (200, {"answers": {"thema": CHOICE}}))
        try:
            status, body, s = systemone.frage(srv.url, "m1", "Hallo", {"thema": FRAGEN["thema"]},
                                              images=[b"\x89PNG"], schluessel="ge42")
        finally:
            srv.stop()
        self.assertEqual(status, 200)
        self.assertEqual(body, {"answers": {"thema": CHOICE}})
        self.assertGreater(s, 0)
        anfrage = srv.anfragen[0]
        self.assertEqual(anfrage["pfad"], "/v1/systemone")
        self.assertEqual(anfrage["body"]["model"], "m1")
        self.assertEqual(anfrage["body"]["state"], "Hallo")
        self.assertEqual(anfrage["body"]["questions"], {"thema": FRAGEN["thema"]})
        self.assertEqual(anfrage["body"]["images"], [base64.b64encode(b"\x89PNG").decode()])
        self.assertEqual(anfrage["auth"], "Bearer ge42")

    def test_frage_ohne_bilder_ohne_feld(self):
        srv = ScheinServer(lambda b: (200, {"answers": {}}))
        try:
            systemone.frage(srv.url, "m1", "Hallo", {})
        finally:
            srv.stop()
        self.assertNotIn("images", srv.anfragen[0]["body"])
        self.assertIsNone(srv.anfragen[0]["auth"])

    def test_frage_fehler(self):
        srv = ScheinServer(lambda b: (400, {"error": "kaputt"}))
        try:
            status, body, _ = systemone.frage(srv.url, "m1", "x", {})
        finally:
            srv.stop()
        self.assertEqual(status, 400)
        self.assertIn("fehler", body)

    def test_frage_toter_port(self):
        status, body, s = systemone.frage(f"http://127.0.0.1:{freier_port()}", "m1", "x", {}, timeout=2)
        self.assertEqual(status, 0)
        self.assertIn("fehler", body)


class TestLies(unittest.TestCase):
    def test_lies_choice(self):
        r = systemone.lies("choice", CHOICE)
        self.assertEqual(r["wahl"], "erstattung")
        self.assertEqual(r["konfidenz"], 0.8)
        self.assertEqual(r["server_konfidenz"], 0.28)
        self.assertEqual(r["p"], CHOICE["probabilities"])

    def test_lies_noul_grenze(self):
        r = systemone.lies("noul", {"noul": 0.5})
        self.assertIs(r["wahl"], True)
        self.assertEqual(r["konfidenz"], 0.5)
        r = systemone.lies("noul", NOUL)
        self.assertIs(r["wahl"], False)
        self.assertAlmostEqual(r["konfidenz"], 0.81)
        self.assertEqual(r["p"], 0.19)
        self.assertIsNone(r["server_konfidenz"])

    def test_lies_score(self):
        r = systemone.lies("score", SCORE)
        self.assertEqual(r["wahl"], 1)
        self.assertIsInstance(r["wahl"], int)
        self.assertEqual(r["konfidenz"], 0.7)
        self.assertEqual(r["server_konfidenz"], 0.4)

    def test_lies_score_gleichstand_niedrigere_stufe(self):
        r = systemone.lies("score", {"probabilities": {"2": 0.5, "1": 0.5, "0": 0.0, "3": 0.0}})
        self.assertEqual(r["wahl"], 1)


class TestGueltig(unittest.TestCase):
    def test_gueltig(self):
        self.assertTrue(systemone.gueltig(FRAGEN, {"thema": CHOICE, "dringend": NOUL, "ton": SCORE}))
        self.assertTrue(systemone.gueltig({"dringend": FRAGEN["dringend"]}, {"dringend": {"noul": 0.5}}))

    def test_ungueltig(self):
        ok = {"thema": CHOICE, "dringend": NOUL, "ton": SCORE}
        fehlt = {"thema": CHOICE, "dringend": NOUL}
        self.assertFalse(systemone.gueltig(FRAGEN, fehlt))
        summe = dict(ok, thema=dict(CHOICE, probabilities={"erstattung": 0.7, "unklar": 0.2}))
        self.assertFalse(systemone.gueltig(FRAGEN, summe))
        fremd = dict(ok, thema=dict(CHOICE, choice="angebot"))
        self.assertFalse(systemone.gueltig(FRAGEN, fremd))
        self.assertFalse(systemone.gueltig(FRAGEN, dict(ok, dringend={"noul": 1.2})))
        self.assertFalse(systemone.gueltig(FRAGEN, dict(ok, dringend={})))
        ohne_p = dict(ok, ton={"score": 1.0})
        self.assertFalse(systemone.gueltig(FRAGEN, ohne_p))
        negativ = dict(ok, ton=dict(SCORE, probabilities={"0": -0.1, "1": 1.1, "2": 0.0, "3": 0.0}))
        self.assertFalse(systemone.gueltig(FRAGEN, negativ))
        self.assertFalse(systemone.gueltig(FRAGEN, None))

    def test_unvollstaendige_verteilung(self):
        ok = {"thema": CHOICE, "dringend": NOUL, "ton": SCORE}
        nur_eine = dict(ok, thema=dict(CHOICE, probabilities={"erstattung": 1.0}))
        self.assertFalse(systemone.gueltig(FRAGEN, nur_eine))
        fremde_option = dict(ok, thema=dict(CHOICE, probabilities={"erstattung": 0.8, "angebot": 0.2}))
        self.assertFalse(systemone.gueltig(FRAGEN, fremde_option))
        drei_stufen = dict(ok, ton=dict(SCORE, probabilities={"0": 0.2, "1": 0.7, "2": 0.1}))
        self.assertFalse(systemone.gueltig(FRAGEN, drei_stufen))
        stufe_4 = dict(ok, ton=dict(SCORE, probabilities={"1": 0.7, "2": 0.2, "3": 0.0, "4": 0.1}))
        self.assertFalse(systemone.gueltig(FRAGEN, stufe_4))

    def test_falsche_typen_ohne_ausnahme(self):
        ok = {"thema": CHOICE, "dringend": NOUL, "ton": SCORE}
        for kaputt in ([], {}, None, 3):
            self.assertFalse(systemone.gueltig(FRAGEN, dict(ok, thema=dict(CHOICE, choice=kaputt))))
        self.assertFalse(systemone.gueltig(FRAGEN, dict(ok, thema=dict(CHOICE, probabilities=[0.8, 0.2]))))
        self.assertFalse(systemone.gueltig(FRAGEN, dict(ok, dringend={"noul": "0.5"})))
        self.assertFalse(systemone.gueltig(FRAGEN, dict(ok, ton=[])))

    def test_summe_toleranz(self):
        def mit(a, b):
            return {"thema": dict(CHOICE, probabilities={"erstattung": a, "unklar": b})}
        thema = {"thema": FRAGEN["thema"]}
        self.assertTrue(systemone.gueltig(thema, mit(0.79, 0.2)))    # 0,99
        self.assertTrue(systemone.gueltig(thema, mit(0.81, 0.2)))    # 1,01
        self.assertFalse(systemone.gueltig(thema, mit(0.789, 0.2)))  # 0,989
        self.assertFalse(systemone.gueltig(thema, mit(0.811, 0.2)))  # 1,011


if __name__ == "__main__":
    unittest.main()
