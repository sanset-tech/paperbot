# SOLO DIAGNOSTICA (branch prova, mai su main)
import json


def pytest_terminal_summary(terminalreporter):
    import yfinance as yf
    import lab_data
    s = lab_data.market_snapshot()
    terminalreporter.write_line("DIAG_SNAP " + json.dumps({k: v for k, v in s.items() if k in ("ES=F", "CL=F", "GC=F")}, default=str))
    for t in ["CL=F", "CLF27.NYM", "CLG27.NYM", "GC=F", "GCG27.CMX", "GCJ27.CMX"]:
        try:
            d = yf.Ticker(t).history(period="8d", interval="1d", auto_adjust=False)
            m = yf.Ticker(t).history(period="2d", interval="15m", auto_adjust=False).dropna(subset=["Close"])
            terminalreporter.write_line("DIAG_RAW " + t + " " + json.dumps({"d": [[str(i)[:10], round(float(c), 2)] for i, c in d["Close"].dropna().items()],
                                        "m_last": [str(m.index[-1]), round(float(m["Close"].iloc[-1]), 2)] if len(m) else None}))
        except Exception as e:
            terminalreporter.write_line("DIAG_RAW " + t + " errore " + str(e)[:150])
