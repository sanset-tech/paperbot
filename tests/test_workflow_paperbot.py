"""Il workflow Paperbot deve aggiornare anche le candele chiuse del laboratorio (diagnosi 15/12)."""
from pathlib import Path

WF = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "paperbot.yml"


def _blocchi():
    """Divide il file nei passi ('      - ...') senza bisogno di PyYAML (non installato nei test di CI)."""
    blocchi, cur = [], None
    for riga in WF.read_text(encoding="utf-8").splitlines():
        if riga.startswith("      - "):
            cur = [riga]
            blocchi.append(cur)
        elif cur is not None:
            cur.append(riga)
    return ["\n".join(b) for b in blocchi]


def test_paperbot_aggiorna_lab_data_dopo_il_bot_senza_bloccare():
    passi = _blocchi()
    idx = lambda testo: next(i for i, b in enumerate(passi) if testo in b)
    i = idx("run: python lab_data.py")
    assert "continue-on-error: true" in passi[i]  # un errore dei dati non deve fermare il salvataggio
    assert "'backtest'" in passi[i] and "aggiorna_solo_dashboard" not in passi[i]
    assert idx("name: Esegui il bot") < i < idx("name: Salva stato e dashboard nel repository")
