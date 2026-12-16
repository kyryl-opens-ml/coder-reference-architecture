"""The per-person limits the template enforces on every workspace start, and
what it does when the gateway does not answer as hoped."""

import json

import gateway_key
import pytest


class FakeGateway:
    """Answers the admin calls gateway_key makes the way the gateway does, and remembers them."""

    def __init__(self, user=None, keys=(), fail=None):
        self.user = user  # None: the gateway has never seen this owner
        self.keys = [{"key_alias": k, "created_at": f"2026-01-01T00:00:{i:02d}Z"} for i, k in enumerate(keys)]
        self.fail = fail or {}  # path -> (status, text), instead of the usual answer
        self.calls = []

    def __call__(self, path, body=None):
        path = path.split("?")[0]
        self.calls.append((path, body))
        if path in self.fail:
            return self.fail[path]
        if path == "/user/info":
            if self.user is None:
                return 404, json.dumps({"error": "not found"})
            return 200, json.dumps({"user_info": self.user, "keys": self.keys})
        if path == "/user/new":
            self.user = {"max_budget": body["max_budget"], "metadata": {}}
        if path == "/key/generate":
            if any(k["key_alias"] == body["key_alias"] for k in self.keys):
                return 400, "Key with alias '%s' already exists." % body["key_alias"]
            self.keys.append({"key_alias": body["key_alias"], "created_at": "2026-01-02T00:00:%02dZ" % len(self.keys)})
        if path == "/key/delete":
            before = len(self.keys)
            self.keys = [k for k in self.keys if k["key_alias"] not in body["key_aliases"]]
            if len(self.keys) == before:
                return 404, "{'error': 'No keys found'}"
        return 200, "{}"

    def paths(self):
        return [path for path, _ in self.calls]

    def aliases(self):
        return [k["key_alias"] for k in self.keys]


@pytest.fixture
def gateway(monkeypatch):
    def install(**kwargs):
        fake = FakeGateway(**kwargs)
        monkeypatch.setattr(gateway_key, "call", fake)
        return fake

    monkeypatch.delenv("OWNER_MAX_WORKSPACES", raising=False)
    for name, value in {
        "OWNER": "ava",
        "KEY_ALIAS": "ws-ava-new-9",
        "GATEWAY_KEY": "sk-test",
        "MODELS": "small,large",
        "DAILY_BUDGET": "5",
        "OWNER_DAILY_CAP": "100",
    }.items():
        monkeypatch.setenv(name, value)
    return install


def test_a_new_owner_gets_the_templates_cap(gateway):
    fake = gateway(user=None)
    gateway_key.ensure_owner("ava", "ws-ava-one-1", 100)
    assert fake.paths()[:2] == ["/user/info", "/user/new"]
    assert fake.calls[1][1]["max_budget"] == 100
    assert fake.calls[1][1]["budget_duration"] == "1d"


def test_a_new_owner_is_under_the_deployments_limit_too(gateway, monkeypatch):
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "0")
    gateway(user=None)
    with pytest.raises(SystemExit) as stop:
        gateway_key.ensure_owner("ava", "ws-ava-one-1", 100)
    assert "allows 0 per person" in str(stop.value)


def test_a_known_owner_follows_the_templates_cap(gateway):
    fake = gateway(user={"max_budget": 100, "metadata": {}})
    gateway_key.ensure_owner("ava", "ws-ava-one-1", 60)
    assert ("/user/update", {"user_id": "ava", "max_budget": 60}) in fake.calls


def test_a_cap_an_operator_set_is_kept(gateway):
    fake = gateway(user={"max_budget": 5, "metadata": {"cap_source": "operator"}})
    gateway_key.ensure_owner("guest", "ws-guest-one-1", 100)
    assert "/user/update" not in fake.paths()


def test_the_deployments_workspace_limit_stops_one_too_many(gateway, monkeypatch):
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "2")
    gateway(user={"metadata": {}}, keys=["ws-ava-a-1", "ws-ava-b-2"])
    with pytest.raises(SystemExit) as stop:
        gateway_key.ensure_owner("ava", "ws-ava-c-3", 100)
    assert "allows 2 per person" in str(stop.value)


def test_restarting_a_workspace_does_not_count_it_twice(gateway, monkeypatch):
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "2")
    gateway(user={"metadata": {}}, keys=["ws-ava-a-1", "ws-ava-b-2"])
    assert gateway_key.ensure_owner("ava", "ws-ava-b-2", 100) == 2  # no exit


def test_a_persons_own_limit_wins_over_the_deployments(gateway, monkeypatch):
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "5")
    gateway(user={"metadata": {"cap_source": "operator", "max_workspaces": 1}}, keys=["ws-guest-a-1"])
    with pytest.raises(SystemExit):
        gateway_key.ensure_owner("guest", "ws-guest-b-2", 100)


def test_keys_that_are_not_workspaces_do_not_count(gateway, monkeypatch):
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "1")
    gateway(user={"metadata": {}}, keys=["e2e-probe-1", None])
    gateway_key.ensure_owner("ava", "ws-ava-a-1", 100)  # no exit


@pytest.mark.parametrize(
    ("metadata", "default", "expected"),
    [
        ({}, None, None),
        ({}, "", None),
        ({}, "3", 3),
        ({}, "2.0", 2),
        ({"max_workspaces": 1}, "3", 1),
        ({"max_workspaces": 0}, "3", 0),
        ({}, "-2", 0),
    ],
)
def test_workspace_limit(metadata, default, expected):
    assert gateway_key.workspace_limit(metadata, default) == expected


@pytest.mark.parametrize(
    ("metadata", "default"),
    [({}, "two"), ({}, "2.5"), ({}, "inf"), ({}, "nan"), ({"max_workspaces": "x"}, "3"), ({"max_workspaces": [1]}, None)],
)
def test_a_limit_that_cannot_be_read_stops_the_start(metadata, default):
    with pytest.raises(SystemExit) as stop:
        gateway_key.workspace_limit(metadata, default)
    assert "not a whole number" in str(stop.value)


def test_a_start_makes_the_key_with_the_allowlist_and_the_budget(gateway, capsys):
    fake = gateway(user={"metadata": {}})
    gateway_key.ensure()
    made = dict(fake.calls)["/key/generate"]
    assert (made["key_alias"], made["user_id"], made["models"], made["max_budget"]) == ("ws-ava-new-9", "ava", ["small", "large"], 5.0)
    assert "ws-ava-new-9" in capsys.readouterr().out


def test_no_key_is_made_without_an_allowlist(gateway, monkeypatch):
    """The gateway reads an empty model list as every model."""
    monkeypatch.setenv("MODELS", " , ")
    fake = gateway(user={"metadata": {}})
    with pytest.raises(SystemExit):
        gateway_key.ensure()
    assert "/key/generate" not in fake.paths()


def test_a_gateway_error_stops_the_start(gateway):
    gateway(user={"metadata": {}}, fail={"/key/generate": (500, "boom")})
    with pytest.raises(SystemExit) as stop:
        gateway_key.ensure()
    assert "HTTP 500" in str(stop.value)


def test_a_restart_updates_the_key_and_keeps_it(gateway):
    fake = gateway(user={"metadata": {}}, keys=["ws-ava-new-9"])
    gateway_key.ensure()
    assert "/key/update" in fake.paths() and "/key/delete" not in fake.paths()


def test_a_failed_update_does_not_throw_the_key_away(gateway):
    """Only "no such key" means the alias is held by a lost value; a passing error must not reset the day's spend."""
    fake = gateway(user={"metadata": {}}, keys=["ws-ava-new-9"], fail={"/key/update": (503, "busy")})
    with pytest.raises(SystemExit):
        gateway_key.ensure()
    assert "/key/delete" not in fake.paths()


def test_an_alias_held_by_a_lost_key_is_replaced(gateway):
    fake = gateway(user={"metadata": {}}, keys=["ws-ava-new-9"], fail={"/key/update": (404, "Key not found.")})
    gateway_key.ensure()
    assert fake.paths().count("/key/generate") == 2 and fake.aliases() == ["ws-ava-new-9"]


def test_two_starts_at_once_do_not_both_get_past_the_limit(gateway, monkeypatch):
    """Both passed the first count before either had a key. After making its own,
    the newer one counts again, finds itself past the limit, and gives its key back."""
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "1")
    fake = gateway(user={"metadata": {}})
    real = fake.__call__

    def raced(path, body=None):
        answer = real(path, body)
        if path == "/user/update":  # the other start gets its key in between
            fake.keys.append({"key_alias": "ws-ava-other-8", "created_at": "2026-01-02T00:00:00Z"})
        return answer

    monkeypatch.setattr(gateway_key, "call", raced)
    with pytest.raises(SystemExit) as stop:
        gateway_key.ensure()
    assert "two were started at once" in str(stop.value)
    assert fake.aliases() == ["ws-ava-other-8"]


def test_the_older_of_two_starts_keeps_its_key(gateway, monkeypatch):
    monkeypatch.setenv("OWNER_MAX_WORKSPACES", "1")
    fake = gateway(user={"metadata": {}})
    real = fake.__call__

    def raced(path, body=None):
        answer = real(path, body)
        if path == "/key/generate":  # the other start's key is made just after this one
            fake.keys.append({"key_alias": "ws-ava-other-8", "created_at": "2026-01-03T00:00:00Z"})
        return answer

    monkeypatch.setattr(gateway_key, "call", raced)
    gateway_key.ensure()  # no exit
    assert "ws-ava-new-9" in fake.aliases()


def test_deleting_a_workspace_revokes_its_key(gateway, capsys):
    fake = gateway(keys=["ws-ava-new-9"])
    gateway_key.delete()
    assert fake.aliases() == [] and "revoked" in capsys.readouterr().out


def test_deleting_twice_is_fine(gateway, capsys):
    gateway(keys=[])
    gateway_key.delete()
    assert "nothing to revoke" in capsys.readouterr().out


@pytest.mark.parametrize("status", [401, 500, 503])
def test_a_delete_the_gateway_did_not_confirm_fails(gateway, status):
    """Passing here would delete the workspace and leave a live key that still counts against its owner."""
    gateway(keys=["ws-ava-new-9"], fail={"/key/delete": (status, "no")})
    with pytest.raises(SystemExit) as stop:
        gateway_key.delete()
    assert f"HTTP {status}" in str(stop.value)


def test_a_failure_to_connect_does_not_print_the_key(monkeypatch):
    monkeypatch.setenv("GATEWAY_URL", "https://gateway.invalid")
    monkeypatch.setenv("GATEWAY_MASTER_KEY", "sk-very-secret\n")

    def refuse(*args, **kwargs):
        raise ValueError("Invalid header value b'Bearer sk-very-secret\\n'")

    monkeypatch.setattr(gateway_key.urllib.request, "urlopen", refuse)
    with pytest.raises(SystemExit) as stop:
        gateway_key.call("/user/info")
    assert "sk-very-secret" not in str(stop.value) and "ValueError" in str(stop.value)


def test_a_refusal_that_quotes_a_key_is_not_repeated_in_the_build_log():
    """The gateway's 401 names the key it was given, shortened, and its hash; a member reads this output."""
    refusal = '{"error":{"message":"Invalid proxy server token passed. Received API Key = sk-...AbCd, Key Hash (Token) =%s"}}' % ("a1" * 32)
    with pytest.raises(SystemExit) as stop:
        gateway_key.must("reading the owner", 401, refusal)
    said = str(stop.value)
    assert "HTTP 401" in said and "Invalid proxy server token" in said and "AbCd" not in said and "a1a1" not in said
