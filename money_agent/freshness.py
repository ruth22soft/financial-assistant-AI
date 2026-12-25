"""Keep the web app's code in step after an update.

After a push, Streamlit Community Cloud runs the new app.py, but the money_agent modules it imported
earlier can stay loaded in their old form. The page then calls a method the old code doesn't have and
crashes with AttributeError (seen live: Ledger.categories). app.py calls reload_if_changed() on every
run: if any money_agent source file changed since it was loaded, the whole package is reloaded in
import order, so app.py always works with code from the same version.
"""
from __future__ import annotations

import importlib
import os
import sys

# Import order: each module only uses the ones before it.
ORDER = ["config", "errors", "db", "privacy", "branding", "knowledge", "credit", "tools", "ui_text", "seed",
         "agent", "telegram_bot", "evals"]
_STAMP = "_source_mtime"


def _mtime(module) -> float | None:
    try:
        return os.path.getmtime(module.__file__)
    except (TypeError, OSError):
        return None


def reload_if_changed(package: str = "money_agent", order: list[str] = ORDER) -> list[str]:
    """Reload the package's loaded modules if any of their files changed. Returns the names reloaded."""
    loaded = {name: m for name, m in list(sys.modules.items())
              if m is not None and name.startswith(package + ".") and name != __name__}
    changed = False
    for module in loaded.values():
        mtime = _mtime(module)
        if mtime is None:
            continue
        if _STAMP not in vars(module):
            module.__dict__[_STAMP] = mtime  # first look: loaded from the file as it is now
        elif mtime != module.__dict__[_STAMP]:
            changed = True
    if not changed:
        return []
    rank = {f"{package}.{name}": i for i, name in enumerate(order)}
    names = sorted(loaded, key=lambda n: (rank.get(n, len(rank)), n))
    for name in names:
        module = importlib.reload(sys.modules[name])
        module.__dict__[_STAMP] = _mtime(module)
    return names
