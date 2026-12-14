"""Engine entry point.

    python -m strata_engine --port 0 --token <secret> [--data-dir DIR] [--dev] [--watch-stdin]

Prints exactly one handshake line once listening:
    STRATA_READY {"port": 51234, "version": "0.1.0"}
The token is supplied by the parent (Tauri) and never printed.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import secrets
import socket
import sys
import threading
from pathlib import Path


def default_data_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "STRATA"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "STRATA"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "strata"


def main(argv: list[str] | None = None) -> None:
    multiprocessing.freeze_support()  # required for PyInstaller + spawn workers
    ap = argparse.ArgumentParser(prog="strata-engine")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--token", default=os.environ.get("STRATA_TOKEN"))
    ap.add_argument("--data-dir", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--dev", action="store_true", help="allow the Vite dev origin and enable /api/docs")
    ap.add_argument("--watch-stdin", action="store_true", help="exit when stdin closes (parent died)")
    ap.add_argument("--version", action="store_true", help="import the analysis stack, print the version, exit")
    args = ap.parse_args(argv)
    if args.version:
        from . import __version__
        from .analysis import pipeline  # noqa: F401  (fails loudly if the frozen bundle is incomplete)
        print(f"strata-engine {__version__} (analyzer {pipeline.ANALYZER_VERSION})")
        return

    import uvicorn

    from . import __version__
    from .db import Database
    from .jobs import JobManager
    from .server import create_app

    token = args.token or secrets.token_urlsafe(32)
    data_dir = args.data_dir or Path(os.environ.get("STRATA_DATA_DIR", default_data_dir()))
    data_dir.mkdir(parents=True, exist_ok=True)
    db = Database(data_dir / "strata.db")
    jobs = JobManager(db, workers=args.workers)
    app = create_app(db, token, jobs=jobs, dev=args.dev)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", args.port))
    sock.listen(128)
    port = sock.getsockname()[1]

    if args.watch_stdin:
        def watch() -> None:
            try:
                while sys.stdin.read(1):
                    pass
            finally:
                jobs.cancel()
                os._exit(0)

        threading.Thread(target=watch, daemon=True).start()

    if not args.token:
        print(f"[dev] token: {token}", file=sys.stderr, flush=True)
    print("STRATA_READY " + json.dumps({"port": port, "version": __version__}), flush=True)
    config = uvicorn.Config(app, log_level="warning", access_log=False)
    uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
