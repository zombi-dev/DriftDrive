from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import base64
import hashlib
import http.client
import json
from pathlib import Path
import re
import secrets
from time import monotonic
from urllib.parse import parse_qs, urlencode, urlsplit

DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
PHOTOS_SCOPES = (
    "https://www.googleapis.com/auth/photoslibrary.appendonly",
    "https://www.googleapis.com/auth/photoslibrary.readonly.appcreateddata",
    "openid",
    "email",
)


@dataclass(frozen=True)
class Client:
    identifier: str
    secret: str = field(repr=False)


def load_client(path):
    try:
        if not Path(path).is_file():
            raise FileNotFoundError
        with Path(path).open("rb") as file:
            contents = file.read(65537)
        if len(contents) > 65536:
            raise ValueError
        installed = json.loads(contents)["installed"]
        client = Client(installed["client_id"], installed["client_secret"])
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.apps\.googleusercontent\.com", client.identifier):
            raise ValueError
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", client.secret):
            raise ValueError
    except FileNotFoundError as exc:
        raise RuntimeError("Choose the OAuth JSON file downloaded from Google Cloud.") from exc
    except (KeyError, ValueError, TypeError) as exc:
        raise RuntimeError("Choose a Google OAuth client JSON for the Desktop app type.") from exc
    return client


def desktop_settings(source):
    """Keep only the two fields used for desktop authorization."""
    client = load_client(source)
    settings = {"installed": {"client_id": client.identifier, "client_secret": client.secret}}
    return json.dumps(settings) + "\n"


def import_client(store, source):
    store.write_private(store.config / "oauth-client.json", desktop_settings(source))


def stage_client(source, destination):
    path = Path(destination)
    path.write_text(desktop_settings(source), encoding="utf-8")
    path.chmod(0o644)


def request_json(host, method, path, *, form=None, access=None):
    connection = http.client.HTTPSConnection(host, timeout=15)
    headers = {"Accept": "application/json"}
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    if access:
        headers["Authorization"] = f"Bearer {access}"
    try:
        connection.request(method, path, body=urlencode(form) if form else None, headers=headers)
        response = connection.getresponse()
        data = response.read(262145)
        if response.status != 200 or len(data) > 262144:
            raise RuntimeError(f"Google returned HTTP {response.status} for {path.split('?')[0]}.")
        return json.loads(data)
    finally:
        connection.close()


def exchange(client, redirect, code, verifier, *, scopes=()):
    response = request_json("oauth2.googleapis.com", "POST", "/token", form={
        "client_id": client.identifier, "client_secret": client.secret,
        "redirect_uri": redirect, "code": code, "code_verifier": verifier,
        "grant_type": "authorization_code",
    })
    if not response.get("access_token") or not response.get("refresh_token"):
        raise RuntimeError("Google sign-in did not provide offline access.")
    granted = set(response.get("scope", "").split())
    required = {scope for scope in scopes if scope.startswith("https://www.googleapis.com/auth/")}
    if granted and not required.issubset(granted):
        raise RuntimeError("Some requested permissions were declined. Review access and try again.")
    expiry = datetime.now(timezone.utc) + timedelta(seconds=int(response["expires_in"]))
    return {"access_token": response["access_token"], "refresh_token": response["refresh_token"],
            "token_type": "Bearer", "expiry": expiry.isoformat(timespec="seconds")}


def account_profile(token, photos=False):
    if photos:
        return request_json("openidconnect.googleapis.com", "GET", "/v1/userinfo",
                            access=token["access_token"])
    result = request_json("www.googleapis.com", "GET",
                          "/drive/v3/about?fields=user%28emailAddress%2CdisplayName%29",
                          access=token["access_token"])
    return result.get("user", {})


def authorize(client, scopes, browser, is_cancelled, wait=300):
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(32)
    callback = {}

    class Callback(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(3)
            super().setup()

        def log_message(self, *_):
            return

        def do_GET(self):
            url = urlsplit(self.path)
            options = parse_qs(url.query)
            matches = options.get("state", [])
            code = options.get("code", [])
            if (url.path != "/" or len(matches) != 1
                    or not secrets.compare_digest(matches[0].encode(), state.encode())
                    or (len(code) != 1 and "error" not in options)):
                self.send_error(400, "Invalid sign-in response")
                return
            callback["code"] = code[0] if len(code) == 1 and "error" not in options else ""
            body = b"Return to Drift Drive to finish signing in. You can close this tab."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 0.25
        redirect = f"http://127.0.0.1:{server.server_port}/"
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": client.identifier, "redirect_uri": redirect, "response_type": "code",
            "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent select_account",
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        })
        browser(url)
        deadline = monotonic() + wait
        while not callback and not is_cancelled() and monotonic() < deadline:
            server.handle_request()
    if is_cancelled():
        raise InterruptedError("Google sign-in stopped.")
    if not callback:
        raise RuntimeError("Google sign-in timed out.")
    if not callback["code"]:
        raise RuntimeError("Google sign-in was declined.")
    return exchange(client, redirect, callback["code"], verifier, scopes=scopes)
