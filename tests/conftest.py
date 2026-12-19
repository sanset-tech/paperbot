# SOLO DIAGNOSTICA (branch prova, mai su main): prova market_snapshot() corretto su dati Yahoo veri.
import json


def pytest_terminal_summary(terminalreporter):
    import lab_data
    s = lab_data.market_snapshot()
    terminalreporter.write_line("DIAG_SNAP " + json.dumps({k: v for k, v in s.items() if k in ("ES=F", "NQ=F", "RTY=F")}, default=str))
