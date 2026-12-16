"""Optional modules owned by other agents (engine, publish, validate, views, state).

The store stays importable and its own features keep working while those modules are absent or
half-written; a feature that needs one answers a clear 501 (errors.Gated) instead of pretending.
"""

from __future__ import annotations

import importlib
from typing import Any

from app.store.errors import Gated


def optional_attr(module: str, *names: str) -> Any | None:
    try:
        mod = importlib.import_module(module)
    except ImportError:
        return None
    for n in names:
        fn = getattr(mod, n, None)
        if fn is not None:
            return fn
    return None


def require(module: str, *names: str, feature: str) -> Any:
    fn = optional_attr(module, *names)
    if fn is None:
        raise Gated("not_implemented_yet", f"Функция «{feature}» ещё не подключена (нет {module}.{names[0]})",
                    feature=feature, module=module)
    return fn
