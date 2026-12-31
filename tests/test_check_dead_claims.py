import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_dead_claims import verdict  # noqa: E402


def test_only_a_missing_page_is_gone():
    u = "https://example.org/news/a"
    assert verdict("404", u, "") == "gone"
    assert verdict("", u, "") == "gone"                                  # no answer at all
    assert verdict("200", u, "https://example.org/") == "gone"           # sent to the home page
    assert verdict("403", u, "https://example.org/") == "blocked"
    assert verdict("200", u, "https://example.org/moved/a") == "loads"
