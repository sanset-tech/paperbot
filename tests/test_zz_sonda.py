"""Sonda temporanea (solo su questo branch): dati Yahoo veri."""
import warnings
import pandas as pd


def test_sonda():
    import yfinance as yf
    from lab_data import variazione_futures, ORA_SETTLEMENT, market_snapshot
    r = []
    for t, c in {"ES=F": "ESH27.CME", "NQ=F": "NQH27.CME", "RTY=F": "RTYH27.CME", "CL=F": "CLG27.NYM", "GC=F": "GCG27.CMX"}.items():
        d = yf.Ticker(c).history(period="1mo", interval="1d", auto_adjust=False).dropna(subset=["Close"])
        m = yf.Ticker(c).history(period="1mo", interval="15m", auto_adjust=False).dropna(subset=["Close"])
        m.index = m.index.tz_convert("America/New_York")
        for g in ["2026-12-15", "2026-12-16", "2026-12-17", "2026-12-21", "2026-12-22", "2026-12-23"]:
            x = m[m.index <= pd.Timestamp(g + " 19:15", tz="America/New_York")]
            y = d[[i.strftime("%Y-%m-%d") <= g for i in d.index]].copy()
            if x.empty or y.empty:
                r.append(f"{c} {g} vuoto"); continue
            vero = float(y["Close"].iloc[-1])
            y.iloc[-1, y.columns.get_loc("Close")] = float(x["Close"].iloc[-1])
            v = variazione_futures(y, x, ORA_SETTLEMENT[t])
            r.append(f"{c} {g} ult {v['ultimo']} {x.index[-1]:%d %H:%M} var {v['variazione_pct']} rif {v['riferimento']} settl {vero:.2f} giusta {100*(v['ultimo']/vero-1):.2f}")
    for c in ["ES=F", "ESH27.CME", "ESZ26.CME"]:
        for iv, p in [("15m", "1mo"), ("5m", "1mo"), ("1m", "5d"), ("1h", "1mo")]:
            m = yf.Ticker(c).history(period=p, interval=iv, auto_adjust=False).dropna(subset=["Close"])
            if m.empty:
                r.append(f"{c} {iv} vuoto"); continue
            m.index = m.index.tz_convert("America/New_York")
            for a, b in [("2026-11-26 18:00", "2026-11-27 13:00"), ("2026-12-22 18:00", "2026-12-23 13:00"), ("2026-12-23 18:00", "2026-12-24 13:00")]:
                x = m[(m.index >= pd.Timestamp(a, tz="America/New_York")) & (m.index < pd.Timestamp(b, tz="America/New_York"))]
                notte = x[x.index < pd.Timestamp(b[:10] + " 09:30", tz="America/New_York")]
                r.append(f"{c} {iv} {b[:10]}: barre {len(x)}, prima delle 9:30 {len(notte)}, ultima prima {notte.index[-1] if len(notte) else None}")
    r.append(str({k: v for k, v in market_snapshot().items() if k in ORA_SETTLEMENT}))
    warnings.warn("SONDA\n" + "\n".join(r))
