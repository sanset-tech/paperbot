"""Staffetta dei prezzi: un job lungo che, finito il suo tempo, avvia da solo il successivo.

Diagnosi 17-21/12/2026: lo scheduler di GitHub consegna i cron con 3-6 ore di ritardo (ciclo '31 10'
partito alle 16:45 il 17/12 e alle 16:24 il 18/12; 5 eventi prezzi su ~40 al giorno). Un ciclo lungo non
basta se è il suo AVVIO a dipendere dal cron. Gli avvii manuali (workflow_dispatch) invece partono subito.

Come funziona: ogni job dura al massimo DURATA_JOB (345 min, sotto il timeout di 358). Nella finestra
lun-ven 10:30-21:20 UTC fa un giro di prezzi ogni 15 minuti (allineati a :00/:15/:30/:45); fuori dalla
finestra dorme (nessun commit, nessuna chiamata a Yahoo). Allo scadere avvia il job successivo con il
token interno di GitHub (vale solo per questo repo e scade a fine esecuzione: niente chiavi nuove).
- Il venerdì dopo la finestra la staffetta si ferma (prossima finestra a più di 24 ore): niente job nel
  weekend. La riavviano i cron di domenica sera / lunedì notte, con 9-14 ore di margine sul ritardo.
- Niente giri a raffica: il successore parte solo dopo che questo job ha lavorato per tutti i suoi 345
  minuti. Se un job si interrompe prima (errore, timeout, annullato) non avvia nessuno: la staffetta si
  ferma e la riprende il primo cron.
- Mai due staffette insieme: tutti i job della staffetta stanno nel gruppo di concurrency 'prezzi-ciclo'
  (al massimo uno in esecuzione e uno in attesa; il più nuovo in attesa sostituisce il precedente).

Uso: python scripts/staffetta.py   (GITHUB_TOKEN e GITHUB_REPOSITORY servono solo per avviare il successore)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

INIZIO_FINESTRA = (10, 30)  # UTC: pre-apertura europea/USA, come il vecchio ciclo '31 10'
FINE_FINESTRA = (21, 20)    # UTC: ultimo giro alle 21:15, dopo la chiusura USA (21:00 d'inverno)
INTERVALLO = timedelta(minutes=15)
DURATA_JOB = timedelta(minutes=345)
ATTESA_MAX = timedelta(hours=24)
WORKFLOW = "quotes.yml"
GIRO_CMD = ["bash", "scripts/ciclo_prezzi.sh", "singolo"]


def finestra(t: datetime) -> tuple[datetime, datetime]:
    """Finestra lun-ven in corso o prossima (inizio, fine) con fine > t."""
    t = t.astimezone(timezone.utc)
    for i in range(8):
        d = (t + timedelta(days=i)).date()
        if d.weekday() >= 5:
            continue
        a = datetime(d.year, d.month, d.day, *INIZIO_FINESTRA, tzinfo=timezone.utc)
        b = datetime(d.year, d.month, d.day, *FINE_FINESTRA, tzinfo=timezone.utc)
        if b > t:
            return a, b
    raise RuntimeError("nessuna finestra trovata")  # impossibile


def esegui(inizio: datetime, adesso, dormi, giro, log=print) -> bool:
    """Lavora fino a inizio+DURATA_JOB. Ritorna True se va avviato il job successivo."""
    scadenza = inizio + DURATA_JOB
    primo = True
    while True:
        ora = adesso()
        if ora >= scadenza:
            break
        a, b = finestra(ora)
        if a - ora > ATTESA_MAX:
            log(f"staffetta: prossima finestra {a:%a %d/%m %H:%M} UTC, oltre 24 ore: mi fermo (weekend)")
            return False
        if ora < a:
            fino = min(a, scadenza)
            log(f"staffetta: attesa fino alle {fino:%H:%M} UTC")
            dormi((fino - ora).total_seconds())
            continue
        giro(primo)
        primo = False
        ora = adesso()
        k = (ora - a) // INTERVALLO + 1
        prossimo = min(a + k * INTERVALLO, b, scadenza)
        if prossimo > ora:
            dormi((prossimo - ora).total_seconds())
    ora = adesso()
    a, _ = finestra(ora)
    if a - ora > ATTESA_MAX:
        log("staffetta: weekend, nessun successore")
        return False
    return True


def _giro(primo: bool) -> None:
    # Primo giro del job: salta se i prezzi hanno meno di 15 minuti (cambio di job a metà finestra:
    # il job precedente ha appena pubblicato). Dopo, un giro ogni 15 minuti sempre.
    env = dict(os.environ, SALTA_SE_MIN="15" if primo else "0")
    r = subprocess.run(GIRO_CMD, env=env)
    if r.returncode != 0:
        print("::warning::staffetta: giro prezzi non riuscito, continuo")


def avvia_successore() -> None:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("staffetta: GITHUB_TOKEN/GITHUB_REPOSITORY mancanti, successore non avviato")
        return
    url = f"https://api.github.com/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches"
    dati = json.dumps({"ref": "main", "inputs": {"staffetta": "si"}}).encode()
    req = urllib.request.Request(url, data=dati, method="POST", headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    for tentativo in range(3):
        try:
            urllib.request.urlopen(req, timeout=30).read()
            print("staffetta: successore avviato")
            return
        except Exception as e:  # rete o API: riprova, poi lascia la ripresa ai cron
            print(f"::warning::staffetta: avvio successore non riuscito ({e}), tentativo {tentativo + 1}")
            time.sleep(10)


def main() -> int:
    adesso = lambda: datetime.now(timezone.utc)
    inizio = adesso()
    if esegui(inizio, adesso, lambda s: time.sleep(max(0.0, s)), _giro):
        avvia_successore()
    return 0


if __name__ == "__main__":
    sys.exit(main())
