"""Files in data/: whole at every moment, whoever reads or writes at the same time."""
import json
import threading
import time

import pytest

from clarum import files
from clarum.ontology import store


def test_readers_and_writers_at_once_never_see_half_a_file(tmp_path):
    path, wrong, stop = tmp_path / "x.json", [], time.monotonic() + 1.0
    files.write(path, json.dumps(["0"] * 5000))

    def loop(step):
        while time.monotonic() < stop:
            try:
                step()
            except Exception as e:
                wrong.append(repr(e))
            time.sleep(0.001)

    def read():
        assert len(json.loads(files.read(path))) == 5000

    threads = [threading.Thread(target=loop, args=(read,)) for _ in range(2)]
    threads += [threading.Thread(target=loop, args=(lambda c=c: files.write(path, json.dumps([c] * 5000)),)) for c in "ab"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not wrong and [p.name for p in tmp_path.iterdir()] == ["x.json"]  # no temporary file is left


def test_a_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    files.write(path, "old")
    monkeypatch.setattr(files, "PATIENCE", 0.05)
    monkeypatch.setattr(type(path), "replace", lambda *a: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(PermissionError):
        files.write(path, "new")
    assert files.read(path) == "old" and len(list(tmp_path.iterdir())) == 1


def test_two_rulebooks_mapped_at_once_both_keep_their_assets(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ONTOLOGY_FILE", tmp_path / "ontology.json")

    def add(name):
        with store.changing() as o:
            time.sleep(0.02)
            o.entities[name] = store.Entity(id=name, name=name)

    threads = [threading.Thread(target=add, args=(f"asset{i}",)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(store.load().entities) == 5
