"""Dividendi nel portafoglio dal vivo: accredito allo stacco, una volta sola, mai nel backtest."""
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_paper
from bot import data as dmod
from bot.broker import PaperBroker, Position


def conto(fills, curve, qty=0, cash=1000.0):
    b = PaperBroker(cash=cash, commission_pct=0, commission_min=0, slippage_pct=0, peak_equity=cash)
    b.fills = [{"date": d, "ticker": "X", "side": s, "qty": q, "price": 10, "fee": 0, "reason": ""} for d, s, q in fills]
    b.equity_curve = [list(c) for c in curve]
    b.last_processed = curve[-1][0]
    if qty:
        b.positions["X"] = Position("X", qty, 10.0, fills[0][0], 0.0)
        b.last_price["X"] = 10.0
    return b


def test_incassa_chi_possiede_il_giorno_prima_dello_stacco():
    curve = [("2026-12-18", 1000.0), ("2026-12-21", 1000.0)]
    assert conto([("2026-12-18", "BUY", 5)], curve, 5).credit_dividends({"X": {"2026-12-21": 0.8}})
    # comprato nel giorno di stacco: niente dividendo
    assert not conto([("2026-12-21", "BUY", 5)], curve, 5).credit_dividends({"X": {"2026-12-21": 0.8}})
    # venduto all'apertura del giorno di stacco: il dividendo spetta
    b = conto([("2026-12-18", "BUY", 5), ("2026-12-21", "SELL", 5)], curve)
    b.credit_dividends({"X": {"2026-12-21": 0.8}})
    assert b.cash == pytest.approx(1004.0)


def test_una_volta_sola_e_mai_in_anticipo():
    b = conto([("2026-12-18", "BUY", 5)], [("2026-12-18", 1000.0), ("2026-12-21", 1000.0)], 5)
    divs = {"X": {"2026-12-21": 0.8, "2026-12-30": 9.0}}
    b.credit_dividends(divs)
    assert b.credit_dividends(divs) == [] and b.cash == pytest.approx(1004.0)
    b = PaperBroker.from_dict(json.loads(json.dumps(b.to_dict())))  # sopravvive a salvataggio e rilettura
    assert b.credit_dividends(divs) == [] and b.dividends[0]["amount"] == 4.0


def test_accredito_in_ritardo_corregge_la_curva_dallo_stacco():
    b = conto([("2026-12-17", "BUY", 5)], [("2026-12-18", 1000.0), ("2026-12-21", 998.0), ("2026-12-22", 1001.0)], 5)
    b.credit_dividends({"X": {"2026-12-21": 0.8}})
    assert b.equity_curve == [["2026-12-18", 1000.0], ["2026-12-21", 1002.0], ["2026-12-22", 1005.0]]
    assert b.peak_equity == 1005.0


def test_stato_vecchio_senza_dividendi_si_carica():
    d = conto([], [("2026-12-18", 1000.0)]).to_dict()
    del d["dividends"]
    assert PaperBroker.from_dict(d).dividends == []


def test_lettura_da_yahoo_con_plusvalenze_e_split():
    idx = pd.DatetimeIndex(["2026-12-18", "2026-12-21", "2026-12-22"], tz="America/New_York")
    raw = pd.DataFrame({"Close": 1.0, "Dividends": [0, 0.5, 0], "Capital Gains": [0, 0.25, 0], "Stock Splits": [0, 0, 2.0]}, index=idx)
    assert dmod.corporate_actions(raw) == ({"2026-12-21": 0.75}, {"2026-12-22": 2.0})
    assert dmod.corporate_actions(None) == ({}, {})


def test_split_su_posizione_aperta_ferma_il_bot():
    b = conto([("2026-12-17", "BUY", 5)], [("2026-12-18", 1000.0)], 5)
    assert run_paper.unprocessed_splits(b, {"X": {"2026-12-21": 2.0}}) == {"X": {"2026-12-21": 2.0}}
    assert run_paper.unprocessed_splits(b, {"X": {"2026-12-10": 2.0}, "Y": {"2026-12-21": 2.0}}) == {}


def test_equity_csv_riscritto_solo_se_ci_sono_accrediti(tmp_path):
    b = conto([("2026-12-17", "BUY", 5)], [("2026-12-18", 1000.0), ("2026-12-21", 998.0)], 5)
    assert run_paper.credit_dividends(b, {}, tmp_path) == [] and not (tmp_path / "equity.csv").exists()
    run_paper.credit_dividends(b, {"X": {"2026-12-21": 0.8}}, tmp_path)
    assert (tmp_path / "equity.csv").read_text().split() == ["date,equity", "2026-12-18,1000.0", "2026-12-21,1002.0"]


def test_il_backtest_non_accredita_dividendi():
    import inspect
    import run_backtest
    from bot import engine
    assert "dividend" not in inspect.getsource(run_backtest) + inspect.getsource(engine)


def test_dividendo_mancante_su_yahoo_si_prende_dal_file(tmp_path):
    f = tmp_path / "d.csv"
    f.write_text("# nota\ndate,ticker,per_share,fonte\n2026-12-21,DBC,0.8643,prova\n")
    man = dmod.manual_dividends(f)
    assert man == {"DBC": {"2026-12-21": 0.8643}} and dmod.manual_dividends(tmp_path / "no.csv") == {}
    assert dmod.missing_dividends(man["DBC"], {"2025-12-22": 0.7442}) == {"2026-12-21": 0.8643}
    assert dmod.missing_dividends(man["DBC"], {"2026-12-22": 0.86}) == {}  # Yahoo lo ha: vince Yahoo


def test_prezzi_rettificati_per_il_dividendo_mancante():
    idx = pd.DatetimeIndex(["2026-12-17", "2026-12-18", "2026-12-21"])
    df = pd.DataFrame({c: [20.0, 10.0, 9.0] for c in ("Open", "High", "Low", "Close")} | {"Volume": [1.0, 1, 1]}, index=idx)
    out = dmod.apply_missing(df, {"2026-12-21": 1.0})
    assert out["Close"].tolist() == pytest.approx([18.0, 9.0, 9.0]) and out["Volume"].tolist() == [1, 1, 1]
    assert dmod.apply_missing(df, {"2026-12-22": 1.0}).equals(df)  # stacco non ancora avvenuto


def test_stesso_dividendo_con_data_vicina_non_si_accredita_due_volte():
    b = conto([("2026-12-10", "BUY", 5)], [("2026-12-18", 1000.0), ("2026-12-22", 1000.0)], 5)
    b.credit_dividends({"X": {"2026-12-21": 0.8}})
    assert b.credit_dividends({"X": {"2026-12-22": 0.8}}) == []
