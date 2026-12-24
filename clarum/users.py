"""Who uses CLARUM on this computer: a name, what they know best, and an optional password.

Meant to tell colleagues apart, not to keep attackers out: anyone who can read data/ can read everything.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading

from pydantic import BaseModel, Field

from .config import DATA_DIR

USERS_FILE = DATA_DIR / "users.json"
_LOCK = threading.Lock()


class User(BaseModel):
    id: str  # from the name, readable: it is what the rulebook records ("peter_thiel")
    name: str
    area: str = ""  # what this expert knows best, shown to colleagues and to the interviewer
    password: str = ""  # salted hash; empty: no password asked
    tokens: list[str] = Field(default_factory=list)  # browsers that stay signed in


class _Users(BaseModel):
    users: list[User] = Field(default_factory=list)


def everyone() -> list[User]:
    if not USERS_FILE.exists():
        return []
    return _Users.model_validate_json(USERS_FILE.read_text(encoding="utf-8")).users


def _save(users: list[User]) -> None:
    USERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = USERS_FILE.with_suffix(".json.tmp")
    tmp.write_text(_Users(users=users).model_dump_json(indent=1), encoding="utf-8")
    tmp.replace(USERS_FILE)


def find(user_id: str) -> User | None:
    return next((u for u in everyone() if u.id == user_id), None)


def _hash(password: str, salt: str) -> str:
    return salt + "$" + hashlib.scrypt(password.encode(), salt=salt.encode(), n=2**14, r=8, p=1).hex()


def create(name: str, area: str = "", password: str = "") -> User:
    """ValueError when the name is empty or taken."""
    name = " ".join(name.split())
    user_id = re.sub(r"[^\w]+", "_", name.lower()).strip("_")
    if not user_id:
        raise ValueError("a name is needed")
    with _LOCK:
        users = everyone()
        if any(u.id == user_id for u in users):
            raise ValueError(f"there is already an account named {name}")
        user = User(id=user_id, name=name, area=area.strip(), password=_hash(password, secrets.token_hex(8)) if password else "")
        _save([*users, user])
    return user


def sign_in(user_id: str, password: str = "") -> str | None:
    """A token the browser keeps, or None when the password is wrong."""
    with _LOCK:
        users = everyone()
        user = next((u for u in users if u.id == user_id), None)
        if user is None:
            return None
        if user.password and not hmac.compare_digest(user.password, _hash(password, user.password.split("$")[0])):
            return None
        token = secrets.token_urlsafe(24)
        user.tokens = [*user.tokens[-9:], token]  # the ten latest browsers
        _save(users)
    return token


def by_token(token: str) -> User | None:
    return next((u for u in everyone() if token in u.tokens), None) if token else None


def sign_out(token: str) -> None:
    with _LOCK:
        users = everyone()
        for u in users:
            u.tokens = [t for t in u.tokens if t != token]
        _save(users)
