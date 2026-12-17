"""The two real-data fixtures (tests/sample.prf, tests/sample_roster.csv) hold real club members' names and are
not published. Tests that need them (directly, through a helper, or through a pytest fixture) are skipped
when the files are absent, e.g. on a fresh clone or in CI."""
import inspect
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
MISSING = [f for f in ("sample.prf", "sample_roster.csv") if not os.path.exists(os.path.join(HERE, f))]
MARKERS = ("SAMPLE", "ROSTER", "sample.prf", "sample_roster", "MainWindow(", "make_dupes", "http_server", "ftp_server",
           "make_window", "new_window", "def win(", "def window(")


def _uses_sample(item) -> bool:
    texts = []
    try:
        texts.append(inspect.getsource(item.function))
    except Exception:
        pass
    for defs in getattr(item, "_fixtureinfo").name2fixturedefs.values():
        for d in defs:
            try:
                texts.append(inspect.getsource(d.func))
            except Exception:
                pass
    return any(m in t for t in texts for m in MARKERS)


def pytest_collection_modifyitems(config, items):
    if not MISSING:
        return
    skip = pytest.mark.skip(reason="fixture not present: " + ", ".join(MISSING))
    for it in items:
        if _uses_sample(it):
            it.add_marker(skip)
