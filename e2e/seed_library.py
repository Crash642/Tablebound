"""E2E helper: import the two procedural demo packs into a THROW-AWAY data dir through the real
importer (same path as `python -m app.library.cli import`). Never point it at a user data dir.

    python seed_library.py <run data dir>
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.library import importer, registry  # noqa: E402
from app.library.fixtures import WORLDS, build_pack  # noqa: E402
from app.storage.db import make_sessionmaker  # noqa: E402


def main() -> int:
    data = Path(sys.argv[1]).resolve()
    if ".tmp-data" not in data.parts:  # guard: only the e2e scratch area
        print("refusing: the data dir must be under e2e/.tmp-data", file=sys.stderr)
        return 2
    data.mkdir(parents=True, exist_ok=True)
    lib = registry.Library(make_sessionmaker(data), data)
    registry.set_current(lib)
    for w in WORLDS:
        print(importer.import_pack(lib, build_pack(data.parent / f"{data.name}-src", w)))
    lib.sm.kw["bind"].dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
