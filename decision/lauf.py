#!/usr/bin/env python3
"""Läufer der Entscheidungs-Bench: schickt alle Fälle nacheinander an `/v1/systemone`.

Eine Anfrage je Fall mit allen Fragen des Falls. Nach jedem Fall stehen seine Zeilen in DATEI.jsonl
(Abbruch verliert nichts), am Ende DATEI.json = {"meta", "zeilen"}. Die Zeilen tragen nie den Text
der Nachricht, nur die Fall-ID. Bestehende Ergebnisdateien werden nicht überschrieben.

Aufruf (Ollama, lokal):
  lauf.py --base-url http://127.0.0.1:11434 --model <modell> --name <zeile> --out <datei>.json \
          --laeufe 2 --kalt-befehl "ollama stop <modell>" --ollama-ps
Aufruf (vLLM, ohne Bilder):
  lauf.py --base-url http://127.0.0.1:<port> --model <modell> --name <zeile> --out <datei>.json \
          --laeufe 2 --nur-text --ladezeit <sekunden bis /health 200>
Den Schlüssel nennt --schluessel-env nur beim Namen der Umgebungsvariable.
"""
import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys

from bilder import bildfaelle, erzeuge
from faelle import fragen_bild, fragen_text, lade
from systemone import frage, gueltig, lies

HIER = os.path.dirname(os.path.abspath(__file__))


def jetzt():
    return datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")


def ollama_ps(befehl="ollama ps"):
    try:
        r = subprocess.run(shlex.split(befehl), capture_output=True, text=True, timeout=60)
        return r.stdout if r.returncode == 0 else f"Fehler: Exit {r.returncode}: {r.stderr.strip()[:200]}"
    except Exception as e:
        return f"Fehler: {type(e).__name__}"


def zeilen_fuer(fall, lauf_nr, status, body, sekunden, kalt):
    fragen = fall["questions"]
    antworten = body.get("answers") if status == 200 and isinstance(body, dict) else None
    if status == 200 and not gueltig(fragen, antworten):
        status = "format"
    aus = []
    for name, q in fragen.items():
        z = {"lauf": lauf_nr, "fall": fall["id"], "art": fall["art"], "frage": name, "typ": q["type"],
             "label": fall["labels"].get(name), "wahl": None, "konfidenz": None, "server_konfidenz": None,
             "p": None, "sekunden": round(sekunden, 4), "status": status, "kalt": kalt}
        if status == 200:
            r = lies(q["type"], antworten[name])
            z.update(wahl=r["wahl"], konfidenz=r["konfidenz"], server_konfidenz=r["server_konfidenz"], p=r["p"])
        aus.append(z)
    return aus


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--name", required=True, help="Zeile im Bericht, z. B. referenz")
    ap.add_argument("--out", required=True, help="DATEI.json; Zwischenstand in DATEI.jsonl")
    ap.add_argument("--laeufe", type=int, default=2)
    ap.add_argument("--nur-text", action="store_true")
    ap.add_argument("--kalt-befehl", help="entlädt das Modell vor Lauf 1, z. B. \"ollama stop <modell>\"")
    ap.add_argument("--schluessel-env", help="Name der Umgebungsvariable mit dem Schlüssel")
    ap.add_argument("--ollama-ps", action="store_true", help="ollama ps vor und nach dem Lauf festhalten")
    ap.add_argument("--ps-befehl", default="ollama ps",
                    help="statt `ollama ps`, z. B. \"ssh -n <host> docker exec <container> ollama ps\"")
    ap.add_argument("--ladezeit", type=float, help="Sekunden bis /health 200 (vLLM)")
    ap.add_argument("--faelle", default=os.path.join(HIER, "faelle.jsonl"))
    ap.add_argument("--bilder", default=os.path.join(HIER, "bilder.json"))
    ap.add_argument("--timeout", type=float, default=300)
    a = ap.parse_args(argv)

    zwischen = os.path.splitext(a.out)[0] + ".jsonl"
    for pfad in (a.out, zwischen):
        if os.path.exists(pfad):
            print(f"{pfad} gibt es schon, nichts überschrieben", file=sys.stderr)
            return 2
    schluessel = None
    if a.schluessel_env:
        schluessel = os.environ.get(a.schluessel_env)
        if not schluessel:
            print(f"Umgebungsvariable {a.schluessel_env} ist leer oder fehlt", file=sys.stderr)
            return 2

    faelle = lade(a.faelle)
    if not a.nur_text:
        for f in bildfaelle(a.bilder):
            f["questions"] = fragen_bild()
            faelle.append(f)
    for f in faelle:
        f.setdefault("questions", fragen_text())

    meta = {"name": a.name, "model": a.model, "base_url": a.base_url, "start": jetzt(), "ende": None,
            "laeufe": a.laeufe, "nur_text": a.nur_text, "faelle": len(faelle),
            "ollama_ps_vor": ollama_ps(a.ps_befehl) if a.ollama_ps else None, "ps_befehl": a.ps_befehl, "ollama_ps_nach": None,
            "ladezeit_s": a.ladezeit, "kalt_befehl": a.kalt_befehl, "kalt_exit": None}
    kalt_offen = False
    if a.kalt_befehl:
        try:
            meta["kalt_exit"] = subprocess.run(shlex.split(a.kalt_befehl), capture_output=True,
                                               timeout=120).returncode
        except Exception as e:
            meta["kalt_exit"] = f"Fehler: {type(e).__name__}"
        kalt_offen = meta["kalt_exit"] == 0

    alle = []
    with open(zwischen, "x", encoding="utf-8") as zw:
        for lauf_nr in range(1, a.laeufe + 1):
            for nr, fall in enumerate(faelle, 1):
                bilder = [erzeuge(fall["images_param"])] if fall["art"] == "bild" else None
                status, body, sek = frage(a.base_url, a.model, fall["state"], fall["questions"], images=bilder,
                                          schluessel=schluessel, timeout=a.timeout)
                zeilen = zeilen_fuer(fall, lauf_nr, status, body, sek, kalt_offen)
                kalt_offen = False
                for z in zeilen:
                    zw.write(json.dumps(z, ensure_ascii=False) + "\n")
                zw.flush()
                os.fsync(zw.fileno())
                alle.extend(zeilen)
                print(f"Lauf {lauf_nr} Fall {nr}/{len(faelle)} {fall['id']} Status {zeilen[0]['status']} "
                      f"{sek:.2f} s", flush=True)

    meta["ende"] = jetzt()
    if a.ollama_ps:
        meta["ollama_ps_nach"] = ollama_ps(a.ps_befehl)
    with open(a.out, "x", encoding="utf-8") as f:
        json.dump({"meta": meta, "zeilen": alle}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
