"""Start the web demo in one command: choose a model file, start the server, open the browser.

python scripts/demo.py [--model PATH] [--port 8010] [--no-browser]

Called by start_demo.bat (Windows) and start_demo.sh (macOS, Linux) after they prepare .venv.
Model choice, first match wins: --model, models/knn30d_listenbrainz.npz, models/knn30d.npz,
another models/*.npz, else the synthetic demo model with invented titles (built once).
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREFERRED = ("knn30d_listenbrainz.npz", "knn30d.npz")
DEMO = "demo.npz"
HOST = "127.0.0.1"


def pick_model(models_dir: Path, explicit: str | None = None) -> tuple[Path | None, str]:
    """Model file to serve and why; (None, reason) means: build the synthetic demo model."""
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise FileNotFoundError(f"--model {explicit}: file not found")
        return path, "given with --model"
    for name in PREFERRED:
        if (models_dir / name).is_file():
            return models_dir / name, "found in models/"
    others = sorted(p for p in models_dir.glob("*.npz") if p.name != DEMO)
    if others:
        return others[0], "found in models/"
    if (models_dir / DEMO).is_file():
        return models_dir / DEMO, "synthetic demo model (no real model in models/)"
    return None, "no model in models/"


def free_port(start: int, tries: int = 20, host: str = HOST) -> int:
    """First port from ``start`` that nothing listens on."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, port))
            except OSError:
                continue
            return port
    raise RuntimeError(f"no free port in {start}-{start + tries - 1}")


def open_when_ready(url: str, timeout: float = 120.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "health", timeout=2) as r:
                if r.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.5)
    print(f"The server did not answer in {timeout:.0f} s; open {url} by hand.")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--model", help="model file (.npz)")
    ap.add_argument("--port", type=int, default=8010, help="first port to try (default 8010)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    args = ap.parse_args(argv)

    models = ROOT / "models"
    model, why = pick_model(models, args.model)
    if model is None:
        sys.path.insert(0, str(ROOT / "scripts"))
        from make_demo_artifact import main as make_demo

        models.mkdir(exist_ok=True)
        model = models / DEMO
        make_demo(str(model), titles=True)
        why = "synthetic demo model (no real model in models/)"
    if "synthetic" in why:
        print("WARNING: no real model found. Serving a SYNTHETIC demo model with invented names.")
        print("Put knn30d_listenbrainz.npz (or knn30d.npz) in models/ to show the real one.")

    os.environ["MUSIC_RECSYS_MODEL"] = str(model)
    os.environ.setdefault("MUSIC_RECSYS_DB", str(ROOT / "data" / "app.db"))
    port = free_port(args.port)
    url = f"http://{HOST}:{port}/"
    print(f"Model: {model} ({why})")
    print(f"Accounts: {os.environ['MUSIC_RECSYS_DB']}")
    print(f"Open {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()

    import uvicorn

    uvicorn.run("music_recsys.api:app", host=HOST, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
