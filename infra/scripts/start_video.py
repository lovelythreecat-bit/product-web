"""Start a sibling videoAgent process with configuration from a private stdin pipe."""

import argparse
import json
import signal
import sys
import threading
from pathlib import Path


def serve_worker(settings):
    """Mirror worker_main.main's checks and shutdown with explicit runtime settings."""
    from cryptography.fernet import Fernet
    from video_agent.db import Database
    from video_agent.service import VideoAgent
    from video_agent.settings_service import SettingsService
    from video_agent.worker_main import run_worker

    Fernet(settings.secret_key.encode("ascii"))
    database = Database.from_settings(settings)
    try:
        service = SettingsService(database, settings.secret_key)
        agent = VideoAgent(settings.home, database=database, settings_service=service)
        stop = threading.Event()
        for name in ("SIGINT", "SIGTERM"):
            signal.signal(getattr(signal, name), lambda *_: stop.set())
        run_worker(agent, stop)
    finally:
        database.close()


def run(args, values):
    from video_agent.runtime import RuntimeSettings

    settings = RuntimeSettings.from_env(values, validate_tokens=args.role == "video-api")
    if "VIDEO_AGENT_FONT_DIR" in values:
        from video_agent import media

        media.FONT_DIR = Path(values["VIDEO_AGENT_FONT_DIR"])
    if args.role == "video-worker":
        serve_worker(settings)
    else:
        import uvicorn
        from api_app.app import create_app

        uvicorn.run(create_app(settings), host=args.host, port=args.port, access_log=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("video-api", "video-worker"))
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    try:
        with sys.stdin.buffer as pipe:
            values = json.load(pipe)
        if not isinstance(values, dict) or not all(
            k.startswith("VIDEO_AGENT_") and isinstance(v, str) for k, v in values.items()
        ):
            raise ValueError()
        run(args, values)
        return 0
    except Exception:
        print("Video service failed. Check configuration and database access.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # The manager sets cwd to the sibling checkout and uses its own Python environment.
    sys.path.insert(0, str(Path.cwd()))
    raise SystemExit(main())
