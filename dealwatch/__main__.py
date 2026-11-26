import argparse
import json
import logging
import sqlite3
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from .demo import setup_demo
from .model import PROVIDERS, Watch
from .providers import FileProvider
from .store import Store
from .worker import Worker, unix_now


def print_json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def drain(worker, limit=100):
    for _ in range(limit):
        if not worker.check_one():
            break


def make_parser():
    parser = argparse.ArgumentParser(description="Watch food offers and checkout prices")
    parser.add_argument("--db", type=Path, help="Override the default SQLite database path")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run a simulated end-to-end demo")
    demo.add_argument("--directory", type=Path, help="Keep the generated demo database and fixtures")
    add = commands.add_parser("add", help="Create a watch from a JSON file")
    add.add_argument("config", type=Path)
    commands.add_parser("watches", help="List saved watches and check health")
    for command in ("pause", "resume", "delete", "ack"):
        action = commands.add_parser(command)
        action.add_argument("id", type=int)
    alerts = commands.add_parser("alerts", help="Read the local alert inbox")
    alerts.add_argument("--all", action="store_true")
    worker = commands.add_parser("worker", help="Check watches against a normalized price feed")
    feeds = worker.add_mutually_exclusive_group(required=True)
    feeds.add_argument("--fixtures", type=Path, help="Read simulated snapshots")
    feeds.add_argument("--feed", type=Path, help="Read an authorized public catalog export")
    worker.add_argument("--source", help="Stable identifier for the authorized export")
    worker.add_argument("--once", action="store_true", help="Process one batch and exit")
    history = commands.add_parser("history", help="Show up to 90 days of recorded checkout prices")
    history.add_argument("id", type=int)
    serve = commands.add_parser("serve", help="Run the local Firebase sign-in interface")
    serve.add_argument("--port", type=int, default=8080)
    serve.add_argument("--auth-emulator", action="store_true",
                       help="Use the local Firebase Auth emulator and its test database")
    return parser


def run_demo(directory):
    store = Store(directory / "dealwatch.sqlite3")
    path = directory / "fixtures.json"
    setup_demo(store, path, unix_now())
    provider = FileProvider(path)
    drain(Worker(store, dict.fromkeys(PROVIDERS, provider)))
    print_json(store.alerts())


def main():
    parser = make_parser()
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.command == "demo":
            if args.directory is None:
                with TemporaryDirectory(prefix="dealwatch-") as temp:
                    run_demo(Path(temp))
            else:
                args.directory.mkdir(mode=0o700)
                run_demo(args.directory)
            return 0

        if args.command == "serve":
            db_path = args.db
            if db_path is None:
                db_path = Path(".demo/emulator.sqlite3") if args.auth_emulator else Path("dealwatch.sqlite3")
            try:
                from .web import create_app
                if args.auth_emulator and args.db is None:
                    db_path.parent.mkdir(exist_ok=True)
                app = create_app(db_path, allow_emulator=args.auth_emulator)
            except ModuleNotFoundError as error:
                if error.name not in {"firebase_admin", "flask"}:
                    raise
                raise ValueError("Install requirements-web.txt to use Firebase sign-in") from error
            app.run(host="127.0.0.1", port=args.port)
            return 0

        store = Store(args.db if args.db is not None else Path("dealwatch.sqlite3"))
        if args.command == "add":
            data = json.loads(args.config.read_text(encoding="utf-8"))
            print_json({"id": store.add(Watch.from_dict(data), unix_now())})
        elif args.command == "watches":
            print_json(store.watches())
        elif args.command == "history":
            print_json(store.history(args.id, unix_now()))
        elif args.command == "alerts":
            print_json(store.alerts(args.all))
        elif args.command in ("pause", "resume"):
            print_json({"changed": store.set_active(args.id, args.command == "resume", unix_now())})
        elif args.command == "delete":
            print_json({"deleted": store.delete(args.id)})
        elif args.command == "ack":
            print_json({"changed": store.acknowledge(args.id, unix_now())})
        elif args.command == "worker":
            if args.feed and not args.source:
                raise ValueError("--feed requires a stable --source name")
            if args.fixtures and args.source:
                raise ValueError("--source is only for authorized feeds")
            provider = (
                FileProvider(args.feed, f"feed:{args.source}") if args.feed
                else FileProvider(args.fixtures)
            )
            worker = Worker(store, dict.fromkeys(PROVIDERS, provider))
            drain(worker)
            while not args.once:
                time.sleep(2)
                drain(worker)
        return 0
    except KeyboardInterrupt:
        return 0
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
