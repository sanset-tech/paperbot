"""lab_data.json non deve tornare alla seduta prima se Yahoo svuota la barra appena chiusa (caso reale 23/12/2026)."""
import json
import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lab_data  # noqa: E402


def _yf_finto(serie):
    class Ticker:
        def __init__(self, t):
            pass

        def history(self, **k):
            return serie["df"].copy()
    return types.SimpleNamespace(Ticker=Ticker)


def _serie(fine):
    idx = pd.bdate_range(end=fine, periods=60, tz="America/New_York")
    c = 100 + np.arange(60) * 0.5
    return pd.DataFrame({"Open": c - 0.2, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1e6}, index=idx)


def test_barra_svuotata_da_yahoo_non_fa_tornare_indietro(tmp_path, monkeypatch):
    serie = {"df": _serie("2026-12-22")}
    monkeypatch.setitem(sys.modules, "yfinance", _yf_finto(serie))
    monkeypatch.setattr(lab_data, "__file__", str(tmp_path / "lab_data.py"))
    monkeypatch.setattr(lab_data, "market_snapshot", lambda: {})
    monkeypatch.setattr(lab_data, "closed_bars", lambda df, now: df)
    out = tmp_path / "docs" / "lab_data.json"

    lab_data.main()  # 00:26 UTC: barra del 22/12 completa
    prima = json.loads(out.read_text(encoding="utf-8"))
    assert prima["ultima_candela_chiusa"] == "2026-12-22"

    serie["df"].iloc[-1] = np.nan  # 02:12 UTC: Yahoo la svuota
    lab_data.main()
    dopo = json.loads(out.read_text(encoding="utf-8"))
    assert dopo["ultima_candela_chiusa"] == "2026-12-22"
    spy = dict(dopo["tickers"]["SPY"])
    assert spy.pop("candela_conservata") is True
    assert spy == prima["tickers"]["SPY"]

    serie["df"] = _serie("2026-12-23")  # Yahoo torna a posto: vince il dato nuovo
    lab_data.main()
    fine = json.loads(out.read_text(encoding="utf-8"))
    assert fine["ultima_candela_chiusa"] == "2026-12-23"
    assert "candela_conservata" not in fine["tickers"]["SPY"]


def test_file_pubblicato_assente_o_rotto(tmp_path):
    assert lab_data.carica_pubblicato(tmp_path / "manca.json") == {}
    (tmp_path / "rotto.json").write_text("{", encoding="utf-8")
    assert lab_data.carica_pubblicato(tmp_path / "rotto.json") == {}
