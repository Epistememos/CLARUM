"""A deployed version as a function for Palantir AIP: one Python file for a Foundry "Python functions" repository.

The file is the frozen module, unchanged, with one typed function added at the end. AIP agents and AIP Logic can call it
as a tool: the agent collects the facts and explains the answer, the rulebook decides. Nothing is sent from here; a
person puts the file in Foundry and publishes it (the README in the package says how).

Format: https://www.palantir.com/docs/foundry/functions/python-getting-started/
"""
from __future__ import annotations

import io
import json
import keyword
import re
import zipfile

from ..rulebook import compiler
from ..rulebook.ir import InputField, Workflow
from . import registry

_TYPES = {"integer": "int", "decimal": "Decimal", "boolean": "bool", "date": "date"}  # anything else is text


def _words(name: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", name.lower()) or ["workflow"]


def function_name(wf: Workflow) -> str:
    return "decide_" + "_".join(_words(wf.meta.name))[:60].strip("_")


def api_name(wf: Workflow) -> str:
    """lowerCamelCase, under 100 characters, no leading number: Foundry's rules."""
    return ("decide" + "".join(w.capitalize() for w in _words(wf.meta.name)))[:90]


def _argument(i: InputField) -> str:
    return i.id + "_" if keyword.iskeyword(i.id) else i.id


def _about(i: InputField) -> str:
    text = compiler._doc(i.description).rstrip(". ") or i.id
    if i.unit:
        text += f" ({compiler._doc(i.unit)})"
    if i.allowed_values:
        text += ". One of: " + ", ".join(compiler._doc(v) for v in i.allowed_values)
    return text + ("" if i.required else ". Leave empty if unknown")


def description(wf: Workflow) -> str:
    """What an agent has to know to use the function well."""
    return (f"Decides one case with the rulebook \"{compiler._doc(wf.meta.name)}\". {compiler._doc(wf.meta.purpose)} "
            "Always call this instead of deciding yourself, and never change its answer. Ask the user for any fact you do not "
            "have; do not guess it. Results: " + ", ".join(o.id for o in wf.outcomes) + ". ESCALATE means a person must decide; "
            "INVALID_INPUT means a value is missing or wrong. Give the reason with the result.").replace("  ", " ")


def source(workflow_id: str, version: int) -> str:
    """The frozen code followed by the function Foundry registers."""
    _, wf = registry.load_version(workflow_id, version)
    inputs = sorted(wf.inputs, key=lambda i: not i.required)  # Python wants those with a default last
    arguments = [f"    {_argument(i)}: " + (t if i.required else f"Optional[{t}] = None") + ","
                 for i in inputs for t in [_TYPES.get(i.type, "str")]]
    record = ", ".join(f"{i.id!r}: {_argument(i)}" for i in inputs)
    return "\n".join([
        registry.source(workflow_id, version).rstrip("\n"), "", "",
        "# ---- the function AIP calls ----------------------------------------------------",
        "import json",
        "from datetime import date",
        "from typing import Optional",
        "",
        "from functions.api import function",
        "", "",
        f'@function(api_name="{api_name(wf)}")',
        f"def {function_name(wf)}(", *arguments, ") -> str:",
        f'    """{description(wf).replace(chr(34), chr(39))}', "",
        *[f"    {_argument(i)}: {_about(i)}" for i in inputs],
        '    """',
        f"    _result = run({{{record}}})",
        f'    return json.dumps({{"outcome": _result["outcome"], "status": _result["status"], "reason": _result["reason"],',
        f'                       "values": _result["values"], "rulebook_version": {version}}}, ensure_ascii=False, default=str)',
        "",
    ])


def _examples(wf: Workflow) -> str:
    """One approved test per result, to try in Foundry before publishing."""
    seen, out = set(), []
    for t in wf.tests:
        if t.expected_outcome not in seen and not t.judgment_values:
            seen.add(t.expected_outcome)
            out.append(f"- `{t.expected_outcome}`: `{json.dumps(t.record, ensure_ascii=False)}`")
    return "\n".join(out)


def readme(workflow_id: str, version: int) -> str:
    _, wf = registry.load_version(workflow_id, version)
    judgments = ("\nThis rulebook has steps that need judgment (" + ", ".join(j.id for j in wf.judgments) + "): cases that reach "
                 "one come back as ESCALATE.\n") if wf.judgments else ""
    return f"""# {wf.meta.name}, version {version}, for Palantir AIP

`{function_name(wf)}.py` holds the whole rulebook as code. It calls no model and no other service.

## Put it in Foundry

1. Create a repository: New > Repository > Python functions.
2. Add `{function_name(wf)}.py` next to the example `my_function.py`.
3. Open the Functions helper, choose Live Preview, and try the cases below.
4. Commit, then Branches > Tags and releases > New tag > Tag and release.

## Give it to an agent

In AIP Chatbot Studio add a Function tool; in AIP Logic use Call function, or Execute function to run it without a model.
Choose the function's published version by number: otherwise the newest one is used as soon as it is published.
Use this as the tool's description:

> {description(wf)}
{judgments}
## Cases to try (approved by the expert)

{_examples(wf)}

## When the rulebook changes

Deploy the new version in CLARUM, download this package again, replace the file and tag a new release.
"""


def package(workflow_id: str, version: int) -> bytes:
    """The zip a person downloads."""
    _, wf = registry.load_version(workflow_id, version)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(function_name(wf) + ".py", source(workflow_id, version))
        z.writestr("README.md", readme(workflow_id, version))
    return out.getvalue()
