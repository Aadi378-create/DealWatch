import json
import os
import sqlite3
import time
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

try:
    from dealwatch.web import create_app
except ModuleNotFoundError as error:
    if error.name != "flask":
        raise
    create_app = None

from dealwatch.model import Scope, Watch
from dealwatch.store import Store
from dealwatch.firebase_auth import (
    AuthenticationRejected,
    AuthenticationUnavailable,
    FirebaseVerifier,
    load_configuration,
)

CONFIG = ({"apiKey": "demo-key", "projectId": "demo-dealwatch"}, None)
WATCH = {
    "scope": {"provider": "swiggy-dineout", "outlet": "branch", "context": "area"},
    "min_discount_bps": 4000,
}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def emulate_request(path, data=None):
    host = os.environ["FIREBASE_AUTH_EMULATOR_HOST"]
    body = json.dumps(data).encode() if data is not None else None
    request = Request(f"http://{host}/{path}", body, {"Content-Type": "application/json"})
    with urlopen(request, timeout=5) as response:
        return json.load(response)


class FirebaseConfigurationTest(unittest.TestCase):
    def test_local_emulator_requires_explicit_opt_in(self):
        with patch.dict(os.environ, {"FIREBASE_AUTH_EMULATOR_HOST": "127.0.0.1:9099"}, clear=True):
            with self.assertRaisesRegex(ValueError, "requires the local"):
                load_configuration()
            config, url = load_configuration(allow_emulator=True)
        self.assertEqual(config["projectId"], "demo-dealwatch")
        self.assertEqual(url, "http://127.0.0.1:9099")

    def test_emulator_mode_rejects_live_configuration_and_nonlocal_hosts(self):
        for host, live_config in (
            ("remote.example:9099", ""), ("localhost:9099", "{}"),
            ("@localhost:9099", ""), ("", "{}"),
        ):
            with self.subTest(host=host, live_config=live_config):
                with patch.dict(os.environ, {"FIREBASE_AUTH_EMULATOR_HOST": host,
                                             "DEALWATCH_FIREBASE_WEB_CONFIG": live_config}, clear=True):
                    with self.assertRaises(ValueError):
                        load_configuration(allow_emulator=True)


@unittest.skipUnless(create_app, "Install requirements-web.txt to test the web app")
class AccountIsolationTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "watches.sqlite3"

        def verify(token):
            if token == "unavailable":
                raise AuthenticationUnavailable
            if token not in {"alice", "bob"}:
                raise AuthenticationRejected
            return token

        self.client = create_app(self.path, configuration=CONFIG, verify_token=verify).test_client()

    def test_auth_required_and_storage_is_scoped_to_verified_user(self):
        alice, bob = bearer("alice"), bearer("bob")
        self.assertEqual(self.client.get("/api/session").status_code, 401)
        self.assertEqual(self.client.get("/api/session", headers=bearer("invalid")).status_code, 401)
        self.assertEqual(self.client.get("/api/session", headers=bearer("unavailable")).status_code, 503)
        response = self.client.post("/api/watches", json=WATCH, headers=alice)
        self.assertEqual(response.status_code, 201)
        watch_id = response.json["id"]
        store = Store(self.path)
        self.assertEqual(store.watches(), [])
        self.assertEqual(self.client.get("/api/watches", headers=bob).json, [])
        self.assertFalse(self.client.patch(f"/api/watches/{watch_id}", json={"active": False},
                                           headers=bob).json["changed"])
        self.assertEqual(self.client.delete(f"/api/watches/{watch_id}", headers=bob).status_code, 404)

        now = int(time.time())
        _, token, _, _ = store.claim(now, 60)
        store.succeed(watch_id, token, now, 900, now, {"a": {"title": "offer"}},
                      source="test", prices={"a": ("example", 49900)})
        history_path = f"/api/watches/{watch_id}/history"
        self.assertEqual(self.client.get(history_path, headers=alice).json[0]["payable_paise"], 49900)
        self.assertEqual(self.client.get(history_path, headers=bob).json, [])
        self.assertEqual(self.client.get(history_path).status_code, 401)
        self.assertEqual(self.client.get("/api/alerts", headers=bob).json, [])
        alert_id = self.client.get("/api/alerts", headers=alice).json[0]["id"]
        self.assertFalse(self.client.post(f"/api/alerts/{alert_id}/ack", headers=bob).json["changed"])
        self.assertTrue(self.client.post(f"/api/alerts/{alert_id}/ack", headers=alice).json["changed"])

    def test_watch_retries_reuse_identical_rule_without_cross_account_sharing(self):
        alice, bob = bearer("alice"), bearer("bob")
        first = self.client.post("/api/watches", headers=alice, json=WATCH)
        retry = self.client.post("/api/watches", headers=alice, json=WATCH)
        other = self.client.post("/api/watches", headers=bob, json=WATCH)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.json, first.json)
        self.assertNotEqual(other.json["id"], first.json["id"])
        self.assertEqual(len(self.client.get("/api/watches", headers=alice).json), 1)
        changed = self.client.post("/api/watches", headers=alice, json=WATCH | {"min_discount_bps": 4500})
        self.assertNotEqual(changed.json["id"], first.json["id"])

    def test_client_cannot_supply_owner_or_schedule_high_frequency(self):
        alice = bearer("alice")
        for watch in (WATCH | {"owner_uid": "bob"}, WATCH | {"interval_seconds": 60}):
            self.assertEqual(self.client.post("/api/watches", headers=alice, json=watch).status_code, 400)

    def test_watch_data_erasure_requires_confirmation_and_only_deletes_current_owner(self):
        alice, bob = bearer("alice"), bearer("bob")
        alice_id = self.client.post("/api/watches", headers=alice, json=WATCH).json["id"]
        self.client.post("/api/watches", headers=bob, json=WATCH)
        store = Store(self.path)
        cli_id = store.add(Watch(Scope("swiggy-dineout", "local", "area"), min_discount_bps=4000), 1)
        now = int(time.time())
        _, token, _, _ = store.claim(now, 60)
        # The CLI watch was due first; pause it to exercise Alice's actual data.
        store.set_active(cli_id, False, now)
        _, token, _, _ = store.claim(now, 60)
        store.succeed(alice_id, token, now, 900, now, {"a": {"title": "offer"}},
                      source="test", prices={"a": ("example", 49900)})
        self.assertTrue(self.client.get("/api/alerts", headers=alice).json)
        path = "/api/account/watch-data"
        self.assertEqual(self.client.delete(path, json={"confirm": True}).status_code, 401)
        self.assertEqual(self.client.delete(path, headers=alice, json={"confirm": "true"}).status_code, 400)
        self.assertEqual(self.client.delete(path, headers=alice, json={"confirm": True, "owner_uid": "bob"}).json,
                         {"deleted_watches": 1})
        self.assertEqual(self.client.get("/api/watches", headers=alice).json, [])
        self.assertEqual(self.client.get("/api/alerts", headers=alice).json, [])
        self.assertEqual(self.client.get(f"/api/watches/{alice_id}/history", headers=alice).json, [])
        self.assertEqual(len(self.client.get("/api/watches", headers=bob).json), 1)
        self.assertEqual(store.watches()[0]["id"], cli_id)
        self.assertEqual(self.client.delete(path, headers=alice, json={"confirm": True}).json,
                         {"deleted_watches": 0})

    def test_legacy_schema_migration_preserves_unowned_watches(self):
        path = self.path.with_name("legacy.sqlite3")
        store = Store(path)
        watch_id = store.add(Watch(Scope("swiggy-dineout", "legacy", "area"), min_discount_bps=4000), 1)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DROP INDEX watches_owner")
            db.execute("ALTER TABLE watches DROP COLUMN owner_uid")
        migrated = Store(path)
        self.assertEqual(migrated.watches()[0]["id"], watch_id)
        self.assertEqual(migrated.watches(owner_uid="alice"), [])


@unittest.skipUnless(create_app and os.environ.get("FIREBASE_AUTH_EMULATOR_HOST"),
                     "Start the Firebase Auth emulator to run OTP integration")
class EmulatorOtpTest(unittest.TestCase):
    def test_wrong_code_fails_and_real_emulator_token_verifies(self):
        phone = "+16505550101"
        pending = emulate_request("identitytoolkit.googleapis.com/v1/accounts:sendVerificationCode?key=demo-key",
                                  {"phoneNumber": phone})
        codes = emulate_request("emulator/v1/projects/demo-dealwatch/verificationCodes")["verificationCodes"]
        code = next(item["code"] for item in codes if item["sessionInfo"] == pending["sessionInfo"])
        path = "identitytoolkit.googleapis.com/v1/accounts:signInWithPhoneNumber?key=demo-key"
        with self.assertRaises(HTTPError) as failure:
            emulate_request(path, pending | {"code": "000000" if code != "000000" else "999999"})
        with failure.exception as response:
            self.assertEqual(response.code, 400)
        token = emulate_request(path, pending | {"code": code})["idToken"]
        with TemporaryDirectory() as temp:
            verifier = FirebaseVerifier("demo-dealwatch")
            self.addCleanup(__import__("firebase_admin").delete_app, verifier.app)
            app = create_app(Path(temp) / "db.sqlite3", configuration=CONFIG, verify_token=verifier)
            self.assertEqual(app.test_client().get("/api/session", headers=bearer(token)).json,
                             {"verified": True, "watch_count": 0})
            self.assertEqual(app.test_client().post("/api/watches", headers=bearer(token), json=WATCH)
                             .status_code, 201)
            anonymous = emulate_request("identitytoolkit.googleapis.com/v1/accounts:signUp?key=demo-key",
                                        {"returnSecureToken": True})["idToken"]
            self.assertEqual(app.test_client().get("/api/session", headers=bearer(anonymous)).status_code,
                             401)
            verifier.auth.update_user(verifier(token), disabled=True, app=verifier.app)
            self.assertEqual(app.test_client().get("/api/session", headers=bearer(token)).status_code,
                             401)
