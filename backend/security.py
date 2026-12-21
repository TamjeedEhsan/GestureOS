"""Who may talk to the agent: pairing code -> session token.

How it works:
  1. When the agent starts it prints a pairing code in its terminal (only someone who can see
     that terminal knows it).
  2. The page sends the code to POST /api/v1/session and gets back a session: a random token
     that it sends with every later request.
  3. A session may also be granted "system" control (mouse, volume, zoom, media), but only
     if the agent was started with --allow-system-control and the page asks for it.

The camera picture cannot use the session token (an <img> tag cannot send headers), so the page asks
for a preview ticket: a random value that works once, for a short time, for one session. See
SessionStore.issue_preview_ticket. A ticket that is copied from a URL is useless after the picture has
opened, and it dies with its session.

Nothing is stored on disk. Restart the agent and every session is gone.
"""
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

# No 0/O, 1/I/L, so a code is easy to read from a terminal.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8

PREVIEW_TICKET_SECONDS = 30.0   # how long a ticket can wait before it is used
MAX_TICKETS_PER_SESSION = 8     # unused tickets kept per session; the oldest are dropped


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
    scopes: frozenset

    @property
    def can_control_system(self):
        return "system" in self.scopes


def normalize_code(text):
    return "".join(ch for ch in str(text).upper() if ch.isalnum())


class SessionStore:
    def __init__(self, allow_system_control=False, max_sessions=8, max_failures=5,
                 lockout_seconds=60.0, clock=time.monotonic, code=None,
                 ticket_seconds=PREVIEW_TICKET_SECONDS):
        self.allow_system_control = allow_system_control
        self.max_sessions = max_sessions
        self.max_failures = max_failures
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._code = normalize_code(code) if code else "".join(
            secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        self._sessions = []                 # oldest first
        self.ticket_seconds = ticket_seconds
        self._tickets = {}                  # sha256(ticket) -> (session id, expires at)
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
            session = Session(secrets.token_hex(4), secrets.token_urlsafe(32), scopes)
            self._sessions.append(session)
            if len(self._sessions) > self.max_sessions:
                evicted = self._sessions.pop(0)
                self._forget_tickets(evicted)
        if evicted is not None:
            self._revoked(evicted)
        return session

    def authenticate(self, token):
        """The session that owns this token, or None."""
        return self._find(token, lambda s: s.token)

    def _find(self, secret, field):
        if not secret or not isinstance(secret, str):
            return None
        found = None
        with self._lock:
            for session in self._sessions:      # compares every one, so timing says nothing
                if hmac.compare_digest(secret.encode(), field(session).encode()):
                    found = session
        return found

    # --- preview tickets ---------------------------------------------------------------------
    @staticmethod
    def _ticket_key(ticket):
        return hashlib.sha256(ticket.encode()).hexdigest()

    def issue_preview_ticket(self, session):
        """A new one-use ticket for this session's camera picture. Returns (ticket, seconds it lasts).
        Only the hash is kept, and only until it is used, expires, or the session ends."""
        ticket = secrets.token_urlsafe(16)
        with self._lock:
            if session not in self._sessions:
                raise PairingError("the session has ended")
            now = self._clock()
            self._drop_expired_tickets(now)
            mine = [k for k, (sid, _) in self._tickets.items() if sid == session.id]
            for key in mine[:max(0, len(mine) - MAX_TICKETS_PER_SESSION + 1)]:
                del self._tickets[key]      # dicts keep their order, so these are the oldest
            self._tickets[self._ticket_key(ticket)] = (session.id, now + self.ticket_seconds)
        return ticket, self.ticket_seconds

    def redeem_preview_ticket(self, ticket):
        """Trade a ticket for its session. A ticket works once: this removes it either way."""
        if not ticket or not isinstance(ticket, str) or len(ticket) > 128:
            return None
        with self._lock:
            now = self._clock()
            entry = self._tickets.pop(self._ticket_key(ticket), None)
            if entry is None or now >= entry[1]:
                return None
            for session in self._sessions:
                if session.id == entry[0]:
                    return session
        return None

    def _drop_expired_tickets(self, now):
        for key in [k for k, (_, expires) in self._tickets.items() if now >= expires]:
            del self._tickets[key]

    def is_active(self, session_id):
        """Is the session with this id still valid (not revoked, not evicted)?"""
        with self._lock:
            return any(s.id == session_id for s in self._sessions)

    def revoke(self, session):
        with self._lock:
            if session not in self._sessions:
                return False
            self._sessions.remove(session)
            self._forget_tickets(session)
        self._revoked(session)
        return True

    def has_system_session(self):
        with self._lock:
            return any(s.can_control_system for s in self._sessions)

    @property
    def count(self):
        return len(self._sessions)

    def _forget_tickets(self, session):
        for key in [k for k, (sid, _) in self._tickets.items() if sid == session.id]:
            del self._tickets[key]

    def _revoked(self, session):
        if self.on_revoke is not None:
            self.on_revoke(session)
