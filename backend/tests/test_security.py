import pytest

from security import (InvalidPairingCode, PairingLocked, SessionStore, SystemControlNotAllowed,
                      normalize_code)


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


def test_sessions_have_different_secrets_and_the_preview_key_is_not_the_token():
    s = store()
    one, two = s.pair("ABCD2345"), s.pair("ABCD2345")
    assert one.token != two.token and one.token != one.preview_key
    assert s.authenticate(one.preview_key) is None          # the preview key cannot be used as a token
    assert s.authenticate_preview(one.preview_key) == one
    assert s.authenticate_preview(one.token) is None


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
