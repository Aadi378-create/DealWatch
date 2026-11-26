import json
import os
from urllib.parse import urlsplit


class AuthenticationRejected(Exception):
    pass


class AuthenticationUnavailable(Exception):
    pass


def load_configuration(*, allow_emulator=False):
    emulator = os.environ.get("FIREBASE_AUTH_EMULATOR_HOST")
    raw_config = os.environ.get("DEALWATCH_FIREBASE_WEB_CONFIG")
    if emulator:
        if not allow_emulator:
            raise ValueError("Firebase Auth emulator requires the local serve --auth-emulator option")
        address = urlsplit(f"http://{emulator}")
        if (address.hostname not in {"localhost", "127.0.0.1"} or not address.port
                or address.username is not None or address.password is not None
                or address.path or address.query or address.fragment):
            raise ValueError("Use a loopback host and port for the Firebase Auth emulator")
        if raw_config:
            raise ValueError("Remove the live Firebase web config when running the emulator")
        return {"apiKey": "demo-key", "projectId": "demo-dealwatch"}, f"http://{emulator}"

    if allow_emulator:
        raise ValueError("Start the Firebase Auth emulator and set FIREBASE_AUTH_EMULATOR_HOST")
    if not raw_config:
        raise ValueError("Set DEALWATCH_FIREBASE_WEB_CONFIG or use the local Auth emulator")
    config = json.loads(raw_config)
    keys = ("apiKey", "authDomain", "projectId", "appId")
    if not isinstance(config, dict) or not all(
        isinstance(config.get(key), str) and config[key].strip() for key in keys
    ):
        raise ValueError("Firebase web config needs apiKey, authDomain, projectId, and appId")
    return {key: config[key] for key in keys}, None


class FirebaseVerifier:
    def __init__(self, project_id):
        from firebase_admin import auth, exceptions, initialize_app

        self.auth = auth
        self.exceptions = exceptions
        self.app = initialize_app(options={"projectId": project_id, "httpTimeout": 10})

    def __call__(self, token):
        auth = self.auth
        try:
            claims = auth.verify_id_token(token, app=self.app, check_revoked=True)
        except auth.CertificateFetchError as error:
            raise AuthenticationUnavailable from error
        except (ValueError, auth.InvalidIdTokenError, auth.ExpiredIdTokenError,
                auth.RevokedIdTokenError, auth.UserDisabledError, auth.UserNotFoundError) as error:
            raise AuthenticationRejected from error
        except self.exceptions.FirebaseError as error:
            raise AuthenticationUnavailable from error
        identity = claims.get("firebase")
        uid = claims.get("uid")
        if (not isinstance(identity, dict) or identity.get("sign_in_provider") != "phone"
                or not claims.get("phone_number") or not isinstance(uid, str) or not 0 < len(uid) <= 128):
            raise AuthenticationRejected
        return uid
