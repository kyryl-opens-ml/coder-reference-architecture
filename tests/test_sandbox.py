"""What ships inside a workspace: the egress allowlist and the ticket plans."""

import json
import pathlib

import pytest
from conftest import ROOT, load

PLANS = sorted((ROOT / "template/sandbox/plans").glob("*.json"))


@pytest.fixture(scope="module")
def boundary(tmp_path_factory):
    import os

    os.environ["EGRESS_LOG"] = str(tmp_path_factory.mktemp("egress") / "egress.log")
    return load("template/sandbox/egress-boundary.py", "egress_boundary")


@pytest.mark.parametrize("host", ["github.com", "api.github.com", "registry.npmjs.org", "files.pythonhosted.org"])
def test_hosts_on_the_allowlist_pass(boundary, host):
    assert boundary.allowed(host)


@pytest.mark.parametrize(
    "host", ["api.you.com", "api.anthropic.com", "api.openai.com", "evilgithub.com", "github.com.evil.example", "example.com"]
)
def test_everything_else_is_denied_the_provider_included(boundary, host):
    assert not boundary.allowed(host)


def test_there_are_plans():
    assert {p.stem for p in PLANS} == {"baseline", "features", "frontend", "whitelabel"}


@pytest.mark.parametrize("path", PLANS, ids=lambda p: p.stem)
def test_every_ticket_can_be_delivered_and_judged(path: pathlib.Path):
    tickets = json.loads(path.read_text())
    assert tickets, "a plan has at least one ticket"
    ids = [t["id"] for t in tickets]
    assert len(ids) == len(set(ids)), "ticket ids are unique within a plan"
    for ticket in tickets:
        for field in ("id", "title", "task", "check"):
            assert isinstance(ticket.get(field), str) and ticket[field].strip(), f"{path.name} {ticket.get('id')}: {field}"
