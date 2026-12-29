"""The layers of clarum/: a package imports only what is listed for it, so no import has to be hidden to avoid a cycle."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "clarum"
MAY_IMPORT = {
    "config": set(),
    "files": set(),
    "users": {"config", "files"},
    "rulebook": set(),  # no model call, no file: the rest is built on it
    "llm": {"config", "rulebook"},
    "lookups": {"rulebook"},  # the only layer that reads public web services
    "deployment": {"config", "files", "rulebook", "lookups"},  # what runs in production never reaches a model
    "actions": {"config", "files", "rulebook", "lookups", "deployment"},
    "interview": {"config", "rulebook", "llm"},
    "call": {"config", "files", "interview", "llm"},
    "storage": {"config", "files", "interview"},
    "ontology": {"config", "files", "rulebook", "llm", "interview"},
    "export": {"config", "rulebook", "interview", "ontology", "storage"},
    "lifecycle": {"call", "interview", "deployment", "ontology", "storage"},
    "ui": {"call", "config", "rulebook", "llm", "interview", "deployment", "actions", "ontology", "export", "storage", "lifecycle",
           "lookups", "users"},
}


def imported_layers(path):
    package = ("clarum",) + path.relative_to(ROOT).parts[:-1]
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.level:
            target = package[: len(package) - node.level + 1] + tuple((node.module or "").split(".") if node.module else ())
            for name in [target] if len(target) > 1 else [target + (a.name,) for a in node.names]:
                yield name[1]


def test_every_import_goes_down_a_layer():
    wrong = []
    for path in ROOT.rglob("*.py"):
        layer = path.relative_to(ROOT).parts[0].removesuffix(".py")
        if layer == "__init__":
            continue
        wrong += [f"{path.relative_to(ROOT)} imports {x}" for x in imported_layers(path) if x not in MAY_IMPORT[layer] | {layer}]
    assert not wrong, wrong


def test_no_import_of_our_own_is_hidden_in_a_function():
    hidden = [f"{path.relative_to(ROOT)}:{node.lineno}" for path in ROOT.rglob("*.py")
              for fn in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(fn, ast.FunctionDef)
              for node in ast.walk(fn) if isinstance(node, ast.ImportFrom) and node.level]
    assert not hidden, hidden


def test_only_phases_py_changes_the_phase():
    def targets(node):
        for t in node.targets if isinstance(node, ast.Assign) else []:
            yield from t.elts if isinstance(t, ast.Tuple) else [t]

    where = {path.name for path in ROOT.rglob("*.py") for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             for t in targets(node) if isinstance(t, ast.Attribute) and t.attr == "phase"}
    assert where == {"phases.py"}
