"""The desktop window and an unsaved Workshop draft. WebView2 runs no `beforeunload` when its window is closed, so the page
tells the launcher what is unsaved (`pywebview.api.unsaved`) and pywebview asks before the cross / Alt+F4 closes the window.

The REAL `desktop/launcher.py` runs in a separate process; only the window toolkit and the backend are stand-ins."""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

SCRIPT = """
import importlib.util, json, sys, types

class Event:
    def __iadd__(self, fn): return self

class Window:
    def __init__(self, title, url, js_api=None, confirm_close=False, **kw):
        self.api, self.confirm_close, self.localization = js_api, confirm_close, {}
        self.events = types.SimpleNamespace(closed=Event(), loaded=Event())
    def destroy(self): pass

made, out = [], []
def ask(): return [made[0].confirm_close, made[0].localization.get("global.quitConfirmation")]
def start(*a, **kw):                       # the page is open now: it reports a draft, then that it was stored
    out.append(ask())
    made[0].api.unsaved("В «Карта» есть несохранённые изменения. Закрыть?"); out.append(ask())
    made[0].api.unsaved(None); out.append(ask()[:1])
wv = types.ModuleType("webview")
wv.settings, wv.screens, wv.start = {}, [], start
wv.create_window = lambda *a, **kw: made.append(Window(*a, **kw)) or made[-1]
sys.modules["webview"] = wv
sys.argv = ["launcher.py"]
spec = importlib.util.spec_from_file_location("tb_launcher", sys.stdin.readline().strip())
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
class Backend:
    url, port = "http://127.0.0.1:1", 1
    def start(self): pass
    def stop(self): return True
launcher.Backend = Backend
assert launcher.main() == 0
sys.stdout.write(json.dumps(out))
"""


def test_the_window_asks_only_while_a_draft_is_unsaved(tmp_path):
    p = subprocess.run([sys.executable, "-X", "utf8", "-c", SCRIPT], input=f"{REPO / 'desktop' / 'launcher.py'}\n", text=True,
                       capture_output=True, encoding="utf-8", timeout=120, env={**os.environ, "TABLETOP_DATA_DIR": str(tmp_path)})
    assert p.returncode == 0, p.stderr[-2000:]
    nothing, draft, stored = json.loads(p.stdout)
    assert nothing[0] is False
    assert draft == [True, "В «Карта» есть несохранённые изменения. Закрыть?"]
    assert stored == [False]
