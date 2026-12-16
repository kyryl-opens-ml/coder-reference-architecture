"""The gate: usernames, passwords, the invitation, a person's limits, and taking access away."""

import argparse
import re

import access
import pytest


@pytest.mark.parametrize(
    ("email", "username"),
    [("jane.doe@example.com", "jane-doe"), ("J_Smith+demo@Example.com", "j-smith-demo"), ("a" * 40 + "@example.com", "a" * 32)],
)
def test_username_from_email(email, username):
    assert access.username_from_email(email) == username
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", username)


def test_an_email_with_no_usable_name_is_refused():
    with pytest.raises(SystemExit):
        access.username_from_email("___@example.com")


def test_passwords_are_long_mixed_and_different():
    a, b = access.new_password(), access.new_password()
    assert a != b and len(a) == 20
    assert any(c.islower() for c in a) and any(c.isupper() for c in a) and any(c.isdigit() for c in a)


def test_the_invitation_says_how_to_get_in_and_what_the_limits_are():
    text = access.invitation("https://coder.example.com", "jane@example.com", "jane-doe", "s3cretPassw0rd", 5, 1)
    assert "https://coder.example.com" in text and "jane@example.com" in text and "jane-doe" in text and "s3cretPassw0rd" in text
    assert "1 workspace at a time" in text and "$5 of model spend a day" in text


def test_an_address_that_is_not_https_is_refused(monkeypatch):
    monkeypatch.setenv("GATEWAY_URL", "http://gateway.example.com")
    with pytest.raises(SystemExit, match="https"):
        access.env("GATEWAY_URL")
    monkeypatch.setenv("GATEWAY_URL", "http://localhost:4000/")
    assert access.env("GATEWAY_URL") == "http://localhost:4000"


def test_a_refusal_is_reported_with_its_reasons():
    out = {"message": "Validation failed.", "validations": [{"field": "email", "detail": "is not a valid email"}]}
    assert access.why(out) == "Validation failed.; email: is not a valid email"
    assert access.why({"error": {"message": "No keys found"}}) == "No keys found"


class World:
    """A Coder and a gateway that remember what was asked of them, in order."""

    def __init__(self, users=(), people=None, workspaces=(), fail=None):
        self.users = {u["username"]: {"id": "id-" + u["username"], "status": "active", "roles": [], **u} for u in users}
        self.people = dict(people or {})  # username -> {"user_info": {...}, "keys": [...]}
        self.workspaces = list(workspaces)
        self.fail = dict(fail or {})  # (side, method, path prefix) -> (status, body)
        self.calls = []

    def _failing(self, side, method, path):
        for (s, m, prefix), answer in self.fail.items():
            if s == side and m == method and path.startswith(prefix):
                return answer
        return None

    def coder(self, path, body=None, method=None):
        method = method or ("POST" if body is not None else "GET")
        self.calls.append(("coder", method, path, body))
        failing = self._failing("coder", method, path)
        if failing:
            return failing
        if path == "/organizations":
            return 200, [{"id": "org-1", "is_default": True}]
        if path == "/users" and method == "POST":
            self.users[body["username"]] = {"id": "id-" + body["username"], "status": "dormant", "roles": [], **body}
            return 201, self.users[body["username"]]
        if path.startswith("/users?"):
            offset = int(re.search(r"offset=(\d+)", path).group(1))
            rows = sorted(self.users.values(), key=lambda u: u["username"])
            return 200, {"users": rows[offset : offset + 2], "count": len(rows)}  # two a page, to prove paging
        if path.startswith("/users/") and path.endswith("/status/suspend"):
            next(u for u in self.users.values() if u["id"] == path.split("/")[2])["status"] = "suspended"
            return 200, {}
        if path.startswith("/users/") and method == "DELETE":
            self.users = {n: u for n, u in self.users.items() if u["id"] != path.split("/")[2]}
            return 200, {}
        if path.startswith("/users/"):
            user = self.users.get(path.split("/")[2])
            return (200, user) if user else (404, {"message": "Resource not found"})
        if path.startswith("/workspaces?q="):
            owner = path.split("owner%3A")[1].split("&")[0]
            theirs = [w for w in self.workspaces if w["owner_name"] == owner]
            return 200, {"workspaces": theirs, "count": len(theirs)}
        if path.startswith("/workspaces?"):
            return 200, {"workspaces": self.workspaces, "count": len(self.workspaces)}
        if path.startswith("/workspaces/") and path.endswith("/builds"):
            return 201, {}
        if path.startswith("/workspacebuilds/"):
            return 200, {}
        raise AssertionError("unexpected call to Coder: " + path)

    def gateway(self, path, body=None):
        method = "POST" if body is not None else "GET"
        self.calls.append(("gateway", method, path, body))
        failing = self._failing("gateway", method, path)
        if failing:
            return failing
        if path.startswith("/user/info"):
            person = self.people.get(path.split("user_id=")[1])
            return (200, person) if person else (404, {"detail": "not found"})
        if path == "/user/new":
            self.people[body["user_id"]] = {"user_info": dict(body), "keys": []}
            return 200, {}
        if path == "/user/update":
            self.people[body["user_id"]]["user_info"].update(body)
            return 200, {}
        if path == "/key/delete":
            return 200, {}
        raise AssertionError("unexpected call to the gateway: " + path)

    def did(self, side, method, prefix):
        return [c for c in self.calls if c[0] == side and c[1] == method and c[2].startswith(prefix)]


@pytest.fixture
def world(monkeypatch):
    def make(**kwargs):
        w = World(**kwargs)
        monkeypatch.setattr(access, "coder", w.coder)
        monkeypatch.setattr(access, "gateway", w.gateway)
        monkeypatch.setattr(access.time, "sleep", lambda _: None)
        for name in access.NEEDS:
            monkeypatch.setenv(name, "https://example.invalid" if name.endswith("_URL") else "x")
        return w

    return make


def ns(**kwargs):
    return argparse.Namespace(**{"username": None, "cap": None, "workspaces": None, "alias_email": False, **kwargs})


# --- limits ---


def test_limits_for_a_new_person_carry_the_operator_mark(world):
    w = world()
    assert access.set_limits("jane-doe", 5, 2) == {"cap": 5, "workspaces": 2, "cap_source": "operator"}
    body = w.did("gateway", "POST", "/user/new")[0][3]
    assert body["metadata"] == {"cap_source": "operator", "max_workspaces": 2} and body["max_budget"] == 5
    assert body["budget_duration"] == "1d" and body["auto_create_key"] is False


def test_a_workspace_limit_alone_leaves_the_cap_to_the_template(world):
    """Marking the cap as the operator's when only the workspace count was set would leave a person with no cap at all."""
    w = world()
    limits = access.set_limits("jane-doe", None, 1)
    body = w.did("gateway", "POST", "/user/new")[0][3]
    assert "max_budget" not in body and body["metadata"] == {"max_workspaces": 1}
    assert access.describe(limits) == "the template's cap, 1 workspace(s)"


def test_changing_one_limit_keeps_the_other(world):
    w = world(
        people={"jane-doe": {"user_info": {"max_budget": 5, "metadata": {"cap_source": "operator", "max_workspaces": 2}}, "keys": []}}
    )
    assert access.set_limits("jane-doe", 12.5, None) == {"cap": 12.5, "workspaces": 2, "cap_source": "operator"}
    assert w.did("gateway", "POST", "/user/update")[0][3] == {
        "user_id": "jane-doe",
        "metadata": {"cap_source": "operator", "max_workspaces": 2},
        "max_budget": 12.5,
    }


def test_changing_the_workspace_limit_of_someone_on_the_templates_cap_does_not_freeze_that_cap(world):
    w = world(people={"sam": {"user_info": {"max_budget": 3, "metadata": {}}, "keys": []}})
    limits = access.set_limits("sam", None, 1)
    assert w.did("gateway", "POST", "/user/update")[0][3] == {"user_id": "sam", "metadata": {"max_workspaces": 1}}
    assert access.describe(limits) == "$3 a day (the template's), 1 workspace(s)"


def test_limit_uses_the_name_as_coder_has_it(world, capsys):
    w = world(users=[{"username": "jane-doe"}])
    w.users["Jane-Doe"] = w.users["jane-doe"]  # Coder finds people whatever the case
    access.cmd_limit(ns(username="Jane-Doe", cap=7.0))
    assert w.did("gateway", "POST", "/user/new")[0][3]["user_id"] == "jane-doe"
    assert capsys.readouterr().out.startswith("jane-doe: $7 a day")


# --- invite ---


def test_invite_makes_a_member_with_the_default_limits(world, capsys):
    w = world()
    access.cmd_invite(ns(email="Jane.Doe@example.com"))
    made = w.did("coder", "POST", "/users")[0][3]
    assert made["username"] == "jane-doe" and made["email"] == "Jane.Doe@example.com" and made["login_type"] == "password"
    assert w.people["jane-doe"]["user_info"]["max_budget"] == access.DEFAULT_CAP
    assert w.people["jane-doe"]["user_info"]["metadata"] == {"cap_source": "operator", "max_workspaces": access.DEFAULT_WORKSPACES}
    out = capsys.readouterr().out
    assert made["password"] in out and "Jane.Doe@example.com" in out


def test_invite_can_keep_the_persons_address_out_of_the_deployment(world, capsys):
    w = world()
    access.cmd_invite(ns(email="jane.doe@example.com", alias_email=True))
    assert w.did("coder", "POST", "/users")[0][3]["email"] == "jane-doe@users.invalid"
    assert "jane.doe@example.com" not in capsys.readouterr().out


def test_invite_refuses_a_name_that_is_taken(world):
    w = world(users=[{"username": "jane-doe"}])
    with pytest.raises(SystemExit, match="exists already"):
        access.cmd_invite(ns(email="jane.doe@example.com"))
    assert not w.did("coder", "POST", "/users")


def test_invite_makes_nothing_when_the_gateway_does_not_answer(world):
    w = world(fail={("gateway", "GET", "/user/info"): (401, {"error": {"message": "bad key"}})})
    with pytest.raises(SystemExit, match="bad key"):
        access.cmd_invite(ns(email="jane.doe@example.com"))
    assert not w.did("coder", "POST", "/users")


def test_an_account_whose_limits_could_not_be_written_is_taken_back(world, capsys):
    w = world(fail={("gateway", "POST", "/user/new"): (500, {"error": {"message": "db down"}})})
    with pytest.raises(SystemExit, match="removed again"):
        access.cmd_invite(ns(email="jane.doe@example.com"))
    assert "jane-doe" not in w.users
    assert capsys.readouterr().out == ""  # no invitation, no password


# --- revoke ---


def person(keys):
    return {"user_info": {"max_budget": 5, "metadata": {"cap_source": "operator", "max_workspaces": 2}}, "keys": keys}


def a_workspace(owner, name, **build):
    return {
        "id": "ws-" + name,
        "name": name,
        "owner_name": owner,
        "latest_build": {"id": "b-" + name, "transition": "start", "status": "running", **build},
    }


def test_revoke_closes_every_door_in_order(world, capsys):
    w = world(
        users=[{"username": "jane-doe"}],
        people={"jane-doe": person([{"key_alias": "ws-jane-doe-a-1", "token": "h1"}, {"key_alias": None, "token": "h2"}])},
        workspaces=[a_workspace("jane-doe", "a"), a_workspace("someone-else", "b")],
    )
    access.cmd_revoke(ns(username="jane-doe"))
    order = [(c[0], c[2].split("?")[0]) for c in w.calls if c[1] != "GET"]
    assert order == [
        ("coder", "/users/id-jane-doe/status/suspend"),
        ("gateway", "/user/update"),
        ("gateway", "/key/delete"),
        ("gateway", "/key/delete"),
        ("coder", "/workspaces/ws-a/builds"),
    ]
    zero = w.did("gateway", "POST", "/user/update")[0][3]
    assert zero["max_budget"] == 0 and zero["metadata"] == {"cap_source": "operator", "max_workspaces": 0}
    deleted = [c[3] for c in w.did("gateway", "POST", "/key/delete")]
    assert deleted == [{"key_aliases": ["ws-jane-doe-a-1"]}, {"keys": ["h2"]}]  # a key with no name is revoked too
    assert capsys.readouterr().out.startswith(
        "jane-doe: account suspended, budget and workspace limit zero, 2 of 2 key(s) revoked, 1 of 1 workspace(s) being deleted"
    )


def test_revoke_is_not_for_owners(world):
    w = world(users=[{"username": "boss", "roles": [{"name": "owner"}]}])
    with pytest.raises(SystemExit, match="owner"):
        access.cmd_revoke(ns(username="boss"))
    assert not [c for c in w.calls if c[1] != "GET"]


def test_revoke_of_someone_the_gateway_never_saw(world, capsys):
    w = world(users=[{"username": "jane-doe"}])
    access.cmd_revoke(ns(username="jane-doe"))
    assert w.users["jane-doe"]["status"] == "suspended" and not w.did("gateway", "POST", "/")
    assert "nothing held at the gateway" in capsys.readouterr().out


@pytest.mark.parametrize("status", [401, 500, 503])
def test_a_gateway_that_fails_is_not_read_as_no_keys(world, capsys, status):
    """The old code took any answer but 200 to mean "this person has no keys" and reported success."""
    w = world(
        users=[{"username": "jane-doe"}],
        workspaces=[a_workspace("jane-doe", "a")],
        fail={("gateway", "GET", "/user/info"): (status, {"error": {"message": "nope"}})},
    )
    with pytest.raises(SystemExit, match="again"):
        access.cmd_revoke(ns(username="jane-doe"))
    io = capsys.readouterr()
    assert "gateway: reading the person: HTTP %d" % status in io.err
    assert "budget" not in io.out and "key(s)" not in io.out  # the summary claims only what happened
    # ... and the other doors were still closed.
    assert w.users["jane-doe"]["status"] == "suspended" and w.did("coder", "POST", "/workspaces/ws-a/builds")


def test_keys_that_could_not_be_revoked_are_said_so(world, capsys):
    world(
        users=[{"username": "jane-doe"}],
        people={"jane-doe": person([{"key_alias": "ws-jane-doe-a-1", "token": "h1"}])},
        fail={("gateway", "POST", "/key/delete"): (500, {"error": {"message": "db down"}})},
    )
    with pytest.raises(SystemExit):
        access.cmd_revoke(ns(username="jane-doe"))
    io = capsys.readouterr()
    assert "0 of 1 key(s) revoked" in io.out and "revoking keys (by name): HTTP 500 db down" in io.err


def test_a_gateway_that_does_not_answer_does_not_stop_the_other_steps(world, monkeypatch, capsys):
    """The account is suspended, the gateway times out: the workspaces must still go, and the run must say what did not."""
    w = world(
        users=[{"username": "jane-doe"}],
        people={"jane-doe": person([{"key_alias": "ws-jane-doe-a-1", "token": "h1"}])},
        workspaces=[a_workspace("jane-doe", "a", status="running")],
    )

    def silent(path, body=None):
        raise SystemExit("could not reach gateway.example.invalid: TimeoutError")

    monkeypatch.setattr(access, "gateway", silent)
    with pytest.raises(SystemExit, match="again"):
        access.cmd_revoke(ns(username="jane-doe"))
    io = capsys.readouterr()
    assert w.users["jane-doe"]["status"] == "suspended" and w.did("coder", "POST", "/workspaces/ws-a/builds")
    assert "account suspended" in io.out and "1 of 1 workspace(s) being deleted" in io.out and "budget" not in io.out
    assert "NOT FINISHED" in io.err and "gateway: reading the person: could not reach gateway.example.invalid: TimeoutError" in io.err


def test_a_refusal_that_quotes_a_key_is_not_repeated():
    refusal = {"error": {"message": "Invalid proxy server token passed. Received API Key = sk-...AbCd, Key Hash (Token) =" + "a1" * 32}}
    said = access.why(refusal)
    assert "AbCd" not in said and "a1a1" not in said and "Invalid proxy server token" in said


def test_a_workspace_that_is_starting_is_cancelled_and_deleted(world, monkeypatch):
    w = world(
        users=[{"username": "jane-doe"}],
        workspaces=[a_workspace("jane-doe", "a", status="running")],
    )
    answers = iter([(409, {"message": "A workspace build is already active."}), (201, {})])
    real = w.coder

    def coder(path, body=None, method=None):
        if path == "/workspaces/ws-a/builds":
            w.calls.append(("coder", "POST", path, body))
            return next(answers)
        return real(path, body, method)

    monkeypatch.setattr(access, "coder", coder)
    access.cmd_revoke(ns(username="jane-doe"))
    assert w.did("coder", "PATCH", "/workspacebuilds/b-a/cancel") and len(w.did("coder", "POST", "/workspaces/ws-a/builds")) == 2


def test_revoke_can_be_run_again(world, capsys):
    w = world(
        users=[{"username": "jane-doe", "status": "suspended"}],
        people={"jane-doe": person([])},
        workspaces=[a_workspace("jane-doe", "a", transition="delete", status="running")],
    )
    access.cmd_revoke(ns(username="jane-doe"))
    assert not w.did("coder", "PUT", "/users/") and not w.did("coder", "POST", "/workspaces/")
    assert "1 of 1 workspace(s) being deleted" in capsys.readouterr().out


# --- list ---


def test_list_reads_every_page_and_says_what_it_does_not_know(world, capsys):
    w = world(
        users=[{"username": n, "last_seen_at": "2026-01-02T00:00:00Z"} for n in ("ann", "bob", "cy", "dee", "eve")],
        people={
            "ann": {"user_info": {"max_budget": 5, "spend": 1.5, "metadata": {"cap_source": "operator", "max_workspaces": 2}}, "keys": []},
            "bob": {"user_info": {"max_budget": 3, "spend": 0, "metadata": {}}, "keys": []},
            "cy": {"user_info": {"max_budget": None, "spend": 0.25, "metadata": {}}, "keys": []},
        },
        workspaces=[a_workspace("ann", "a")],
    )
    w.fail[("gateway", "GET", "/user/info?user_id=eve")] = (500, {})
    access.cmd_list(ns())
    rows = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()[1:]}
    assert set(rows) == {"ann", "bob", "cy", "dee", "eve"}  # five people, two to a page
    assert "1 of 2" in rows["ann"] and "$1.50 of $5" in rows["ann"] and "template" not in rows["ann"]
    assert "$0.00 of $3 (template default)" in rows["bob"]
    assert "$0.25, no cap" in rows["cy"]
    assert rows["dee"].rstrip().endswith("-")
    assert "gateway: HTTP 500" in rows["eve"]
