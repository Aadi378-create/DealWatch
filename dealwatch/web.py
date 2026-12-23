from functools import wraps
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request

from .firebase_auth import (
    AuthenticationRejected,
    AuthenticationUnavailable,
    FirebaseVerifier,
    load_configuration,
)
from .model import Watch
from .store import Store, WatchLimitReached
from .worker import unix_now

PLATFORMS = (
    ("swiggy-food", "Swiggy"), ("swiggy-dineout", "Swiggy Dineout"),
    ("zomato", "Zomato"), ("district", "District"), ("cinepolis", "Cinépolis"),
    ("bookmyshow", "BookMyShow"), ("pvr", "PVR"), ("zepto", "Zepto"),
    ("blinkit", "Blinkit"), ("amazon", "Amazon"), ("flipkart", "Flipkart"),
    ("myntra", "Myntra"), ("ajio", "AJIO"),
)


def create_app(db_path=Path("dealwatch.sqlite3"), *, configuration=None, verify_token=None,
               allow_emulator=False):
    if configuration is None:
        configuration = load_configuration(allow_emulator=allow_emulator)
    web_config, emulator_url = configuration
    verifier = verify_token if verify_token is not None else FirebaseVerifier(web_config["projectId"])
    store = Store(db_path)
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8192

    def verified(view):
        @wraps(view)
        def protected(*args, **kwargs):
            scheme, _, token = request.headers.get("Authorization", "").partition(" ")
            if scheme.lower() != "bearer" or not token or len(token) > 8192 or any(
                char.isspace() for char in token
            ):
                return {"error": "Phone sign-in required."}, 401
            try:
                uid = verifier(token)
                g.owner_uid = f"{web_config['projectId']}:{uid}"
            except AuthenticationRejected:
                return {"error": "Sign in again with your phone number."}, 401
            except AuthenticationUnavailable:
                return {"error": "Verification is temporarily unavailable. Retry shortly."}, 503
            return view(*args, **kwargs)
        return protected

    @app.after_request
    def set_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        if not request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def index():
        return render_template("sign_in.html", emulator=bool(emulator_url), platforms=PLATFORMS)

    @app.get("/auth/config")
    def client_config():
        return {"firebase": web_config, "emulatorUrl": emulator_url}

    @app.get("/api/session")
    @verified
    def session():
        return {"verified": True, "watch_count": len(store.watches(owner_uid=g.owner_uid))}

    @app.get("/api/watches")
    @verified
    def watches():
        return jsonify(store.watches(owner_uid=g.owner_uid))

    @app.post("/api/watches")
    @verified
    def add_watch():
        data = request.get_json(silent=True)
        try:
            watch = Watch.from_dict(data)
            if watch.interval_seconds < 900:
                return {"error": "The minimum check interval is 15 minutes."}, 400
            watch_id = store.add(watch, unix_now(), owner_uid=g.owner_uid, limit=20, reuse_identical=True)
        except (ValueError, TypeError, KeyError):
            return {"error": "Invalid watch configuration."}, 400
        except WatchLimitReached:
            return {"error": "You can save up to 20 watches."}, 409
        return {"id": watch_id}, 201

    @app.patch("/api/watches/<int:watch_id>")
    @verified
    def update_watch(watch_id):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or type(data.get("active")) is not bool:
            return {"error": "Supply an active flag."}, 400
        changed = store.set_active(watch_id, data["active"], unix_now(), owner_uid=g.owner_uid)
        return {"changed": changed}

    @app.delete("/api/watches/<int:watch_id>")
    @verified
    def delete_watch(watch_id):
        if not store.delete(watch_id, owner_uid=g.owner_uid):
            return {"error": "Watch not found."}, 404
        return "", 204

    @app.delete("/api/account/watch-data")
    @verified
    def delete_account_watch_data():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or data.get("confirm") is not True:
            return {"error": "Confirm removal of all saved watches and watch history."}, 400
        deleted = store.delete_account_watch_data(owner_uid=g.owner_uid)
        return {"deleted_watches": deleted}

    @app.get("/api/watches/<int:watch_id>/history")
    @verified
    def history(watch_id):
        return jsonify(store.history(watch_id, unix_now(), owner_uid=g.owner_uid))

    @app.get("/api/alerts")
    @verified
    def alerts():
        return jsonify(store.alerts(request.args.get("all") == "true", owner_uid=g.owner_uid))

    @app.post("/api/alerts/<int:alert_id>/ack")
    @verified
    def acknowledge(alert_id):
        return {"changed": store.acknowledge(alert_id, unix_now(), owner_uid=g.owner_uid)}

    return app
