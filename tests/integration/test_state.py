"""What the page remembers between reruns."""
from types import SimpleNamespace

from clarum import storage, users
from clarum.interview import Session
from clarum.ui import state


class Remembered(dict):
    """Stands in for st.session_state."""

    __getattr__, __setattr__ = dict.__getitem__, dict.__setitem__


def test_a_workflow_left_open_during_an_update_is_loaded_again(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path)
    monkeypatch.setattr(state, "me", lambda: users.User(id="alex_karp", name="Alex Karp"))
    remembered = Remembered()
    monkeypatch.setattr(state, "st", SimpleNamespace(session_state=remembered))
    saved = Session(id="w1")
    saved.say("hello", "system")
    storage.save(saved)

    remembered["session"] = SimpleNamespace(id="w1", transcript=["hello"])  # made by the old code: no revision
    state.refresh()
    assert state.current().id == "w1" and state.current().revision == 1 and not remembered["outdated"]

    remembered["session"] = SimpleNamespace(id="never_saved", transcript=[])
    assert isinstance(state.current(), Session) and state.current().owner == "alex_karp"
