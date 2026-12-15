"""scripts/demo.py: which model the one-click demo serves, and on which port."""

import importlib.util
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("demo", ROOT / "scripts" / "demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def touch(d: Path, *names: str) -> None:
    for n in names:
        (d / n).write_bytes(b"x")


def test_model_order(tmp_path):
    assert demo.pick_model(tmp_path) == (None, "no model in models/")
    touch(tmp_path, "demo.npz")
    assert demo.pick_model(tmp_path)[0].name == "demo.npz"
    assert "synthetic" in demo.pick_model(tmp_path)[1]
    touch(tmp_path, "zz_other.npz")
    assert demo.pick_model(tmp_path)[0].name == "zz_other.npz"
    touch(tmp_path, "knn30d.npz")
    assert demo.pick_model(tmp_path)[0].name == "knn30d.npz"
    touch(tmp_path, "knn30d_listenbrainz.npz")
    assert demo.pick_model(tmp_path)[0].name == "knn30d_listenbrainz.npz"
    assert demo.pick_model(tmp_path, str(tmp_path / "demo.npz"))[0].name == "demo.npz"
    with pytest.raises(FileNotFoundError):
        demo.pick_model(tmp_path, str(tmp_path / "missing.npz"))


def test_free_port_skips_a_busy_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        port = demo.free_port(busy, tries=5)
        assert port != busy and busy < port <= busy + 4
