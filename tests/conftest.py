# SOLO DIAGNOSTICA (branch prova, mai su main): stampa i dati Yahoo dei futures per la verifica del rollover.
import json


def pytest_terminal_summary(terminalreporter):
    import pandas as pd
    import yfinance as yf
    out = {}
    for t in ["ES=F", "ESZ26.CME", "ESH27.CME", "NQ=F", "NQZ26.CME", "NQH27.CME", "RTY=F", "RTYH27.CME", "CL=F", "GC=F", "SPY"]:
        r = {}
        try:
            d = yf.Ticker(t).history(period="15d", interval="1d", auto_adjust=False)
            r["d"] = [[str(i), round(float(c), 2)] for i, c in d["Close"].dropna().items()]
            m = yf.Ticker(t).history(start="2026-12-09", interval="15m", auto_adjust=False)
            m = m.dropna(subset=["Close"])
            ny = m.index.tz_convert("America/New_York")
            keep = []
            for i, (ts, c) in enumerate(zip(ny, m["Close"])):
                hm = ts.hour * 100 + ts.minute
                if (600 <= hm <= 945) or (1500 <= hm <= 1845) or i >= len(m) - 2 or i < 2:
                    keep.append([ts.strftime("%m-%d %H:%M"), round(float(c), 2)])
            r["m"] = keep
            try:
                fi = yf.Ticker(t).fast_info
                r["prev_close"] = float(fi["previous_close"]); r["reg_prev_close"] = float(fi.get("regular_market_previous_close") or 0)
            except Exception as e:
                r["fi_err"] = str(e)[:100]
        except Exception as e:
            r["err"] = str(e)[:200]
        out[t] = r
    terminalreporter.write_line("DIAG_ES_BEGIN")
    for t, r in out.items():
        terminalreporter.write_line(t + " " + json.dumps(r, separators=(",", ":")))
    terminalreporter.write_line("DIAG_ES_END")
