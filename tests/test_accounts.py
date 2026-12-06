"""Tests for accounts, invite links and permissions. Each runs against the in-memory store, and against Supabase
Postgres (a throwaway schema) when DATABASE_URL is set. Passwords are checked by FakeAuth, an in-memory stand-in for
Supabase Auth, so these tests never create real accounts.

Run from the "Duty Scheduling App" folder:  python -m pytest -q
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from accounts import AccountService, AuthError, FakeAuth  # noqa: E402
from accounts.service import hash_token  # noqa: E402
from tests.test_store import store  # noqa: E402,F401  (the same store fixture: memory, then Postgres)

GC, SHEEHAN = "east-good-counsel", "east-sheehan"
PW = "correct-horse-1"


@pytest.fixture
def svc(store):  # noqa: F811
    s = AccountService(store, FakeAuth())
    store.roster(store.team(GC))                                   # demo roster: Ana ... Finn
    return s


def make_grd(svc, teams=(GC,), email="grd@example.com"):
    uid = svc.auth.create_user(email, PW)
    assert svc.store.create_grd_account(uid, email, list(teams))
    return svc.identity(uid)


def test_ra_joins_with_the_staff_link_and_signs_in(svc):
    grd = make_grd(svc)
    token = svc.create_staff_invite(grd, GC)
    link = svc.read_link(token)
    assert link["kind"] == "staff" and "Ana" in link["open_names"]
    ana = svc.join_staff(token, "Ana", " Ana@Example.com ", PW, PW)
    assert (ana.role, ana.ra_team, ana.ra_name, ana.email) == ("ra", GC, "Ana", "ana@example.com")
    assert "Ana" not in svc.read_link(token)["open_names"]
    assert svc.sign_in("ana@example.com", PW).ra_name == "Ana"
    with pytest.raises(AuthError):
        svc.sign_in("ana@example.com", "wrong-password")


def test_a_name_can_be_claimed_only_once(svc):
    grd = make_grd(svc)
    token = svc.create_staff_invite(grd, GC)
    svc.join_staff(token, "Ana", "ana@example.com", PW, PW)
    with pytest.raises(AuthError):
        svc.join_staff(token, "Ana", "someone@example.com", PW, PW)
    assert svc.auth.find_user_id("someone@example.com") is None    # no account left behind
    with pytest.raises(AuthError):
        svc.join_staff(token, "Brooke", "ana@example.com", PW, PW)  # email already used


def test_store_refuses_a_second_claim_even_if_the_check_is_skipped(svc):
    """The database step itself is the guard, for two people pressing Join at the same moment."""
    uid1, uid2 = svc.auth.create_user("a@example.com", PW), svc.auth.create_user("b@example.com", PW)
    assert svc.store.create_ra_account(uid1, "a@example.com", GC, "Ana")
    assert not svc.store.create_ra_account(uid2, "b@example.com", GC, "Ana")
    assert svc.store.get_account(uid2) is None                       # nothing half-saved


def test_bad_join_input_is_rejected(svc):
    grd = make_grd(svc)
    token = svc.create_staff_invite(grd, GC)
    for args in [("Ana", "not-an-email", PW, PW), ("Ana", "a@example.com", "short", "short"),
                 ("Ana", "a@example.com", PW, PW + "x"), ("Zed", "a@example.com", PW, PW)]:
        with pytest.raises(AuthError):
            svc.join_staff(token, *args)
    assert svc.auth.users == {grd.user_id: svc.auth.users[grd.user_id]}   # only the GRD's account exists


def test_replacing_or_turning_off_the_link_stops_the_old_one(svc):
    grd = make_grd(svc)
    old = svc.create_staff_invite(grd, GC)
    new = svc.create_staff_invite(grd, GC)
    assert svc.read_link(old) is None and svc.read_link(new) is not None
    assert svc.turn_off_staff_invite(grd, GC) == 1
    assert svc.read_link(new) is None and svc.staff_invite(grd, GC) is None
    with pytest.raises(AuthError):
        svc.join_staff(new, "Ana", "ana@example.com", PW, PW)
    assert svc.read_link("made-up-token") is None


def test_expired_links_do_not_work(svc):
    token = "expired-token-for-test"
    svc.store.add_invite("staff", hash_token(token), datetime.now(timezone.utc) - timedelta(seconds=1), team_id=GC)
    assert svc.read_link(token) is None


def test_grds_reach_only_their_own_staffs(svc):
    grd = make_grd(svc, teams=(GC,))
    with pytest.raises(PermissionError):
        svc.create_staff_invite(grd, SHEEHAN)
    with pytest.raises(PermissionError):
        svc.roster_detail(grd, SHEEHAN)
    token = svc.create_staff_invite(grd, GC)
    ana = svc.join_staff(token, "Ana", "ana@example.com", PW, PW)
    with pytest.raises(PermissionError):
        svc.roster_detail(ana, GC)                                   # an RA is not a GRD


def test_grd_invite_is_single_use(svc):
    token = svc.create_grd_invite([GC, SHEEHAN])
    grd = svc.join_grd(token, "new.grd@example.com", PW, PW)
    assert grd.role == "grd" and set(grd.team_ids) == {GC, SHEEHAN}
    with pytest.raises(AuthError):
        svc.join_grd(token, "second@example.com", PW, PW)
    assert svc.auth.find_user_id("second@example.com") is None
    with pytest.raises(AuthError):
        svc.join_staff(token, "Ana", "x@example.com", PW, PW)       # a GRD link is not a staff link


def test_reset_link_sets_a_new_password_once(svc):
    grd = make_grd(svc)
    svc.join_staff(svc.create_staff_invite(grd, GC), "Ana", "ana@example.com", PW, PW)
    token = svc.create_reset_link(grd, GC, "Ana")
    assert svc.reset_password(token, "brand-new-pass", "brand-new-pass").ra_name == "Ana"
    assert svc.sign_in("ana@example.com", "brand-new-pass").ra_name == "Ana"
    with pytest.raises(AuthError):
        svc.sign_in("ana@example.com", PW)
    with pytest.raises(AuthError):
        svc.reset_password(token, "another-pass-1", "another-pass-1")   # used up
    with pytest.raises(AuthError):
        svc.create_reset_link(grd, GC, "Brooke")                     # no account yet


def test_removing_a_claim_frees_the_name_and_ends_sign_in(svc):
    grd = make_grd(svc)
    token = svc.create_staff_invite(grd, GC)
    svc.join_staff(token, "Ana", "ana@example.com", PW, PW)
    svc.remove_claim(grd, GC, "Ana")
    with pytest.raises(AuthError):
        svc.sign_in("ana@example.com", PW)
    assert "Ana" in svc.read_link(token)["open_names"]
    assert svc.join_staff(token, "Ana", "ana2@example.com", PW, PW).ra_name == "Ana"


def test_removing_an_ra_from_the_roster(svc):
    grd = make_grd(svc)
    token = svc.create_staff_invite(grd, GC)
    svc.join_staff(token, "Brooke", "brooke@example.com", PW, PW)
    svc.remove_ra(grd, GC, "Brooke")
    assert "Brooke" not in svc.store.roster(svc.store.team(GC))
    assert "Brooke" not in svc.read_link(token)["open_names"]
    with pytest.raises(AuthError):
        svc.sign_in("brooke@example.com", PW)
    assert svc.add_ra(grd, GC, "  Brooke ") == "Brooke"               # brought back, unclaimed
    assert "Brooke" in svc.read_link(token)["open_names"]
    svc.add_ra(grd, GC, "Gia")
    assert svc.store.roster(svc.store.team(GC))[-1] == "Gia"


def test_repeated_wrong_passwords_lock_the_email_for_a_while(svc):
    make_grd(svc)
    for _ in range(5):
        with pytest.raises(AuthError):
            svc.sign_in("grd@example.com", "wrong-password")
    with pytest.raises(AuthError, match="Too many"):
        svc.sign_in("grd@example.com", PW)                           # even the right password waits
