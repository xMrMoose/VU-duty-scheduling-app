"""Accounts, invite links and who may see what (product_definition.md, "Accounts and invite links").

- An RA joins once through the staff's invite link: picks an unclaimed roster name, enters an email and password.
  The account is created already confirmed, so no email is sent. Each name can be claimed once.
- A GRD joins through a single-use GRD invite link that the admin creates (db/admin.py).
- A GRD can make a one-time password reset link for an RA (24 hours).
- Links are long random tokens. Only a SHA-256 hash is stored, so a link is shown once, when it is made.

Every check of who may do what is here, on the server. Hiding a button in the page is never the only protection.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .auth import AuthError

STAFF_INVITE_DAYS = 14
GRD_INVITE_DAYS = 14
RESET_HOURS = 24
MIN_PASSWORD = 8
MAX_FAILED_SIGN_INS = 5          # per email, within the lockout window
LOCKOUT_SECONDS = 10 * 60
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True)
class Identity:
    user_id: str
    email: str
    role: str                                         # admin, grd or ra
    team_ids: tuple[str, ...] = field(default=())     # staffs a GRD runs (all staffs for an admin)
    ra_team: str | None = None                         # an RA's staff and roster name
    ra_name: str | None = None

    @property
    def is_grd(self) -> bool:
        return self.role in ("grd", "admin")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL.match(email):
        raise AuthError("Enter a valid email address.")
    return email


def check_password(password: str, confirm: str | None = None) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"Use a password of at least {MIN_PASSWORD} characters.")
    if confirm is not None and password != confirm:
        raise AuthError("The two passwords don't match.")


class AccountService:
    def __init__(self, store, auth):
        self.store = store
        self.auth = auth
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    # ---- sign-in -----------------------------------------------------------------------------------------------
    def _locked_out(self, email: str) -> bool:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._failures.get(email, []) if now - t < LOCKOUT_SECONDS]
            self._failures[email] = recent
            return len(recent) >= MAX_FAILED_SIGN_INS

    def _record_failure(self, email: str) -> None:
        with self._lock:
            self._failures.setdefault(email, []).append(time.monotonic())

    def identity(self, user_id: str) -> Identity | None:
        """Who this account is now, or None if it may not sign in (no account, or its roster name was removed)."""
        acct = self.store.get_account(user_id)
        if acct is None:
            return None
        if acct["role"] == "admin":
            return Identity(user_id, acct["email"], "admin", tuple(t["id"] for t in self.store.teams()))
        if acct["role"] == "grd":
            return Identity(user_id, acct["email"], "grd", tuple(self.store.grd_teams(user_id)))
        claim = self.store.ra_claim(user_id)
        if claim is None:
            return None
        return Identity(user_id, acct["email"], "ra", ra_team=claim[0], ra_name=claim[1])

    def sign_in(self, email: str, password: str) -> Identity:
        email = clean_email(email)
        if self._locked_out(email):
            raise AuthError("Too many wrong passwords. Wait 10 minutes and try again.")
        user_id = self.auth.sign_in(email, password or "")
        ident = self.identity(user_id) if user_id else None
        if ident is None:
            self._record_failure(email)
            raise AuthError("That email and password don't match an account.")
        with self._lock:
            self._failures.pop(email, None)
        return ident

    # ---- links -------------------------------------------------------------------------------------------------
    def read_link(self, token: str) -> dict | None:
        """The link's details if it can still be used, otherwise None."""
        if not token or len(token) > 200:
            return None
        inv = self.store.find_invite(hash_token(token))
        now = datetime.now(timezone.utc)
        if inv is None or inv["revoked_at"] is not None or inv["expires_at"] <= now:
            return None
        if inv["kind"] in ("grd", "reset") and inv["used_at"] is not None:
            return None
        if inv["kind"] == "staff":
            inv["team"] = self.store.team(inv["team_id"])
            inv["open_names"] = [r["name"] for r in self.store.roster_detail(inv["team_id"])
                                 if r["active"] and r["user_id"] is None]
        return inv

    def join_staff(self, token: str, name: str, email: str, password: str, confirm: str) -> Identity:
        """An RA claims a roster name through the staff's invite link."""
        inv = self.read_link(token)
        if inv is None or inv["kind"] != "staff":
            raise AuthError("This invite link has expired or was turned off. Ask your GRD for a new one.")
        if name not in inv["open_names"]:
            raise AuthError("That name has already been claimed. If it's yours, tell your GRD.")
        email = clean_email(email)
        check_password(password, confirm)
        if self.store.account_by_email(email):
            raise AuthError("That email already has an account. Sign in instead.")
        user_id = self.auth.create_user(email, password)
        try:
            ok = self.store.create_ra_account(user_id, email, inv["team_id"], name)
        except Exception:
            self.auth.delete_user(user_id)
            raise
        if not ok:                                   # someone claimed the name a moment ago
            self.auth.delete_user(user_id)
            raise AuthError("That name was just claimed by someone else. If it's yours, tell your GRD.")
        return self.identity(user_id)

    def join_grd(self, token: str, email: str, password: str, confirm: str) -> Identity:
        """A GRD creates their account through a single-use GRD invite link."""
        inv = self.read_link(token)
        if inv is None or inv["kind"] != "grd":
            raise AuthError("This GRD invite link has expired or was already used.")
        email = clean_email(email)
        check_password(password, confirm)
        if self.store.account_by_email(email):
            raise AuthError("That email already has an account. Sign in instead.")
        user_id = self.auth.create_user(email, password)
        try:
            ok = self.store.create_grd_account(user_id, email, inv["team_ids"], invite_id=inv["id"])
        except Exception:
            self.auth.delete_user(user_id)
            raise
        if not ok:
            self.auth.delete_user(user_id)
            raise AuthError("This GRD invite link was already used.")
        return self.identity(user_id)

    def reset_password(self, token: str, password: str, confirm: str) -> Identity:
        inv = self.read_link(token)
        if inv is None or inv["kind"] != "reset":
            raise AuthError("This reset link has expired or was already used. Ask your GRD for a new one.")
        check_password(password, confirm)
        if not self.store.use_invite(inv["id"]):
            raise AuthError("This reset link has expired or was already used. Ask your GRD for a new one.")
        self.auth.set_password(inv["user_id"], password)
        ident = self.identity(inv["user_id"])
        if ident is None:
            raise AuthError("This account can no longer sign in. Ask your GRD.")
        return ident

    # ---- GRD: team setup ---------------------------------------------------------------------------------------
    def _require_team(self, who: Identity, team_id: str) -> None:
        if not who.is_grd or team_id not in who.team_ids:
            raise PermissionError("You don't run this staff.")

    def roster_detail(self, who: Identity, team_id: str) -> list[dict]:
        self._require_team(who, team_id)
        return self.store.roster_detail(team_id)

    def add_ra(self, who: Identity, team_id: str, name: str) -> str:
        self._require_team(who, team_id)
        name = re.sub(r"\s+", " ", (name or "").strip())
        if not name or len(name) > 60:
            raise AuthError("Enter a name of 1 to 60 characters.")
        self.store.add_ra(team_id, name)
        return name

    def remove_ra(self, who: Identity, team_id: str, name: str) -> None:
        """Take a name off the roster and remove its account, if any."""
        self._require_team(who, team_id)
        row = self._roster_row(team_id, name)
        if row["user_id"]:
            self._delete_account(row["user_id"])
        self.store.deactivate_ra(team_id, name)

    def remove_claim(self, who: Identity, team_id: str, name: str) -> None:
        """Remove the account that claimed a name, which frees the name again."""
        self._require_team(who, team_id)
        row = self._roster_row(team_id, name)
        if not row["user_id"]:
            raise AuthError(f"{name} hasn't been claimed.")
        self._delete_account(row["user_id"])

    def _delete_account(self, user_id: str) -> None:
        self.auth.delete_user(user_id)               # first, so a failure leaves the account working as it was
        self.store.delete_account(user_id)

    def _roster_row(self, team_id: str, name: str) -> dict:
        for row in self.store.roster_detail(team_id):
            if row["name"] == name:
                return row
        raise AuthError(f"{name} isn't on this roster.")

    def staff_invite(self, who: Identity, team_id: str) -> dict | None:
        self._require_team(who, team_id)
        return self.store.active_staff_invite(team_id)

    def create_staff_invite(self, who: Identity, team_id: str) -> str:
        """Make a new invite link for the staff, turning off the old one. Returns the token (shown once)."""
        self._require_team(who, team_id)
        token = new_token()
        self.store.add_invite("staff", hash_token(token), datetime.now(timezone.utc) + timedelta(days=STAFF_INVITE_DAYS),
                              team_id=team_id, created_by=who.user_id, replace=True)
        return token

    def turn_off_staff_invite(self, who: Identity, team_id: str) -> int:
        self._require_team(who, team_id)
        return self.store.revoke_invites("staff", team_id=team_id)

    def create_reset_link(self, who: Identity, team_id: str, name: str) -> str:
        """A one-time link that lets this RA set a new password (24 hours). Returns the token (shown once)."""
        self._require_team(who, team_id)
        row = self._roster_row(team_id, name)
        if not row["user_id"] or not row["active"]:
            raise AuthError(f"{name} has no account yet.")
        token = new_token()
        self.store.add_invite("reset", hash_token(token), datetime.now(timezone.utc) + timedelta(hours=RESET_HOURS),
                              user_id=row["user_id"], created_by=who.user_id, replace=True)
        return token

    # ---- admin (db/admin.py) -----------------------------------------------------------------------------------
    def create_grd_invite(self, team_ids: list[str]) -> str:
        known = {t["id"] for t in self.store.teams()}
        unknown = [t for t in team_ids if t not in known]
        if not team_ids or unknown:
            raise ValueError(f"unknown staff ids: {unknown}")
        token = new_token()
        self.store.add_invite("grd", hash_token(token), datetime.now(timezone.utc) + timedelta(days=GRD_INVITE_DAYS),
                              team_ids=list(team_ids))
        return token
