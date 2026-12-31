"""The entity check reads GEM's entity table, not the edit history.

An entity has no `entity_history` row until it is edited after creation, so a
lookup there reported RadiusDC as missing right after it was created (2026-12-24).
"""
import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import entity_lookup  # noqa: E402


def test_lookup_reads_the_entity_table():
    src = inspect.getsource(entity_lookup.lookup_pg)
    sql = src[src.index('text("""'):src.index('"pattern"')]
    assert "from company" in sql
    assert "entity_history" not in sql
