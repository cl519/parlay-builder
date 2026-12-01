"""
Notifications to the iPhone app, through Apple's push service (APNs).

Setup lives in ~/.parlay, never the repo: apns.json (key id, team id), apns_key.p8 (the
signing key Apple issues once), and push_tokens.json (the phones that asked for pushes).

Each request carries a token signed with the key (ES256), reused for 50 minutes: Apple
rejects tokens older than an hour and throttles ones refreshed too often. An app installed
from Xcode is a development build, so its pushes go through Apple's sandbox.
"""

import base64
import json
import os
import threading
import time

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

import kalshi

TOPIC = "com.charleslee.parlays"   # the app's bundle id
HOSTS = {"sandbox": "https://api.sandbox.push.apple.com", "production": "https://api.push.apple.com"}
TOKEN_SECONDS = 50 * 60

_lock = threading.Lock()
_jwt = (0.0, "")


def _home(name):
    return os.path.join(kalshi.HOME, name)


def _config():
    with open(_home("apns.json")) as f:
        return json.load(f)


# ---------- Devices ----------

def devices():
    try:
        with open(_home("push_tokens.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def register(body):
    """The phone's device token (hex) and whether it's a sandbox (Xcode) or production build."""
    token = str(body.get("token", "")).lower()
    environment = body.get("environment", "sandbox")
    if not token or any(c not in "0123456789abcdef" for c in token) or environment not in HOSTS:
        raise ValueError("bad device token")
    with _lock:
        saved = devices()
        saved[token] = {"environment": environment, "registered": int(time.time())}
        path = _home("push_tokens.json")
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            json.dump(saved, f)
    return {"ok": True}


# ---------- Sending ----------

def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _signed_token():
    global _jwt
    with _lock:
        made, token = _jwt
        if time.time() - made < TOKEN_SECONDS:
            return token
        config = _config()
        with open(os.path.expanduser(config["key_path"]), "rb") as f:
            key = serialization.load_pem_private_key(f.read(), password=None)
        header = _b64(json.dumps({"alg": "ES256", "kid": config["key_id"]}).encode())
        claims = _b64(json.dumps({"iss": config["team_id"], "iat": int(time.time())}).encode())
        der = key.sign(f"{header}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)  # JWT wants the raw 64-byte r||s, not DER
        token = f"{header}.{claims}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
        _jwt = (time.time(), token)
        return token


def send(title, body, data=None, thread=None):
    """Notify every registered phone. Notifications with the same `thread` stack together on the
    lock screen. -> {token prefix: "sent" or why not}. One phone failing doesn't stop the others,
    and nothing raises: a notification is never worth failing the caller over."""
    phones = devices()
    if not phones:
        return {}
    try:
        authorization = f"bearer {_signed_token()}"
    except (OSError, ValueError, KeyError) as e:  # no apns.json / key yet: push isn't set up
        return {"*": f"not set up: {e}"}
    aps = {"alert": {"title": title, "body": body}, "sound": "default", **({"thread-id": thread} if thread else {})}
    payload = {"aps": aps, **(data or {})}
    headers = {"authorization": authorization, "apns-topic": TOPIC, "apns-push-type": "alert", "apns-priority": "10"}
    results = {}
    with httpx.Client(http2=True, timeout=10) as client:
        for token, info in phones.items():
            try:
                response = client.post(f"{HOSTS[info['environment']]}/3/device/{token}", json=payload, headers=headers)
                results[token[:8]] = "sent" if response.status_code == 200 else _reason(response)
            except (httpx.HTTPError, KeyError) as e:
                results[token[:8]] = f"failed: {e}"
    return results


def _reason(response):
    """Apple's reason for a rejected push ("BadDeviceToken"...), or the status when the body isn't JSON."""
    try:
        return response.json().get("reason", response.status_code)
    except ValueError:
        return response.status_code
