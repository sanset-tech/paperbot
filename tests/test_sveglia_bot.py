"""Test di scripts/sveglia_bot.py con gli orari reali del guasto del 10-11/12/2026 (nessuna rete)."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "sveglia_bot", Path(__file__).resolve().parent.parent / "scripts" / "sveglia_bot.py")
sveglia = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sveglia)


def t(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


# Esecuzioni di Paperbot create davvero da GitHub prima del guasto
RUNS_REALI = [t("2026-12-08T23:03"), t("2026-12-09T00:38"), t("2026-12-09T07:50"),
              t("2026-12-09T23:14"), t("2026-12-10T00:45"), t("2026-12-10T07:57")]


def test_caso_reale_11_12_avvia_il_bot():
    # 'Prezzi in diretta' partito in ritardo alle 03:41 UTC dell'11/12: nessun Paperbot dopo il 10/12 22:30
    assert sveglia.serve_avvio(t("2026-12-11T03:41"), RUNS_REALI)


def test_giro_normale_non_avvia():
    # 10/12 05:41: il bot era già partito alle 23:14 del 09/12
    assert not sveglia.serve_avvio(t("2026-12-10T05:41"), RUNS_REALI)
    # 10/12 13:00: il limite è ancora il 09/12 22:30
    assert not sveglia.serve_avvio(t("2026-12-10T13:00"), RUNS_REALI)


def test_prima_delle_22_30_il_limite_e_il_giorno_prima():
    assert sveglia.orario_limite(t("2026-12-10T22:29")) == t("2026-12-09T22:30")
    assert sveglia.orario_limite(t("2026-12-10T22:30")) == t("2026-12-10T22:30")


def test_fine_settimana_e_lunedi_guardano_il_venerdi():
    assert sveglia.orario_limite(t("2026-12-13T12:00")) == t("2026-12-11T22:30")  # domenica
    assert sveglia.orario_limite(t("2026-12-14T11:00")) == t("2026-12-11T22:30")  # lunedì mattina
    # giro del sabato 06:07 presente: lunedì mattina nulla da fare
    assert not sveglia.serve_avvio(t("2026-12-14T11:00"), [t("2026-12-12T07:10")])


def test_senza_token_non_fa_nulla(monkeypatch, capsys):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert sveglia.main() == 0
    assert "non faccio nulla" in capsys.readouterr().out
