# Third-Party Notices

Tablebound is licensed under the MIT License (see [LICENSE](LICENSE)).
It depends on the third-party components listed below. Each is the property of its respective authors and is used under its own license. Versions are the ones pinned in `backend/requirements.lock`, `frontend/package-lock.json` and `e2e/package-lock.json` at the time of writing; the lock files are authoritative.

No third-party source code is vendored into this repository. Dependencies are installed from PyPI and npm by `scripts/setup.ps1`. License data below was taken from the installed package metadata.

## Shipped with the application

### Frontend (bundled into `frontend/dist` by Vite)

| Package | Version | License |
|---|---|---|
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| scheduler | 0.28.0 | MIT |

### Backend runtime (Python, installed into a local virtual environment)

| Package | Version | License |
|---|---|---|
| fastapi | 0.168.1 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| uvicorn | 0.57.0 | BSD-3-Clause |
| pydantic / pydantic_core | 2.14.4 / 2.50.5 | MIT |
| SQLAlchemy | 2.1.10 | MIT |
| alembic | 1.20.1 | MIT |
| Mako | 1.4.3 | MIT |
| MarkupSafe | 3.0.4 | BSD-3-Clause |
| pillow | 13.0.0 | MIT-CMU (HPND) |
| segno (QR codes) | 1.6.6 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| PyYAML | 6.0.5 | MIT |
| anyio | 4.16.0 | MIT |
| h11 | 0.16.0 | MIT |
| httptools | 0.9.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |
| watchfiles | 1.3.0 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| certifi | 2026.11.20 | MPL-2.0 |
| annotated-types | 0.8.0 | MIT |
| annotated-doc | 0.0.7 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| opentelemetry-api | 1.46.1 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |

## Windows desktop build only (`desktop/`, inside the installer)

| Package | Version | License |
|---|---|---|
| pywebview | 6.2.1 | BSD-3-Clause |
| pythonnet | 3.2.1 | MIT |
| clr_loader | 0.3.1 | MIT |
| proxy_tools | 0.1.0 | MIT |
| bottle | 0.13.5 | MIT |
| cffi | 2.1.1 | MIT-0 |
| pycparser | 3.12 | BSD-3-Clause |
| Microsoft.Web.WebView2 SDK (Core/WinForms DLLs, WebView2Loader), bundled by pywebview | — | BSD-3-Clause (Microsoft) |
| CPython runtime, bundled by PyInstaller | 3.14.0 | PSF-2.0 |
| PyInstaller bootloader | 6.22.3 | GPL-2.0-or-later with the bootloader exception (programs built with it may use any license) |

The WebView2 Runtime itself is part of Windows and is not redistributed. Build tools not shipped: PyInstaller (same license as above), pyinstaller-hooks-contrib (GPL-2.0 / Apache-2.0), altgraph (MIT), pefile (MIT), pywin32-ctypes (BSD-3-Clause), setuptools (MIT), Inno Setup 7.1.1 (Inno Setup License, permits use for commercial and non-commercial installers).

## Development and testing only (not shipped)

| Package | Version | License |
|---|---|---|
| pytest, pluggy, iniconfig | 9.2.0, 1.7.0, 2.3.1 | MIT |
| httpx / httpcore | 0.29.0 / 1.0.9 | BSD-3-Clause |
| Pygments | 2.21.0 | BSD-2-Clause |
| vite | 8.4.3 | MIT |
| @vitejs/plugin-react | 6.3.1 | MIT |
| vitest | 4.1.12 | MIT |
| typescript | 7.0.2 | Apache-2.0 |
| oxlint | 1.98.x | MIT |
| @types/react, @types/react-dom, @types/node | — | MIT |
| @playwright/test, playwright, playwright-core | 1.66.0 | Apache-2.0 |

Python and Node.js themselves are required at runtime and are distributed under the PSF License and the MIT License respectively; they are not included in this repository.

## Assets

| Asset | Origin | License |
|---|---|---|
| `assets/demo/crypt.png`, `ruins.png`, `tower_hall.png`, `archive.png`, `beacon.png` | Generated procedurally by `scripts/make_demo_map.py` for this project; no third-party artwork | MIT, as part of Tablebound |
| `frontend/public/favicon.svg` | Drawn for this project | MIT, as part of Tablebound |
| `assets/branding/tablebound-cover.jpg` | AI-generated concept artwork made for this repository (ChatGPT image generation); no third-party characters, franchises or artwork requested; see `assets/branding/README.md` | Distributed with Tablebound under MIT to the extent the project holds rights in it |
| Demo campaign texts (`backend/app/demo.py`) | Written for this project | MIT, as part of Tablebound |

No fonts, icon packs, sounds or game rules text from third parties are included. The UI uses system fonts.

## Reference projects (studied, not included)

During design, several open-source projects were studied for ideas. They are **not** part of this repository (the local `references/` folder is excluded from version control), and no code, shaders, assets or texts were copied from them. Details are in [docs/REFERENCE_ANALYSIS.md](docs/REFERENCE_ANALYSIS.md).

| Project | License | How it was used |
|---|---|---|
| VeilCast | MIT | Architecture ideas only |
| Mappadux | MIT | Ideas only (e.g. the dice presentation principle: animation never decides the result) |
| VAULT | GPL-3.0 | Concepts only; no code |
| TableTop-Beamer | GPL-3.0 | Concepts only (named zones and triggers); no code |

Some of those projects bundle or download assets under non-commercial licenses (for example CC BY-NC-SA). None of these assets are used by Tablebound.
