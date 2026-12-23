import yfinance as yf, pandas as pd
pd.set_option("display.width",200)
print(yf.__version__, pd.Timestamp.now(tz="UTC"))
for t in ["SPY","SMH","TLT"]:
    k=yf.Ticker(t)
    for kw in [dict(period="14mo",interval="1d"),dict(period="5d",interval="1d"),dict(start="2026-12-21",end="2026-12-24",interval="1d")]:
        print(t,kw); print(k.history(auto_adjust=False,**kw).tail(3).iloc[:,:6].to_string())
    for iv in ["60m","5m","1m"]:
        m=k.history(period="5d",interval=iv,auto_adjust=False)
        g=m.groupby(m.index.date).agg(O=("Open","first"),H=("High","max"),L=("Low","min"),C=("Close","last"),V=("Volume","sum"),n=("Close","count"),primo=("Close",lambda s:s.index[0]),ult=("Close",lambda s:s.index[-1]))
        print(t,iv); print(g.to_string())
