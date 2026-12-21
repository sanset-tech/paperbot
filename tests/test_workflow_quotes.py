"""Il workflow 'Prezzi in diretta' deve far girare la staffetta (scripts/staffetta.py) da tutti i suoi
cron di avvio e tenerli nello stesso gruppo di concurrency, così non ci sono mai due staffette insieme."""
import re
from pathlib import Path

WF = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "quotes.yml").read_text(encoding="utf-8")
AVVII = ["31 10 * * 1-5", "1 16 * * 1-5", "13 20 * * 0", "13 1 * * 1"]


def test_cron_di_avvio_della_staffetta():
    crons = re.findall(r'- cron: "([^"]+)"', WF)
    for c in AVVII:
        assert c in crons
    gruppo = next(r for r in WF.splitlines() if r.strip().startswith("group:"))
    timeout = next(r for r in WF.splitlines() if "timeout-minutes:" in r)
    caso = next(r for r in WF.splitlines() if "scripts/staffetta.py ;;" in r)
    for c in AVVII:
        assert f"github.event.schedule == '{c}'" in gruppo and "'prezzi-ciclo'" in gruppo
        assert f"github.event.schedule == '{c}'" in timeout and "358" in timeout
        assert f'"{c}"' in caso
    # i job avviati dalla staffetta stessa: stesso gruppo, timeout lungo, permesso di avviare workflow
    assert "github.event.inputs.staffetta == 'si'" in gruppo
    assert "github.event.inputs.staffetta == 'si'" in timeout
    assert "actions: write" in WF and "cancel-in-progress: false" in WF


def test_staffetta_entro_il_timeout_del_job():
    import importlib.util
    spec = importlib.util.spec_from_file_location("staffetta", Path(__file__).resolve().parent.parent / "scripts" / "staffetta.py")
    st = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(st)
    assert st.DURATA_JOB.total_seconds() / 60 <= 358 - 10  # margine per l'ultimo giro e l'avvio del successore
