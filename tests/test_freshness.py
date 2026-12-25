"""After an update, the web app must not mix new app.py code with old money_agent modules."""
import os
import sys

from money_agent.freshness import reload_if_changed


def test_changed_package_is_reloaded_in_order(tmp_path, monkeypatch):
    pkg = tmp_path / "fakepkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "config.py").write_text("LIMIT = 1\n")
    (pkg / "tools.py").write_text("from .config import LIMIT\nclass Ledger:\n    pass\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    from fakepkg import tools
    old_ledger = tools.Ledger
    order = ["config", "tools"]

    assert reload_if_changed("fakepkg", order) == []          # first look: just remembers the files
    assert reload_if_changed("fakepkg", order) == []          # nothing changed: nothing reloaded

    # An update arrives: Ledger gains a method and config a new value (the Streamlit Cloud case).
    (pkg / "config.py").write_text("LIMIT = 2\n")
    (pkg / "tools.py").write_text("from .config import LIMIT\nclass Ledger:\n    def categories(self):\n"
                                  "        return ['Other']\n")
    later = os.path.getmtime(pkg / "tools.py") + 5
    os.utime(pkg / "config.py", (later, later))
    os.utime(pkg / "tools.py", (later, later))

    assert reload_if_changed("fakepkg", order) == ["fakepkg.config", "fakepkg.tools"]
    new_tools = sys.modules["fakepkg.tools"]
    assert new_tools.LIMIT == 2                                 # config was reloaded first
    assert new_tools.Ledger is not old_ledger                   # so app.py sees the old session object is stale
    assert new_tools.Ledger().categories() == ["Other"]
    assert reload_if_changed("fakepkg", order) == []
    for name in ("fakepkg", "fakepkg.config", "fakepkg.tools"):
        sys.modules.pop(name, None)
