"""Sonda temporanea (solo ramo di prova): quali serie intraday dei futures risponde Yahoo."""


def test_sonda():
    import pandas as pd
    import yfinance as yf
    print("yfinance", yf.__version__, pd.Timestamp.now(tz="UTC"))
    for t in ["ES=F", "ESH27.CME", "NQH27.CME", "RTYH27.CME", "CLG27.NYM", "GCG27.CMX", "^VIX", "SPY"]:
        for per, itv in [("5d", "15m"), ("2d", "15m"), ("1d", "15m"), ("1d", "1m"), ("5d", "5m"), ("5d", "30m"),
                         ("5d", "60m"), ("10d", "1d")]:
            try:
                h = yf.Ticker(t).history(period=per, interval=itv, auto_adjust=False)
                v = h.dropna(subset=["Close"]) if len(h) else h
                print(t, per, itv, len(h), len(v), (v.index[0], v.index[-1], round(float(v.Close.iloc[-1]), 2)) if len(v) else "VUOTO")
            except Exception as e:
                print(t, per, itv, "ERR", type(e).__name__, str(e)[:150])
        try:
            m = yf.Ticker(t).fast_info
            print(t, "fast_info", m.last_price, m.previous_close)
        except Exception as e:
            print(t, "fast_info ERR", type(e).__name__, str(e)[:100])
        try:
            i = yf.Ticker(t).get_history_metadata()
            print(t, "meta", {k: i.get(k) for k in ("regularMarketPrice", "regularMarketTime", "chartPreviousClose", "previousClose", "dataGranularity")})
        except Exception as e:
            print(t, "meta ERR", str(e)[:100])
    assert False, "sonda: stampa i risultati"
