"""Seconda passata del 30/12/2026. Criteri scritti prima di vedere i risultati.

A) Il "canarino" (EEM e IEF: uno in calo = metà esposizione, due = tutto in liquidità) è l'unica variante che migliora molto lo
   Sharpe, ma il test corretto per 62 prove dà p = 0,50. Se l'idea è vera deve funzionare con quasi qualunque coppia di ETF, non
   solo con quella scelta. ROBUSTA solo se almeno il 70% delle 45 coppie migliora lo Sharpe sull'intera storia E almeno il 50%
   supera la regola di governance. Altrimenti è la coppia fortunata.
B) Universo: un ETF in più alla volta, solo fondi con storia lunga. Stessi criteri di migliorie.py (governance + p corretto < 0,10).
"""
import json
from itertools import combinations
from pathlib import Path

import pandas as pd
import yfinance as yf

import migliorie as m
from bot import data as dmod
from bot.config import load_config

NUOVI = ["TIP", "LQD", "HYG", "SHY", "SLV", "EWJ", "VGK", "FXI", "EWZ", "UUP", "RWX", "XLU", "XLP", "XLV", "XLE", "XLK", "SMH"]
rf = dmod.load_cash_rate(load_config("config.json"))
d = dmod.load_yfinance(m.UNI, "2005-01-01")
extra = dmod.load_yfinance(NUOVI, "2005-01-01")
D = m.Dati(d, rf, None)
righe = lambda r: {k: m.met(r.loc[v:]) for k, v in m.PERIODI.items()}
base, _, esp0, _ = m.media_offset(D, m.BASE)
b = righe(base)
gov = lambda x: all(x[k]["sharpe"] > b[k]["sharpe"] and x[k]["dd"] >= b[k]["dd"] - 1 for k in m.PERIODI)
R, out = {"BASE": base}, {"base": b, "coppie": {}, "etf": {}}
for c in combinations(m.UNI, 2):
    r, t, e, _ = m.media_offset(D, {**m.BASE, "canarino": c})
    x = righe(r)
    out["coppie"]["+".join(c)] = {**x, "governance": gov(x), "esposizione": round(100 * e, 1)}
for t in extra:
    r, _, e, _ = m.media_offset(m.Dati({**d, t: extra[t]}, rf, None), m.BASE)
    R["+" + t] = r
    x = righe(r)
    out["etf"][t] = {**x, "governance": gov(x), "dal": str(extra[t].index[0].date())}
rc = m.reality_check(pd.DataFrame(R).dropna(), "BASE")
for t in extra:
    out["etf"][t] |= rc["+" + t]
q = out["coppie"].values()
out["canarino_riassunto"] = {"coppie": len(q), "sharpe_meglio": sum(x["dal_2006"]["sharpe"] > b["dal_2006"]["sharpe"] for x in q),
    "cagr_meglio": sum(x["dal_2006"]["CAGR"] > b["dal_2006"]["CAGR"] for x in q), "dd_meglio": sum(x["dal_2006"]["dd"] > b["dal_2006"]["dd"] for x in q),
    "governance": sum(x["governance"] for x in q)}
Path("ricerca/risultati/verifica.json").write_text(json.dumps(out, indent=1, default=float))
print(out["canarino_riassunto"])
