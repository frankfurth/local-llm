"""Client für `/v1/systemone` (Entscheidungsmodelle) und Normalisierung der Antworten.

Antwortformat laut Ollama-API, je Frage unter `answers.<name>`:
  choice: {choice, probabilities{option: p}, confidence}
  noul:   {noul: p}
  score:  {score, legend{"0": …}, probabilities{"0": p, …}, confidence}
`confidence` ist ein Entropiemaß des Servers (1 − H(p)/ln N, ungeeicht) und wird nur mitgeschrieben.
Die Konfidenz der Bench ist bei allen Typen die Wahrscheinlichkeit der gewählten Antwort.
"""
import base64
import json
import time
import urllib.error
import urllib.request

TOLERANZ = 0.01


def frage(base_url, model, state, questions, images=None, schluessel=None, timeout=300):
    """POST nach {base_url}/v1/systemone. Gibt (HTTP-Status, Body, Sekunden) zurück, nie eine Ausnahme.

    Status 0 heißt: keine HTTP-Antwort (Verbindung abgelehnt, Zeitüberschreitung)."""
    nutzlast = {"model": model, "state": state, "questions": questions}
    if images:
        nutzlast["images"] = [base64.b64encode(b).decode() for b in images]
    kopf = {"Content-Type": "application/json"}
    if schluessel:
        kopf["Authorization"] = f"Bearer {schluessel}"
    req = urllib.request.Request(base_url.rstrip("/") + "/v1/systemone",
                                 data=json.dumps(nutzlast).encode(), headers=kopf, method="POST")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            roh = r.read()
            status = r.status
        try:
            body = json.loads(roh)
        except ValueError:
            body = {"fehler": "kein JSON"}
        return status, body, time.monotonic() - t0
    except urllib.error.HTTPError as e:
        return e.code, {"fehler": f"HTTP {e.code}"}, time.monotonic() - t0
    except Exception as e:  # Netz, Timeout, Verbindungsabbruch
        return 0, {"fehler": type(e).__name__}, time.monotonic() - t0


def _zahl(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _verteilung_ok(p, schluessel):
    """Genau die gefragten Optionen bzw. Stufen, jede in [0, 1], Summe 1 ± 0,01."""
    if not isinstance(p, dict) or set(p) != set(schluessel):
        return False
    if not all(_zahl(v) and 0.0 <= v <= 1.0 for v in p.values()):
        return False
    return abs(sum(p.values()) - 1.0) <= TOLERANZ + 1e-9  # 0,99 und 1,01 gelten trotz Gleitkomma


def gueltig(questions, answers):
    """True, wenn jede Frage beantwortet ist und die Wahrscheinlichkeiten stimmen. Wirft nie."""
    if not isinstance(answers, dict):
        return False
    for name, q in questions.items():
        a = answers.get(name)
        if not isinstance(a, dict):
            return False
        typ = q.get("type")
        if typ == "noul":
            if not (_zahl(a.get("noul")) and 0.0 <= a["noul"] <= 1.0):
                return False
        elif typ == "choice":
            optionen = list(q.get("criteria") or {})
            wahl = a.get("choice")
            if not isinstance(wahl, str) or not _verteilung_ok(a.get("probabilities"), optionen) \
                    or wahl not in optionen:
                return False
        elif typ == "score":
            stufen = [str(i) for i in range(len(q.get("criteria") or []))]
            if not _verteilung_ok(a.get("probabilities"), stufen):
                return False
        else:
            return False
    return True


def lies(typ, antwort):
    """Normalisiert eine gültige Antwort: wahl, konfidenz (p der Wahl), server_konfidenz, p."""
    if typ == "noul":
        p = float(antwort["noul"])
        wahl = p >= 0.5  # genau 0,5 zählt als ja
        return {"wahl": wahl, "konfidenz": p if wahl else 1.0 - p, "server_konfidenz": None, "p": p}
    probs = antwort["probabilities"]
    if typ == "choice":
        wahl = antwort["choice"]
        return {"wahl": wahl, "konfidenz": float(probs[wahl]),
                "server_konfidenz": antwort.get("confidence"), "p": probs}
    if typ == "score":
        # wahrscheinlichste Stufe; bei Gleichstand die niedrigere
        stufen = sorted((int(k), float(v)) for k, v in probs.items())
        wahl, konf = max(stufen, key=lambda kv: (kv[1], -kv[0]))
        return {"wahl": wahl, "konfidenz": konf,
                "server_konfidenz": antwort.get("confidence"), "p": probs}
    raise ValueError(f"unbekannter Typ {typ!r}")
