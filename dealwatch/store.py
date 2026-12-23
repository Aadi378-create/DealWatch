import json
import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from pathlib import Path

from .history import LOOKBACK_DAYS, assess, display_day, india_day
from .model import Watch

SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY,
    owner_uid TEXT,
    config TEXT NOT NULL,
    provider TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    next_check INTEGER NOT NULL,
    lease_token TEXT,
    lease_until INTEGER,
    failures INTEGER NOT NULL DEFAULT 0,
    last_success INTEGER,
    last_observed INTEGER,
    last_error TEXT
);
CREATE INDEX IF NOT EXISTS watches_due ON watches(active, next_check);
CREATE TABLE IF NOT EXISTS provider_cooldowns (
    provider TEXT PRIMARY KEY,
    retry_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS price_history (
    watch_id INTEGER NOT NULL REFERENCES watches(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    price_key TEXT NOT NULL,
    day INTEGER NOT NULL,
    observed_at INTEGER NOT NULL,
    payable_paise INTEGER NOT NULL,
    PRIMARY KEY (watch_id, source, price_key, day)
);
CREATE TABLE IF NOT EXISTS matches (
    watch_id INTEGER NOT NULL REFERENCES watches(id) ON DELETE CASCADE,
    offer_key TEXT NOT NULL,
    PRIMARY KEY (watch_id, offer_key)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watch_id INTEGER NOT NULL REFERENCES watches(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    payload TEXT NOT NULL,
    read_at INTEGER
);
CREATE INDEX IF NOT EXISTS alerts_unread ON alerts(read_at, id);
"""


class WatchLimitReached(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = Path(path)
        # Keep watch contexts and observations private to the local account.
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)
        with self.write() as db:
            if "owner_uid" not in {row["name"] for row in db.execute("PRAGMA table_info(watches)")}:
                db.execute("ALTER TABLE watches ADD COLUMN owner_uid TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS watches_owner ON watches(owner_uid, id)")

    def connect(self):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA synchronous = FULL")
        return db

    @contextmanager
    def write(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def add(self, watch, now, *, owner_uid=None, limit=None, reuse_identical=False):
        config = json.dumps(asdict(watch))
        with self.write() as db:
            if reuse_identical:
                existing = db.execute(
                    "SELECT id FROM watches WHERE owner_uid IS ? AND config = ? ORDER BY id LIMIT 1",
                    (owner_uid, config),
                ).fetchone()
                if existing is not None:
                    return existing["id"]
            if limit is not None:
                count = db.execute(
                    "SELECT COUNT(*) FROM watches WHERE owner_uid IS ?", (owner_uid,),
                ).fetchone()[0]
                if count >= limit:
                    raise WatchLimitReached
            return db.execute(
                "INSERT INTO watches(config, provider, next_check, owner_uid) VALUES (?, ?, ?, ?)",
                (config, watch.scope.provider, now, owner_uid),
            ).lastrowid

    def set_active(self, watch_id, active, now, *, owner_uid=None):
        with self.write() as db:
            return bool(db.execute(
                """UPDATE watches SET active = ?, next_check = CASE WHEN ? THEN ? ELSE next_check END,
                    lease_token = NULL, lease_until = NULL
                    WHERE id = ? AND owner_uid IS ? AND active != ?""",
                (active, active, now, watch_id, owner_uid, active),
            ).rowcount)

    def delete(self, watch_id, *, owner_uid=None):
        with self.write() as db:
            return bool(db.execute(
                "DELETE FROM watches WHERE id = ? AND owner_uid IS ?", (watch_id, owner_uid),
            ).rowcount)

    def delete_account_watch_data(self, *, owner_uid):
        if not isinstance(owner_uid, str) or not owner_uid:
            raise ValueError("A verified owner is required")
        with self.write() as db:
            return db.execute(
                "DELETE FROM watches WHERE owner_uid = ?", (owner_uid,),
            ).rowcount

    def claim(self, now, lease_seconds):
        with self.write() as db:
            row = db.execute(
                """SELECT id, config, failures FROM watches
                    WHERE active = 1 AND next_check <= ?
                    AND (lease_until IS NULL OR lease_until <= ?)
                    AND NOT EXISTS (SELECT 1 FROM provider_cooldowns c
                        WHERE c.provider = watches.provider AND c.retry_at > ?)
                    ORDER BY next_check, id LIMIT 1""",
                (now, now, now),
            ).fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            db.execute(
                "UPDATE watches SET lease_token = ?, lease_until = ? WHERE id = ?",
                (token, now + lease_seconds, row["id"]),
            )
            return row["id"], token, Watch.from_dict(json.loads(row["config"])), row["failures"]

    def succeed(self, watch_id, token, now, interval, observed_at, offers, *,
                source=None, prices=None, min_history_drop_bps=None):
        with self.write() as db:
            previous_observation = db.execute(
                "SELECT last_observed FROM watches WHERE id = ?", (watch_id,),
            ).fetchone()
            updated = db.execute(
                """UPDATE watches SET next_check = ?, failures = 0, last_success = ?,
                    last_observed = ?, last_error = NULL, lease_token = NULL, lease_until = NULL
                    WHERE id = ? AND lease_token = ? AND lease_until > ? AND active = 1
                    AND (last_observed IS NULL OR last_observed <= ?)""",
                (now + interval, now, observed_at, watch_id, token, now, observed_at),
            )
            if not updated.rowcount:
                return None
            if previous_observation["last_observed"] == observed_at:
                return 0
            offers = self.record_prices(
                db, watch_id, observed_at, offers, source, prices or {}, min_history_drop_bps,
            )
            previous = {
                row[0] for row in db.execute("SELECT offer_key FROM matches WHERE watch_id = ?", (watch_id,))
            }
            db.execute("DELETE FROM matches WHERE watch_id = ?", (watch_id,))
            db.executemany(
                "INSERT INTO matches VALUES (?, ?)", ((watch_id, key) for key in offers),
            )
            new_alerts = [json.dumps(payload) for key, payload in offers.items() if key not in previous]
            db.executemany(
                "INSERT INTO alerts(watch_id, created_at, payload) VALUES (?, ?, ?)",
                ((watch_id, now, payload) for payload in new_alerts),
            )
            return len(new_alerts)

    def record_prices(self, db, watch_id, observed_at, offers, source, prices, minimum_drop):
        day = india_day(observed_at)
        baseline_prices = {}
        for price_key, payable in prices.values():
            if price_key not in baseline_prices:
                baseline_prices[price_key] = [
                    row[0] for row in db.execute(
                        """SELECT payable_paise FROM price_history WHERE watch_id = ?
                            AND source = ? AND price_key = ? AND day >= ? AND day < ?""",
                        (watch_id, source, price_key, day - LOOKBACK_DAYS, day),
                    )
                ]
            db.execute(
                """INSERT INTO price_history VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(watch_id, source, price_key, day) DO UPDATE
                    SET payable_paise = excluded.payable_paise, observed_at = excluded.observed_at
                    WHERE excluded.payable_paise < price_history.payable_paise""",
                (watch_id, source, price_key, day, observed_at, payable),
            )
        db.execute("DELETE FROM price_history WHERE watch_id = ? AND day < ?",
                   (watch_id, day - LOOKBACK_DAYS))

        matching = {}
        for key, payload in offers.items():
            evidence = None
            if key in prices:
                price_key, payable = prices[key]
                evidence = assess(payable, baseline_prices[price_key])
            drop = evidence["drop_bps"] if evidence else None
            if minimum_drop is None or (drop is not None and drop >= minimum_drop):
                matching[key] = payload | {"history": evidence}
        return matching

    def history(self, watch_id, now, *, owner_uid=None):
        with closing(self.connect()) as db:
            return [
                dict(row) | {"date": display_day(row["day"])}
                for row in db.execute(
                    """SELECT p.source, p.price_key, p.day, p.observed_at, p.payable_paise
                        FROM price_history p JOIN watches w ON w.id = p.watch_id
                        WHERE p.watch_id = ? AND w.owner_uid IS ? AND p.day >= ?
                        ORDER BY p.day, p.source, p.price_key""",
                    (watch_id, owner_uid, india_day(now) - LOOKBACK_DAYS),
                )
            ]

    def fail(self, watch_id, token, now, delay, message, retry_after=0):
        with self.write() as db:
            row = db.execute(
                """UPDATE watches SET next_check = ?, failures = failures + 1, last_error = ?,
                    lease_token = NULL, lease_until = NULL
                    WHERE id = ? AND lease_token = ? AND lease_until > ? AND active = 1
                    RETURNING provider""",
                (now + delay, message, watch_id, token, now),
            ).fetchone()
            if row is not None and retry_after:
                db.execute(
                    """INSERT INTO provider_cooldowns(provider, retry_at) VALUES (?, ?)
                        ON CONFLICT(provider) DO UPDATE SET retry_at = MAX(retry_at, excluded.retry_at)""",
                    (row["provider"], now + retry_after),
                )
            return row is not None

    def watches(self, *, owner_uid=None):
        with closing(self.connect()) as db:
            return [
                dict(row) | {"config": json.loads(row["config"])}
                for row in db.execute(
                    """SELECT id, config, active, next_check, failures, last_success,
                        last_observed, last_error, c.retry_at AS provider_retry_at
                        FROM watches LEFT JOIN provider_cooldowns c USING (provider)
                        WHERE owner_uid IS ? ORDER BY id""", (owner_uid,),
                )
            ]

    def alerts(self, include_read=False, *, owner_uid=None):
        with closing(self.connect()) as db:
            return [
                dict(row) | {"payload": json.loads(row["payload"])}
                for row in db.execute(
                    """SELECT a.id, a.watch_id, a.created_at, a.payload, a.read_at
                        FROM alerts a JOIN watches w ON w.id = a.watch_id
                        WHERE w.owner_uid IS ? AND (? OR a.read_at IS NULL) ORDER BY a.id DESC""",
                    (owner_uid, include_read),
                )
            ]

    def acknowledge(self, alert_id, now, *, owner_uid=None):
        with self.write() as db:
            return bool(db.execute(
                """UPDATE alerts SET read_at = ? WHERE id = ? AND read_at IS NULL
                    AND watch_id IN (SELECT id FROM watches WHERE owner_uid IS ?)""",
                (now, alert_id, owner_uid),
            ).rowcount)
