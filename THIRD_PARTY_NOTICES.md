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
| pillow | 13.0.0 | MIT-CMU (HPND) |
| segno (QR codes) | 1.6.6 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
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

The CPython runtime comes with OpenSSL 3 (Apache-2.0), libffi (MIT), SQLite (public domain) and the Microsoft Visual C++ and Universal C runtime files (Microsoft redistributable terms).

The full licence texts of the packages above are in `_internal/licenses` of the Windows application. `proxy_tools` publishes no licence file, only the MIT mark in its metadata.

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

The local content pipeline (`tools/llm`) runs `llama-server` from llama.cpp (MIT) and GGUF model weights that are downloaded separately into the user's local application data folder; neither the runtime nor any weights are in this repository or in the installer. The licence of each model is listed next to it in `tools/llm/models.json` (Apache-2.0 or MIT; for one community fine-tune — its model card).

Python and Node.js themselves are required at runtime and are distributed under the PSF License and the MIT License respectively; they are not included in this repository.

## Assets

| Asset | Origin | License |
|---|---|---|
| `frontend/public/favicon.svg` | Drawn for this project | MIT, as part of Tablebound |
| `assets/branding/tablebound-cover.jpg` | AI-generated concept artwork made for this repository (ChatGPT image generation); no third-party characters, franchises or artwork requested; see `assets/branding/README.md` | Distributed with Tablebound under MIT to the extent the project holds rights in it |
| `frontend/src/app/menu/menu-book.webp`, `menu-book-small.webp` | **Temporary, pending the owner's manual acceptance.** The owner's clean base of the chosen D0 «Northern Lights» main menu (menu-blank.png supplied with the 0.3.2 task, no text baked in), re-encoded to WebP at 1671 px and 1120 px; all words and controls are live UI laid over it | Supplied by the project owner for Tablebound; same terms as `tablebound-cover.jpg` |
| `frontend/src/app/menu/menu-empty-cover.webp` | A crop of `assets/branding/tablebound-cover.jpg` (right of the baked-in title) used as the empty-menu illustration; temporary like the base above | As `tablebound-cover.jpg` |
| `frontend/src/app/menu/menu-cover-north.webp` | A crop (440×304, the aurora over the snowy ridge, no figures, no book) of the same owner's base `menu-blank.png`, used as the neutral framed picture of the menu's light page when a save has no assigned illustration (0.3.2); temporary like the base above | As `menu-book.webp` |
| `frontend/src/app/menu/sound/*.ogg` (the greeting, the answers, the fire and the lake of the main menu) | Original procedural synthesis for Tablebound: written and rendered offline on the CPU (NumPy) by the project's own generator, with fixed seeds; no recordings, no samples, no generative model. Encoded with FFmpeg/libopus, which is not shipped | MIT, as part of Tablebound |
| `frontend/src/app/menu/light/*.webp` | Computed from `menu-book.webp` and nothing else: light maps (only the added light of the campfire and of the aurora) and `backdrop.webp`, the same picture blurred for the margins around it | As `menu-book.webp` |
| Built-in campaign data, maps and core content (`backend/content/`, subject to the media exceptions below) | Written and generated for this project | MIT, as part of Tablebound |
| `tools/llm/sources/gogol_propavshaya_gramota.txt` | N. V. Gogol, «Пропавшая грамота» (1831), text from ru.wikisource.org | Public domain (author died 1852) |
| `tools/llm/sources/howard_shadow_kingdom.txt` | Robert E. Howard, «The Shadow Kingdom» (Weird Tales, 1929), text from Project Gutenberg eBook #70830 with the Gutenberg header and licence removed | Public domain (U.S. copyright not renewed; author died 1936) |
| `tools/llm/sources/somov_vedmy.txt` | O. M. Somov, «Киевские ведьмы» (1833), text from ru.wikisource.org | Public domain (author died 1833) |
| Map, token and interface icons (`frontend/src/game/icons.ts`, `frontend/src/app/menu/art.tsx`) | Drawn in code for this project | MIT, as part of Tablebound |
| Map backgrounds of `shadow_kingdom` | SVG tiles drawn by a language model that ran locally, laid out by code over the maps’ masks. See `tools/llm/mapart.py` and `tools/llm/models.json`. | MIT, as part of Tablebound |
| `shadow_kingdom` narration (`*.voice.ogg`) | [Silero Models](https://github.com/snakers4/silero-models), Silero TTS v5, Russian voice «aidar». Synthesised locally from the campaigns’ scripts by `tools/llm/voice.py`. | [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). Credit Silero Models, keep the licence link, indicate changes, use only for noncommercial purposes and share adaptations under the same terms. Excluded from in-game campaign exports. |
| `witches_spoon` campaign media (`backend/content/campaigns/witches_spoon/media`): board maps, cover, portraits, tokens, objects and scene illustrations | 102 pictures: 35 local renders from [Stable Diffusion v1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) (CreativeML Open RAIL-M for the model), most of them edited; 47 vector drawings; 20 procedural paintings. Also includes project SVG effects in `frontend/src/game/spoonArt/`. | Distributed with Tablebound under MIT to the extent the project holds rights in the output. |
| `witches_spoon` living scenes of 0.4.0 (`frontend/src/game/scene/witches/`: `art`, `d10/art`, `heroes`, `strikes`) | **AI-generated and AI-assisted artwork.** Paintings made locally with [FLUX 3 Image Klein](https://huggingface.co/black-forest-labs/flux-3-image-klein-comfy) by Black Forest Labs, from the project's own sketches and earlier renders. Props, light layers and some ground made and rendered in Blender 5.3 (Cycles) with the project's own models. Cut, relit and animated by the project's code. No stock photos, textures or third-party 3D models. The model and its weights are not distributed. | The model is under the FLUX Kommunity License v1.0. Its authors claim no ownership of the outputs (section 2.d). The outputs may not be used to improve a similar AI model (section 4.b). The pictures are distributed as part of Tablebound to the extent the project holds rights in them. The MIT licence of the code does not lift the condition above. |
| Dice of the shared board (`frontend/src/game/dice/art`) | Modelled and rendered for this project in Blender 5.3 (Cycles) with procedural materials; no generative model | MIT, as part of Tablebound |
| `witches_spoon` sound of 0.4.0 (pack `a22-73dbabc5`, inside the Windows application only, not in Git): speech | **AI-generated voices.** 1020 recordings for 1331 lines, made locally with [Qwen3-TTS 1.7B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base) and its Russian fine-tune [qwen3-tts-12hz-1.7b-ru-stress-cf](https://huggingface.co/siriusfreak/qwen3-tts-12hz-1.7b-ru-stress-cf). All reference voices are synthetic too (Qwen3-TTS VoiceDesign and earlier synthetic takes). No recording of a real person was used as a reference. | Both models are under Apache-2.0. The card of the fine-tune notes that some of its training texts come from a data set without a declared licence and asks to check this before commercial use. The recordings are distributed for noncommercial use as part of Tablebound, to the extent the project holds rights in them. |
| The same pack: music, sounds of places and events | Written for Tablebound and synthesised locally by the project's own code; no samples from sound libraries, no generative model | As part of Tablebound, to the extent the project holds rights in them |
| `witches_spoon` speech of the earlier edition (`sp.v.*.ogg`), for games started in 0.3.3; heard only where the pack above is not installed | Synthetic cast created locally with [Qwen3-TTS VoiceDesign 1.7B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign) and [Base 0.6B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base). The models are licensed under Apache-2.0. | Distributed with Tablebound under MIT to the extent the project holds rights in the output. |
| `witches_spoon` music, ambience and effects of the earlier edition (`sp.s.*.ogg`) | Original procedural score and sound design for Tablebound. | MIT, as part of Tablebound |
| `witches_spoon`, the second edition of 0.3.3 (195 files with `33` in the name) | 172 new Russian voice lines generated locally with [Qwen3-TTS Base 0.6B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) (Apache-2.0) from the earlier synthetic VoiceDesign and Base references. Two new portraits generated locally with [Stable Diffusion v1.5](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) (CreativeML Open RAIL-M for the model). Seven backgrounds based on the project's own maps, three tokens, a shoe, four SVG illustrations, three music tracks, two ambient loops and five effects are original Tablebound artwork and procedural sound. | As the rows above |

Per-file credits and hashes are in each campaign’s `media/asset_manifest.json`. The application includes rendered media only. No model weights are distributed. The Windows package includes the original Silero tracks for «Царство теней». The noncommercial restriction on these tracks applies to their redistribution in the package as well.

The UI uses system fonts. The optional menu music file (`frontend/public/audio/menu-ambient.ogg`) is local and outside Git; the program neither contains nor needs it.

## Reference projects (studied, not included)

During design, several open-source projects were studied for ideas. They are **not** part of this repository, and no code, shaders, assets or texts were copied from them.

| Project | License | How it was used |
|---|---|---|
| VeilCast | MIT | Architecture ideas only |
| Mappadux | MIT | Ideas only (e.g. the dice presentation principle: animation never decides the result) |
| VAULT | GPL-3.0 | Concepts only; no code |
| TableTop-Beamer | GPL-3.0 | Concepts only (named zones and triggers); no code |

Some of those projects bundle or download assets under non-commercial licenses (for example CC BY-NC-SA). Tablebound does not use assets from those reference projects.
