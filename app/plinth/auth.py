"""Access protection of the web interface: one password, set during first setup (no default password).

- The password is only stored as a salted scrypt hash (standard library, no extra packages).
- Logging in creates a random session token (cookie, HttpOnly, SameSite=Strict). Only a SHA-256 of it
  is stored, so that logins survive a restart without the file giving away tokens.
- After several failed attempts, logging in from this address is blocked for a while (growing wait time).
- Forgot the password: put a file named `plinth-reset` on the boot partition of the SD card
  (works on any computer). At the next start the stand asks for a new password again.

Everything is in a separate file (default ~/.config/plinth/auth.json, readable only by the owner),
apart from settings.json – so settings can be shared without handing out credentials.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import time

DEFAULT_PATH = os.path.expanduser("~/.config/plinth/auth.json")
DEFAULT_RESET_FLAG = "/boot/firmware/plinth-reset"
SESSION_DAYS = 90
MIN_LEN, MAX_LEN = 8, 200
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}       # ~16 MB memory per check, fine on the Zero 2
MAX_FAILS, WINDOW = 5, 600                    # block after 5 failed attempts within 10 min


class AuthError(ValueError):
    """Message users can understand."""


class Auth:
    def __init__(self, path: str = DEFAULT_PATH, reset_flag: str | None = DEFAULT_RESET_FLAG):
        self.path = path
        self._lock = threading.Lock()
        self._password: dict | None = None
        self._sessions: dict[str, float] = {}     # sha256(token) → expiry time
        self._fails: dict[str, list[float]] = {}  # IP → times of the failed attempts
        self._reset_seen: str | None = None        # identifier of the last processed reset file
        self._load()
        self._check_reset(reset_flag)

    # ---------- file ----------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self._password = data.get("password")
            self._reset_seen = data.get("reset_seen")
            now = time.time()
            self._sessions = {s["h"]: s["exp"] for s in data.get("sessions", []) if s["exp"] > now}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"Access file {self.path} unreadable ({e}) – first setup is offered.")
            self._password, self._sessions = None, {}

    def _save(self):
        data = {"password": self._password,
                "sessions": [{"h": h, "exp": exp} for h, exp in self._sessions.items()],
                "reset_seen": self._reset_seen}
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), prefix=".auth-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def _check_reset(self, flag: str | None):
        """Reset file present and not processed yet → delete the password.

        Not decided by "newer than auth.json": the Pi has no real-time clock, its time can be behind the
        computer's on which the file was created after a start. Instead the file is
        deleted (if allowed) and its identifier (modification time + size) remembered."""
        if not flag:
            return
        try:
            st = os.stat(flag)
        except OSError:
            return
        mark = f"{st.st_mtime_ns}:{st.st_size}"
        if mark == self._reset_seen:
            return
        print("Reset file found: password deleted, first setup is offered.")
        self._password, self._sessions, self._reset_seen = None, {}, mark
        self._save()
        try:
            os.remove(flag)
        except OSError:
            pass                      # the boot partition may only be writable by root – the identifier is enough

    # ---------- password ----------
    @staticmethod
    def _hash(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
        return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)

    @staticmethod
    def _check_new(password) -> str:
        if not isinstance(password, str):
            raise AuthError("Password missing")
        if len(password) < MIN_LEN:
            raise AuthError(f"The password must have at least {MIN_LEN} characters")
        if len(password) > MAX_LEN:
            raise AuthError("The password is too long")
        return password

    @property
    def setup_required(self) -> bool:
        return self._password is None

    def _set(self, password: str):
        salt = secrets.token_bytes(16)
        self._password = {"salt": salt.hex(), "hash": self._hash(password, salt, **SCRYPT).hex(), **SCRYPT}

    def _verify(self, password) -> bool:
        if self._password is None or not isinstance(password, str) or len(password) > MAX_LEN:
            return False
        pw = self._password
        digest = self._hash(password, bytes.fromhex(pw["salt"]), pw["n"], pw["r"], pw["p"])
        return hmac.compare_digest(digest.hex(), pw["hash"])

    # ---------- sessions ----------
    @staticmethod
    def _h(token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def _new_session(self) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[self._h(token)] = time.time() + SESSION_DAYS * 86400
        self._save()
        return token

    def check(self, token: str | None) -> bool:
        if not token or self._password is None:
            return False
        exp = self._sessions.get(self._h(token))
        if exp is None or exp < time.time():
            return False
        if exp - time.time() < (SESSION_DAYS - 1) * 86400:   # extend on use, save at most once a day
            with self._lock:
                self._sessions[self._h(token)] = time.time() + SESSION_DAYS * 86400
                self._save()
        return True

    def logout(self, token: str | None):
        if token:
            with self._lock:
                if self._sessions.pop(self._h(token), None) is not None:
                    self._save()

    # ---------- lock after failed attempts ----------
    def wait_seconds(self, ip: str) -> int:
        now = time.time()
        fails = [t for t in self._fails.get(ip, []) if now - t < WINDOW]
        self._fails[ip] = fails
        if len(fails) < MAX_FAILS:
            return 0
        lock = min(30 * 2 ** (len(fails) - MAX_FAILS), WINDOW)
        return max(0, int(fails[-1] + lock - now) + 1)

    # ---------- flows (raise AuthError with an understandable message) ----------
    def setup(self, password) -> str:
        with self._lock:
            if self._password is not None:
                raise AuthError("The stand is already set up")
            self._set(self._check_new(password))
            self._sessions = {}
            return self._new_session()

    def login(self, password, ip: str) -> str:
        wait = self.wait_seconds(ip)
        if wait:
            raise AuthError(f"Too many attempts. Please try again in {wait} s.")
        if not self._verify(password):
            self._fails.setdefault(ip, []).append(time.time())
            raise AuthError("Wrong password")
        self._fails.pop(ip, None)
        with self._lock:
            return self._new_session()

    def change_password(self, old, new, ip: str) -> str:
        """Changes the password and logs out all other devices. Returns a new session."""
        wait = self.wait_seconds(ip)
        if wait:
            raise AuthError(f"Too many attempts. Please try again in {wait} s.")
        if not self._verify(old):
            self._fails.setdefault(ip, []).append(time.time())
            raise AuthError("The current password is wrong")
        with self._lock:
            self._set(self._check_new(new))
            self._sessions = {}
            return self._new_session()
