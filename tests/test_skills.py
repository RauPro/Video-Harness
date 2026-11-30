import json
import re
import shlex
from pathlib import Path

import pytest
from typer.core import TyperGroup, TyperOption
from typer.main import get_command

from vh.cli import app
from vh.paths import REPO_ROOT
from vh.sfx import LIBRARY
from vh.styles import list_styles, load_theme

SKILLS = REPO_ROOT / ".agents" / "skills"
FILES = sorted(SKILLS.glob("*/SKILL.md"))
NAMES = {path.parent.name for path in FILES}
SCHEMA = json.loads((REPO_ROOT / "schemas" / "timeline.schema.json").read_text())
DEFS = SCHEMA["$defs"]
OVERLAYS = {
    DEFS[overlay["$ref"].split("/")[-1]]["properties"]["type"]["const"]
    for overlay in SCHEMA["properties"]["overlays"]["items"]["oneOf"]
}


def _check_cli(example: str) -> None:
    tokens = shlex.split(example.rstrip(":;,"), comments=True)
    assert tokens[0] == "vh"
    command = get_command(app)
    for token in tokens[1:]:
        if not isinstance(command, TyperGroup):
            break
        assert token in command.commands, example
        command = command.commands[token]
    options = {
        flag for param in command.params if isinstance(param, TyperOption) for flag in param.opts + param.secondary_opts
    }
    for flag in (token.split("=")[0] for token in tokens if token.startswith("--")):
        assert flag in options, example


def _assert_vocabulary(doc: str) -> None:
    for field, values in {
        "fit": DEFS["VideoClip"]["properties"]["fit"]["enum"],
        "grade": DEFS["VideoClip"]["properties"]["grade"]["enum"],
        "style": list_styles(),
        "sfx": LIBRARY,
    }.items():
        for value in re.findall(rf'"{field}":\s*"([^"]+)"', doc):
            assert value in values, (field, value)
    transitions = set(DEFS["Transition"]["properties"]["type"]["enum"])
    for value in re.findall(r'"transitionIn":\s*\{\s*"type":\s*"([^"]+)"', doc):
        assert value in transitions
    for value in re.findall(r'"type":\s*"([^"]+)"', doc):
        assert value in OVERLAYS | transitions
    timeline_fields = {field for schema in [SCHEMA, *DEFS.values()] for field in schema.get("properties", {})}
    pacing_fields = {field for style in list_styles() for field in load_theme(style)["pacing"]}
    for value in re.findall(r"`([a-z]+[A-Z][A-Za-z]+)`", doc):
        assert value in OVERLAYS | timeline_fields | pacing_fields
    if "## Overlays (" in doc:
        table = doc.split("## Overlays (", 1)[1].split("`start` can be", 1)[0]
        for value in re.findall(r"^\| `([A-Za-z]+)` \|", table, re.M):
            assert value in OVERLAYS
        assert set(re.findall(r"^\| `([A-Za-z]+)` \|", table, re.M)) == OVERLAYS
    for key, values in {
        "fit": DEFS["VideoClip"]["properties"]["fit"]["enum"],
        "grade": DEFS["VideoClip"]["properties"]["grade"]["enum"],
        "transitionIn.type": transitions,
    }.items():
        for line in doc.splitlines():
            if line.startswith(f"- `{key}`:"):
                names = re.findall(r"`([a-z|]+)`", line.split(":", 1)[1].split(". ", 1)[0])
                assert names and all(name in values for group in names for name in group.split("|"))
    for name in re.findall(r"`([a-z]+)` SFX|with `([a-z]+)` for a real reveal|Use `([a-z]+)` for a reversal", doc):
        assert next(filter(None, name)) in LIBRARY
    for names in re.findall(r"`vh sfx`:\s*([\w,\s]+)\)", doc):
        assert set(re.findall(r"[a-z]+", names)) <= LIBRARY.keys()
    if "# Creator styles" in doc:
        names = re.findall(r"^## ([a-z][a-z-]+)(?: \(default\))?$", doc, re.M)
        assert set(names) == set(list_styles())


@pytest.mark.parametrize("path", FILES, ids=[path.parent.name for path in FILES])
def test_skill_contract(path: Path):
    doc = path.read_text(encoding="utf-8")
    # Skills use a simple YAML mapping: two unquoted, single-line scalars.
    match = re.fullmatch(r"---\nname: ([a-z][a-z0-9-]+)\ndescription: ([^\n]+)\n---\n+(.+)", doc, re.S)
    assert match and match[1] == path.parent.name
    assert not re.search(r'^[-?:#\[\]{}&*!|>\x27"%@\x60]|:\s|\s#', match[2])
    body = match[3]
    for label, target in re.findall(r"\[([^\]]+)\]\(([^)\s]+/SKILL\.md)\)", body):
        assert label in NAMES
        assert (path.parent / target).resolve() == SKILLS / label / "SKILL.md"
    assert not (NAMES & set(re.findall(r"`([\w-]+)`", body)))

    body = re.sub(r"\\\n\s*", " ", body)
    lines = re.findall(r"^`{0,1}(vh [^`\n]+)", body, re.M)
    inline = re.findall(r"`(vh [^`\n]+)`", body)
    for example in set(lines + inline):
        for command in example.split(" && "):
            _check_cli(command)
    for fragment in re.findall(r"`(--[^\n`]+)`", body):
        assert any(all(flag in command for flag in re.findall(r"--[\w-]+", fragment)) for command in lines + inline)
    _assert_vocabulary(body)


def test_agents_tables_list_every_skill():
    agents = (REPO_ROOT / "AGENTS.md").read_text()
    listed = set(re.findall(r"^\| `([\w-]+)` \|", agents, re.M))
    assert listed == NAMES
    assert (REPO_ROOT / ".claude" / "skills").resolve() == SKILLS
