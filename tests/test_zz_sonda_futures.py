"""Sonda temporanea (solo ramo di prova): market_snapshot sui dati veri."""
import json


def test_sonda():
    import pandas as pd
    import yfinance as yf
    import lab_data
    print("SONDA", pd.Timestamp.now(tz="UTC"))
    for t, v in lab_data.market_snapshot().items():
        print("SONDA", t, json.dumps(v))
    for t in ["ESH27.CME", "CLG27.NYM", "GCG27.CMX"]:
        d = yf.Ticker(t).history(period="10d", interval="1d", auto_adjust=False)
        print("SONDA", t, [(str(i.date()), round(float(c), 2)) for i, c in d.Close.items()])
    assert False, "sonda"
