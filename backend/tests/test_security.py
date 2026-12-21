import pytest

from security import (MAX_TICKETS_PER_SESSION, InvalidPairingCode, PairingError, PairingLocked, SessionStore,
                      SystemControlNotAllowed, normalize_code)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def store(**kwargs):
    kwargs.setdefault("code", "ABCD2345")
    return SessionStore(**kwargs)


def test_generated_codes_are_random_and_easy_to_read():
    first, second = SessionStore(), SessionStore()
    assert first.pairing_code != second.pairing_code
    code = first.pairing_code
    assert len(code) == 9 and code[4] == "-"
    assert not set(code.replace("-", "")) & set("01OIL")


def test_the_right_code_gives_a_session_in_any_spelling():
    s = store()
    assert s.pairing_code == "ABCD-2345"
    for spelling in ("ABCD-2345", "abcd2345", " abcd 2345 "):
        session = s.pair(spelling)
        assert s.authenticate(session.token) == session
    assert normalize_code("ab-cd") == "ABCD"


def test_sessions_have_different_secrets():
    s = store()
    one, two = s.pair("ABCD2345"), s.pair("ABCD2345")
    assert one.token != two.token and one.id != two.id
    assert not hasattr(one, "preview_key")                  # there is no long-lived picture key any more


@pytest.mark.parametrize("secret", [None, "", "nope", 5, "ABCD2345"])
def test_unknown_tokens_are_refused(secret):
    s = store()
    s.pair("ABCD2345")
    assert s.authenticate(secret) is None


def test_a_wrong_code_is_refused():
    with pytest.raises(InvalidPairingCode):
        store().pair("WRONG123")


def test_too_many_wrong_codes_lock_pairing_for_a_while_even_for_the_right_code():
    clock = Clock()
    s = store(max_failures=3, lockout_seconds=60, clock=clock)
    for _ in range(3):
        with pytest.raises(InvalidPairingCode):
            s.pair("BAD00000")
    with pytest.raises(PairingLocked) as locked:
        s.pair("ABCD2345")
    assert 0 < locked.value.retry_after <= 60
    clock.now += 61
    assert s.pair("ABCD2345")


def test_a_right_code_resets_the_count_of_wrong_ones():
    s = store(max_failures=3)
    for _ in range(2):
        with pytest.raises(InvalidPairingCode):
            s.pair("BAD00000")
    s.pair("ABCD2345")
    for _ in range(2):
        with pytest.raises(InvalidPairingCode):
            s.pair("BAD00000")
    assert s.pair("ABCD2345")


def test_system_control_is_only_granted_when_the_agent_allows_it_and_the_page_asks():
    allowed = store(allow_system_control=True)
    assert allowed.pair("ABCD2345").scopes == {"basic"}
    assert allowed.pair("ABCD2345", system_control=True).can_control_system
    with pytest.raises(SystemControlNotAllowed):
        store(allow_system_control=False).pair("ABCD2345", system_control=True)


def test_revoking_ends_a_session_and_tells_the_owner():
    s = store(allow_system_control=True)
    ended = []
    s.on_revoke = ended.append
    session = s.pair("ABCD2345", system_control=True)
    assert s.has_system_session()
    assert s.revoke(session) is True and s.revoke(session) is False
    assert s.authenticate(session.token) is None and not s.has_system_session()
    assert ended == [session]


def test_the_oldest_session_is_dropped_when_there_are_too_many():
    s = store(max_sessions=2)
    ended = []
    s.on_revoke = ended.append
    first, second, third = (s.pair("ABCD2345") for _ in range(3))
    assert ended == [first] and s.authenticate(first.token) is None
    assert s.authenticate(second.token) and s.authenticate(third.token) and s.count == 2


# --- preview tickets -----------------------------------------------------------------------------------
def test_a_ticket_works_once_and_only_for_its_session():
    s = store()
    one, two = s.pair("ABCD2345"), s.pair("ABCD2345")
    ticket, seconds = s.issue_preview_ticket(one)
    assert seconds == s.ticket_seconds and len(ticket) >= 20
    assert s.redeem_preview_ticket(ticket) == one           # it belongs to the session that asked
    assert s.redeem_preview_ticket(ticket) is None          # and it is used up
    other, _ = s.issue_preview_ticket(two)
    assert s.redeem_preview_ticket(other) == two


def test_a_ticket_is_not_a_token_and_a_token_is_not_a_ticket():
    s = store()
    session = s.pair("ABCD2345")
    ticket, _ = s.issue_preview_ticket(session)
    assert s.authenticate(ticket) is None
    assert s.redeem_preview_ticket(session.token) is None
    assert s.redeem_preview_ticket(ticket) == session       # the failed tries did not burn it


@pytest.mark.parametrize("secret", [None, "", "nope", 5, "x" * 500])
def test_unknown_tickets_are_refused(secret):
    s = store()
    s.issue_preview_ticket(s.pair("ABCD2345"))
    assert s.redeem_preview_ticket(secret) is None


def test_a_ticket_expires():
    now = [100.0]
    s = SessionStore(code="ABCD2345", clock=lambda: now[0], ticket_seconds=30)
    session = s.pair("ABCD2345")
    ticket, _ = s.issue_preview_ticket(session)
    now[0] += 29.9
    assert s.redeem_preview_ticket(ticket) == session
    ticket, _ = s.issue_preview_ticket(session)
    now[0] += 30.0
    assert s.redeem_preview_ticket(ticket) is None


def test_revoking_or_evicting_a_session_kills_its_tickets():
    s = store(max_sessions=2)
    first, second = s.pair("ABCD2345"), s.pair("ABCD2345")
    t_first, _ = s.issue_preview_ticket(first)
    t_second, _ = s.issue_preview_ticket(second)
    s.pair("ABCD2345")                                      # a third session evicts the first
    assert len(s._tickets) == 1                             # the evicted session's tickets were dropped at once
    assert s.redeem_preview_ticket(t_first) is None
    s.revoke(second)
    assert s._tickets == {}                                 # and so were the revoked one's, unused
    assert s.redeem_preview_ticket(t_second) is None
    with pytest.raises(PairingError):
        s.issue_preview_ticket(second)                      # an ended session gets no new ticket
    assert not s.is_active(first.id) and not s.is_active(second.id)


def test_only_a_few_unused_tickets_are_kept_per_session():
    s = store()
    session = s.pair("ABCD2345")
    tickets = [s.issue_preview_ticket(session)[0] for _ in range(MAX_TICKETS_PER_SESSION + 3)]
    assert [s.redeem_preview_ticket(t) for t in tickets[:3]] == [None, None, None]     # the oldest were dropped
    assert all(s.redeem_preview_ticket(t) == session for t in tickets[3:])


def test_expired_tickets_are_cleaned_up_and_only_hashes_are_kept():
    now = [0.0]
    s = SessionStore(code="ABCD2345", clock=lambda: now[0], ticket_seconds=5)
    session = s.pair("ABCD2345")
    ticket, _ = s.issue_preview_ticket(session)
    assert ticket not in s._tickets and ticket not in repr(s._tickets)
    now[0] += 6
    s.issue_preview_ticket(session)
    assert len(s._tickets) == 1
