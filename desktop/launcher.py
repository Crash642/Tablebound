"""Tablebound desktop launcher (ADR-0010; build: desktop/build.ps1, docs/DEVELOPMENT.ru.md).

One process: the FastAPI backend on a free loopback port in a background thread, and the
UI in system WebView2 windows (pywebview). Closing the main window closes the projector
window and stops the backend: no process stays behind and the port is released.

    launcher.py                      normal start
    launcher.py --selftest [--screen N] [--no-gpu]
                                     open main + projector windows, record WebGL2/renderer,
                                     screens and timings, close everything, write
                                     <data dir>/selftest.json, exit 0 if all checks passed

A second start on a data folder that a running TABLEBOUND holds shows a message and exits 3
without touching the folder (backend/app/storage/instance_lock.py).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

T0 = time.perf_counter()

def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="Tablebound")
    p.add_argument("--selftest", action="store_true", help="automatic packaging check, then exit")
    p.add_argument("--screen", type=int, default=None, help="monitor index for the projector window")
    p.add_argument("--no-gpu", action="store_true", help="force software rendering in WebView2")
    return p.parse_args()


ARGS = _args()
if ARGS.no_gpu:  # must be set before WebView2 starts
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--disable-gpu"

if not getattr(sys, "frozen", False):  # running from the repo: import the backend package
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import config  # noqa: E402  (after sys.path / env setup)

DATA_DIR = config.DATA_DIR
DATA_DIR.mkdir(parents=True, exist_ok=True)
LOG = DATA_DIR / "launcher.log"
logging.basicConfig(filename=LOG, level=logging.INFO, encoding="utf-8",
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("launcher")
if sys.stdout is None or sys.stderr is None:  # windowed exe: no console, uvicorn must not write to None
    _sink = open(LOG, "a", encoding="utf-8")  # noqa: SIM115  (lives for the whole process)
    sys.stdout = sys.stdout or _sink
    sys.stderr = sys.stderr or _sink


def elapsed() -> float:
    return round(time.perf_counter() - T0, 3)


GRACEFUL_SHUTDOWN_S = 2  # uvicorn: wait at most this long for open connections and tasks
STOP_JOIN_S = 15  # Backend.stop(): leaves ~13 s for the lifespan shutdown (LAN stop, DB dispose)


class Backend:
    """uvicorn in a thread, on a socket we bind ourselves (no port race, no SystemExit).

    `timeout_graceful_shutdown` bounds the wait for connections: a client reset can leave a transport
    never detached from its asyncio.Server (Python 3.14 proactor, ConnectionResetError in
    `_call_connection_lost`), and uvicorn would then wait in `wait_closed()` forever, past our join,
    without running the lifespan shutdown. After the timeout uvicorn cancels the remaining tasks and
    still runs the lifespan shutdown (engine dispose, WAL checkpoint) before the thread ends.
    """

    def __init__(self) -> None:
        import uvicorn

        from app.main import create_app

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        # Windows: selector loop, not the proactor. On Python 3.14 an AcceptEx that fails because the
        # client already reset (WinError 64) makes the proactor's accept loop CLOSE the listening socket,
        # and the backend (and the LAN server running in the same loop) stops accepting while the process
        # lives on (D-PKG-1, ~9/10 runs of a 40-client RST burst). The selector loop keeps listening.
        loop = "asyncio:SelectorEventLoop" if sys.platform == "win32" else "auto"
        cfg = uvicorn.Config(create_app(), log_config=None, log_level="warning", ws="websockets-sansio",
                             timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_S, loop=loop)
        self.server = uvicorn.Server(cfg)
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [self.sock]},
                                       name="backend", daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, timeout: float = 30) -> None:
        self.thread.start()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                with urllib.request.urlopen(f"{self.url}/api/health", timeout=1) as r:
                    if r.status == 200:
                        return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("backend did not start")

    def stop(self, timeout: float = STOP_JOIN_S) -> bool:
        self.server.should_exit = True
        self.thread.join(timeout)
        return not self.thread.is_alive()


def port_free(port: int) -> bool:
    with socket.socket() as s:
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


WEBGL_PROBE = """(() => {
  const c = document.createElement('canvas');
  const gl = c.getContext('webgl2');
  const out = { webgl2: !!gl, ua: navigator.userAgent, inner: [innerWidth, innerHeight],
                screen: [screen.width, screen.height], dpr: devicePixelRatio,
                canvas: !!document.querySelector('[data-testid=projection-canvas]') };
  if (gl) {
    const d = gl.getExtension('WEBGL_debug_renderer_info');
    out.renderer = d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
  }
  return out;
})()"""


def tell_user(text: str) -> None:
    """A plain system message box: the windowed exe has no console, and no UI is up yet."""
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "TABLEBOUND", 0x40 | 0x10000)  # info icon, foreground
    else:
        print(text, file=sys.stderr)


def voiced_whole(cards: dict) -> bool:
    """Is every line of the campaign the shipped sound belongs to voiced here? A build without the sound has nothing to prove."""
    from app.game import soundpack

    root = config.shipped("sound")
    if root is None:
        return True
    was = soundpack.pointer(root)
    pack = soundpack.read(root, was["pack"]) if was else None
    v = (cards.get(pack.campaign) if pack else None) or {}
    return pack is not None and not pack.bad and v.get("state") == "full" and v.get("voiced") == len(pack.voice)


def runtime_available() -> bool:
    """Same WebView2 runtime registration as pywebview on 64-bit Windows."""
    if os.name != "nt" or not config.FROZEN:
        return True
    import winreg
    key = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for user, path in ((winreg.HKEY_CURRENT_USER, "Software\\" + key),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + key)):
        try:
            with winreg.OpenKey(user, path) as k:
                if int(winreg.QueryValueEx(k, "pv")[0].split(".")[0]) >= 86:
                    return True
        except (OSError, ValueError, TypeError):
            continue
    return False


def wait_window(stop: threading.Event) -> None:
    """Show progress while the first local library is being prepared. No browser is needed."""
    if stop.wait(.65):
        return
    import ctypes as ct
    from ctypes import wintypes as wt

    ui = ct.WinDLL("user32", use_last_error=True)
    create = ui.CreateWindowExW
    create.restype = wt.HWND
    create.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ct.c_int, ct.c_int,
                       ct.c_int, ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, ct.c_void_p]
    ui.DestroyWindow.argtypes = [wt.HWND]
    ui.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    x, y = (ui.GetSystemMetrics(0) - 504) // 2, (ui.GetSystemMetrics(1) - 132) // 2
    box = create(0, "STATIC", "TABLEBOUND", 0x10C00000, x, y, 504, 132, None, None, None, None)
    if not box:
        return
    text = "Готовим книгу приключений…\nПри первом запуске это может занять несколько минут."
    try:
        create(0, "STATIC", text, 0x50000001, 5, 24, 486, 66, box, None, None, None)
        log.info("preparing the library")
        msg = wt.MSG()
        while not stop.wait(.04):
            while ui.PeekMessageW(ct.byref(msg), None, 0, 0, 1):
                if msg.message not in (0x10, 0x112):
                    ui.TranslateMessage(ct.byref(msg))
                    ui.DispatchMessageW(ct.byref(msg))
    finally:
        ui.DestroyWindow(box)


def main() -> int:
    from app.storage import instance_lock

    try:  # before anything touches the data folder: one TABLEBOUND per folder (owner decision)
        instance_lock.acquire(DATA_DIR)
    except instance_lock.AlreadyRunning as e:
        log.warning("refused: another TABLEBOUND holds %s", e.data_dir)
        if not ARGS.selftest:
            tell_user(str(e))
        return 3

    if not runtime_available():
        log.error("Microsoft Edge WebView2 Runtime missing")
        if not ARGS.selftest:
            tell_user("Для игры нужен Microsoft Edge WebView2 Runtime.\n"
                      "Установите Evergreen Standalone Installer (x64) с сайта Microsoft и снова откройте игру.\n"
                      "https://developer.microsoft.com/microsoft-edge/webview2/")
        return 4

    waiting = threading.Event()
    if os.name == "nt" and not ARGS.selftest:
        threading.Thread(target=wait_window, args=(waiting,), daemon=True).start()
    import webview

    # pywebview cancels every download by default: in the installed game «Экспорт» of a campaign or a map did nothing
    # at all, without a word. The pages come only from our own backend; the system asks where to save the file.
    webview.settings["ALLOW_DOWNLOADS"] = True

    log.info("start frozen=%s data=%s no_gpu=%s", config.FROZEN, DATA_DIR, ARGS.no_gpu)
    try:
        backend = Backend()
        backend.start()
    finally:
        waiting.set()
    report: dict = {"frozen": config.FROZEN, "no_gpu": ARGS.no_gpu, "port": backend.port,
                    "t_backend_ready_s": elapsed(), "downloads": bool(webview.settings["ALLOW_DOWNLOADS"])}
    log.info("backend on %s after %.2fs", backend.url, report["t_backend_ready_s"])

    projectors: list = []
    state = {"fullscreen": False}

    class Api:  # exposed to the page as window.pywebview.api (G0 will call it from the menu)
        def screens(self) -> list[dict]:
            return [{"index": i, "x": s.x, "y": s.y, "width": s.width, "height": s.height}
                    for i, s in enumerate(webview.screens)]

        def open_projector(self, index: int | None = None) -> bool:
            screens = webview.screens
            i = len(screens) - 1 if index is None else max(0, min(int(index), len(screens) - 1))
            w = webview.create_window("Tablebound — проектор", f"{backend.url}/display", screen=screens[i],
                                      fullscreen=True, background_color="#000000")
            projectors.append(w)
            return True

        def toggle_fullscreen(self) -> bool:
            """U03: the main window enters/leaves full screen (not «maximize»); pywebview restores the window's own
            position and size on leaving. Returns the new state for the page's button."""
            main_win.toggle_fullscreen()
            state["fullscreen"] = not state["fullscreen"]
            log.info("fullscreen %s", state["fullscreen"])
            return state["fullscreen"]

        def is_fullscreen(self) -> bool:
            return state["fullscreen"]

        def unsaved(self, question: str | None = None) -> bool:
            """The page holds something a closed window would drop: a draft of the Workshop, a running game (``question``:
            what to ask, in the page's language; None: nothing to lose). WebView2 runs no `beforeunload` when its window
            closes, so the cross and Alt+F4 threw it away without a word; now pywebview asks before it closes the window."""
            if question:
                main_win.localization["global.quitConfirmation"] = str(question)[:300]
            main_win.confirm_close = bool(question)
            return bool(question)

        def quit(self) -> bool:
            """Main menu "Exit": close the main window -> on_main_closed closes projectors -> webview.start returns
            -> the normal shutdown below (backend.stop, WAL checkpoint). Destroyed from a short timer thread so the
            JS call can return first (destroying inside the bridge callback can block it)."""
            log.info("quit requested from the page")
            threading.Timer(0.05, main_win.destroy).start()
            return True

    # pywebview forwards window.open to webbrowser. Keep the two local display
    # routes inside the same WebView2 profile and close them with the game.
    # Do not pass the desktop API into a child window.
    import re
    import webbrowser
    from urllib.parse import urlsplit

    class DisplayBrowser:
        def open(self, url: str, new: int = 0, autoraise: bool = True) -> bool:
            address = urlsplit(url)
            if (address.scheme, address.netloc) != ("http", f"127.0.0.1:{backend.port}"):
                return False
            if address.query or address.fragment or not re.fullmatch(r"/(?:display|table/[A-Za-z0-9_.-]+)", address.path):
                return False
            is_game = address.path.startswith("/table/")

            def show() -> None:
                panels = webview.screens
                wide = bool(is_game and len(panels) > 1)
                child = webview.create_window(
                    "Tablebound — общий стол" if is_game else "Tablebound — настройка стола",
                    backend.url + address.path, screen=panels[-1] if panels else None,
                    width=1040, height=730, fullscreen=wide, background_color="#101613",
                )
                projectors.append(child)
                log.info("opened local table in the desktop profile, fullscreen=%s", wide)

            threading.Timer(.08, show).start()
            return True

    webbrowser.register("tablebound-display", None, DisplayBrowser(), preferred=True)

    api = Api()
    main_win = webview.create_window("Tablebound", f"{backend.url}/", js_api=api, width=1400, height=900,
                                     min_size=(1000, 650), background_color="#111111")

    def on_main_closed() -> None:
        for w in list(projectors):
            try:
                w.destroy()
            except Exception:  # already closed by the user
                pass

    main_win.events.closed += on_main_closed

    def selftest() -> None:
        try:
            main_win.events.loaded.wait(60)
            report["t_main_loaded_s"] = elapsed()
            report["main"] = main_win.evaluate_js(WEBGL_PROBE)
            report["screens"] = api.screens()
            api.open_projector(ARGS.screen)
            proj = projectors[-1]
            proj.events.loaded.wait(60)
            time.sleep(2)  # first snapshot and first frame
            report["t_projector_loaded_s"] = elapsed()
            report["projector"] = proj.evaluate_js(WEBGL_PROBE)
            report["projector_screen"] = ARGS.screen if ARGS.screen is not None else len(webview.screens) - 1
            with urllib.request.urlopen(f"{backend.url}/api/v2/store", timeout=5) as r:  # bundled core corpus
                report["core_seed"] = (json.load(r).get("seed") or {})
            with urllib.request.urlopen(f"{backend.url}/api/v2/catalog", timeout=5) as r:  # built-in campaigns
                cat = json.load(r)
                report["voice"] = {c["campaign_id"]: c.get("voice") for c in cat} if isinstance(cat, list) else {}
                report["catalog_count"] = len(cat if isinstance(cat, list) else cat.get("items") or cat.get("campaigns") or [])
        except Exception as e:  # recorded, the checks below fail
            log.exception("selftest")
            report["error"] = repr(e)
        finally:
            main_win.destroy()

    webview.start(selftest if ARGS.selftest else None, gui="edgechromium", private_mode=False,
                  storage_path=str(DATA_DIR / "webview"))

    t_close = time.perf_counter()
    report["backend_stopped"] = backend.stop()
    report["t_shutdown_s"] = round(time.perf_counter() - t_close, 3)
    report["port_released"] = port_free(backend.port)
    wal = DATA_DIR / "tablebound2.db-wal"
    report["wal_bytes_after_exit"] = wal.stat().st_size if wal.exists() else 0
    log.info("stopped: %s", report)
    if not ARGS.selftest:
        return 0
    m, p = report.get("main") or {}, report.get("projector") or {}
    report["checks"] = checks = {
        "downloads": report["downloads"],
        "main_webgl2": bool(m.get("webgl2")),
        "projector_webgl2": bool(p.get("webgl2")),
        "projector_canvas": bool(p.get("canvas")),
        "projector_fullscreen": bool(p.get("inner")) and p["inner"] == p.get("screen"),
        # a fresh folder imports the bundled corpus now; a folder used before has it already (the seed report
        # is filled only on creation), so its built-in campaign catalog is the evidence instead
        "content_bundled": (bool(report.get("core_seed", {}).get("dir_present"))
                            and report.get("core_seed", {}).get("imported", 0) > 0)
                           or (not report.get("core_seed") and report.get("catalog_count", 0) > 0),
        # D39: the built-in campaigns publish only with the shipped ruleset files: an empty catalog means the
        # rules (or the campaigns) are missing from the build
        "builtin_campaigns": report.get("catalog_count", 0) > 0,
        # P0 0.4.0: the files of the sound were there and nobody heard them (the edition of an upgraded folder was not
        # recognised). The campaign the sound is made for must have every line voiced, whatever the folder was before
        "voice": voiced_whole(report.get("voice") or {}),
        "backend_stopped": report["backend_stopped"],
        "port_released": report["port_released"],
    }
    (DATA_DIR / "selftest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        log.exception("fatal")
        if not ARGS.selftest:
            tell_user("Не удалось открыть игру. Проверьте, что архив извлечён целиком.\n"
                      "Если это повторится, сохраните файл launcher.log из папки %LOCALAPPDATA%\\Tablebound.")
        code = 2
    logging.shutdown()
    os._exit(code)  # pythonnet/WebView2 threads must not keep the process alive
