"""Who may talk to the agent: pairing code -> session token.

How it works:
  1. When the agent starts it prints a pairing code in its terminal (only someone who can see
     that terminal knows it).
  2. The page sends the code to POST /api/v1/session and gets back a session: a random token
     that it sends with every later request.
  3. A session may also be granted "system" control (mouse, volume, zoom, media), but only
     if the agent was started with --allow-system-control and the page asks for it.

Nothing is stored on disk. Restart the agent and every session is gone.
"""
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

# No 0/O, 1/I/L, so a code is easy to read from a terminal.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8


class PairingError(Exception):
    code = "pairing_failed"


class InvalidPairingCode(PairingError):
    code = "invalid_pairing_code"


class PairingLocked(PairingError):
    code = "pairing_locked"

    def __init__(self, retry_after):
        super().__init__("too many wrong codes")
        self.retry_after = retry_after


class SystemControlNotAllowed(PairingError):
    code = "system_control_disabled"


@dataclass(frozen=True)
class Session:
    id: str
    token: str
    preview_key: str      # only opens the camera preview, so it can sit in an <img src> URL
    scopes: frozenset

    @property
    def can_control_system(self):
        return "system" in self.scopes


def normalize_code(text):
    return "".join(ch for ch in str(text).upper() if ch.isalnum())


class SessionStore:
    def __init__(self, allow_system_control=False, max_sessions=8, max_failures=5,
                 lockout_seconds=60.0, clock=time.monotonic, code=None):
        self.allow_system_control = allow_system_control
        self.max_sessions = max_sessions
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._code = normalize_code(code) if code else "".join(
            secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        self._sessions = []                 # oldest first
        self._failures = 0
        self._locked_until = 0.0
        self._lock = threading.Lock()
        self.on_revoke = None               # called with a Session when it stops being valid

    @property
    def pairing_code(self):
        """The code as it is shown to the person, like ABCD-EFGH."""
        return f"{self._code[:4]}-{self._code[4:]}"

    def pair(self, code, system_control=False):
        """Trade the pairing code for a new session. Raises PairingError."""
        if system_control and not self.allow_system_control:
            raise SystemControlNotAllowed("the agent was not started with --allow-system-control")
        evicted = None
        with self._lock:
            now = self._clock()
            if now < self._locked_until:
                raise PairingLocked(self._locked_until - now)
            if not hmac.compare_digest(normalize_code(code).encode(), self._code.encode()):
                self._failures += 1
                if self._failures >= self.max_failures:
                    self._failures = 0
                    self._locked_until = now + self.lockout_seconds
                raise InvalidPairingCode("wrong pairing code")
            self._failures = 0
            scopes = frozenset({"basic", "system"} if system_control else {"basic"})
            session = Session(secrets.token_hex(4), secrets.token_urlsafe(32),
                              secrets.token_urlsafe(16), scopes)
            self._sessions.append(session)
            if len(self._sessions) > self.max_sessions:
                evicted = self._sessions.pop(0)
        if evicted is not None:
            self._revoked(evicted)
        return session

    def authenticate(self, token):
        """The session that owns this token, or None."""
        return self._find(token, lambda s: s.token)

    def authenticate_preview(self, key):
        return self._find(key, lambda s: s.preview_key)

    def _find(self, secret, field):
        if not secret or not isinstance(secret, str):
            return None
        found = None
        with self._lock:
            for session in self._sessions:      # compares every one, so timing says nothing
                if hmac.compare_digest(secret.encode(), field(session).encode()):
                    found = session
        return found

    def revoke(self, session):
        with self._lock:
            if session not in self._sessions:
                return False
            self._sessions.remove(session)
        self._revoked(session)
        return True

    def has_system_session(self):
        with self._lock:
            return any(s.can_control_system for s in self._sessions)

    @property
    def count(self):
        return len(self._sessions)

    def _revoked(self, session):
        if self.on_revoke is not None:
            self.on_revoke(session)
