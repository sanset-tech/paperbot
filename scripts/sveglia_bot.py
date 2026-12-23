"""Sveglia del bot: avvia Paperbot se GitHub ha saltato tutti i suoi giri dopo l'ultima chiusura.

Diagnosi 11/12/2026: lo scheduler di GitHub non ha creato nessuna esecuzione programmata per ~20 ore
(dopo le 07:57 UTC del 10/12): saltati i giri di Paperbot delle 22:07 e 23:41 del 10/12 e delle 06:07
dell'11/12, bot fermo al 09/12. Gli eventi di 'Prezzi in diretta' invece sono arrivati (in ritardo,
alle 03:41, 05:44 e 06:33 UTC) e ogni giorno ce ne sono molti di più.

Regola: dopo le 22:05 UTC di ogni giorno lun-ven deve esistere almeno un'esecuzione di Paperbot (di
qualunque tipo e esito). Se non c'è, questo script la avvia (workflow_dispatch, azione 'esegui').
Il bot lavora solo su barre chiuse e non invia ordini ad Alpaca a mercato aperto: un giro in più non
fa danni (nei festivi dice solo "Nessuna nuova barra"). Lo chiama ogni esecuzione di 'Prezzi in diretta'
e, alle 22:10 UTC, la staffetta (scripts/staffetta.py).

Uso: python scripts/sveglia_bot.py   (servono GITHUB_TOKEN e GITHUB_REPOSITORY; senza, non fa nulla)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

ORA_LIMITE_UTC = (22, 5)  # dopo la chiusura USA (21:00 UTC d'inverno, 20:00 d'estate) con margine
WORKFLOW = "paperbot.yml"


def orario_limite(adesso: datetime) -> datetime:
    """Ultimo istante lun-ven alle 22:05 UTC non successivo ad 'adesso'."""
    adesso = adesso.astimezone(timezone.utc)
    giorno = adesso.replace(hour=ORA_LIMITE_UTC[0], minute=ORA_LIMITE_UTC[1], second=0, microsecond=0)
    if giorno > adesso:
        giorno -= timedelta(days=1)
    while giorno.weekday() >= 5:  # sabato, domenica
        giorno -= timedelta(days=1)
    return giorno


def serve_avvio(adesso: datetime, creati: list[datetime]) -> bool:
    """Vero se nessuna esecuzione di Paperbot è stata creata dopo l'ultimo orario limite."""
    limite = orario_limite(adesso)
    return not any(c >= limite for c in creati)


def _api(metodo: str, url: str, token: str, dati: dict | None = None):
    corpo = json.dumps(dati).encode() if dati is not None else None
    req = urllib.request.Request(url, data=corpo, method=metodo, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        testo = r.read().decode() or "null"
        return json.loads(testo)


def _data(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def main() -> int:
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        print("sveglia: GITHUB_TOKEN/GITHUB_REPOSITORY mancanti, non faccio nulla")
        return 0
    base = f"https://api.github.com/repos/{repo}/actions/workflows/{WORKFLOW}"
    runs = _api("GET", f"{base}/runs?per_page=10", token)["workflow_runs"]
    creati = [_data(r["created_at"]) for r in runs]
    adesso = datetime.now(timezone.utc)
    limite = orario_limite(adesso)
    if not serve_avvio(adesso, creati):
        print(f"sveglia: Paperbot già partito dopo {limite:%Y-%m-%d %H:%M} UTC, nulla da fare")
        return 0
    ultimo = max(creati).strftime("%Y-%m-%d %H:%M") if creati else "mai"
    print(f"::warning::sveglia: nessun Paperbot dopo {limite:%Y-%m-%d %H:%M} UTC (ultimo {ultimo}), lo avvio")
    _api("POST", f"{base}/dispatches", token, {"ref": "main", "inputs": {"azione": "esegui"}})
    return 0


if __name__ == "__main__":
    sys.exit(main())
