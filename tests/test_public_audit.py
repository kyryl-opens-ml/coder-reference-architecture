"""The audit that runs before a Railway project is made public."""

import public_audit

SECRET = "sk-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
DB_PASSWORD = "p4ssw0rd-of-the-database"


def variables(name):
    return {
        "gateway": {"LITELLM_MASTER_KEY": SECRET, "PORT": "4000", "UI_USERNAME": "admin", "RAILWAY_SERVICE_ID": "0" * 36},
        "coder": {"CODER_PG_CONNECTION_URL": f"postgresql://postgres:{DB_PASSWORD}@db.internal:5432/coder", "GATEWAY_MASTER_KEY": SECRET},
    }[name]


def scan(monkeypatch):
    monkeypatch.setattr(public_audit.railway_api, "variables", variables)
    return public_audit.Scan(public_audit.secrets_of([{"name": "gateway"}, {"name": "coder"}]))


def test_secrets_are_the_named_ones_and_passwords_inside_urls(monkeypatch):
    found = scan(monkeypatch).secrets
    assert SECRET in found and DB_PASSWORD in found
    assert found[SECRET] == {"gateway.LITELLM_MASTER_KEY", "coder.GATEWAY_MASTER_KEY"}
    held = {where.split(" (")[0] for places in found.values() for where in places}
    assert held == {"gateway.LITELLM_MASTER_KEY", "coder.GATEWAY_MASTER_KEY", "coder.CODER_PG_CONNECTION_URL"}  # not PORT, not a Railway id


def test_a_key_is_a_secret_whatever_its_variable_is_called(monkeypatch):
    monkeypatch.setattr(
        public_audit.railway_api, "variables", lambda _: {"UPSTREAM": "ydc-sk-0123456789abcdef-ghijklmnopqrstuv", "REGION": "us-east-1"}
    )
    found = public_audit.secrets_of([{"name": "gateway"}])
    assert {where for places in found.values() for where in places if "(" not in where} == {"gateway.UPSTREAM"}


def test_a_webhook_address_is_a_secret_though_it_is_named_like_an_address(monkeypatch):
    hook = "https://hooks.example.com/services/T000/B000/abcdefghijklmnop"
    monkeypatch.setattr(
        public_audit.railway_api, "variables", lambda _: {"SLACK_WEBHOOK_URL": hook, "PUBLIC_URL": "https://example.com/app"}
    )
    found = public_audit.secrets_of([{"name": "web"}])
    assert hook in found and "https://example.com/app" not in found


def test_a_value_too_short_to_search_for_is_said_so_not_dropped(monkeypatch):
    monkeypatch.setattr(public_audit.railway_api, "variables", lambda _: {"UI_PASSWORD": "admin1", "DB_PASS": "long-enough-to-search"})
    skipped = []
    found = public_audit.secrets_of([{"name": "gateway"}], skipped)
    assert skipped == ["gateway.UI_PASSWORD"] and "long-enough-to-search" in found and "admin1" not in found


def test_a_secret_is_found_in_the_forms_a_program_prints_it_in(monkeypatch):
    import base64
    import urllib.parse

    odd = "p@ss/word+with:signs"
    monkeypatch.setattr(public_audit.railway_api, "variables", lambda _: {"API_TOKEN": odd})
    s = public_audit.Scan(public_audit.secrets_of([{"name": "web"}]))
    s.text("web", "deploy log", "redirect to /cb?token=" + urllib.parse.quote(odd, safe=""))
    s.text("web", "deploy log", "Authorization: Basic " + base64.b64encode((odd + ":x").encode()).decode())
    s.text("web", "deploy log", "cookie " + base64.urlsafe_b64encode(odd.encode()).decode())
    whats = {k[3] for k in s.findings if k[0] == "secret"}
    assert whats == {"web.API_TOKEN (URL-encoded)", "web.API_TOKEN (base64)"}
    assert odd not in repr(s.findings)


def test_the_fields_attached_to_a_line_are_read_too():
    row = {
        "message": "request failed",
        "attributes": [{"key": "level", "value": "error"}, {"key": "authorization", "value": "Bearer " + SECRET}],
    }
    assert public_audit.line_text(row) == "request failed level=error authorization=Bearer " + SECRET
    assert public_audit.line_text({"message": "plain"}) == "plain"


def test_the_stream_is_walked_back_without_losing_lines_that_share_a_timestamp(monkeypatch):
    lines = [{"timestamp": "2026-01-01T00:00:%02d" % (i // 2), "message": "line %d" % i, "tags": {"serviceId": "s"}} for i in range(10)]
    asked = []

    def gql(query, variables):
        anchor, n = variables["a"], variables["n"]
        asked.append(anchor)
        before = [r for r in lines if anchor is None or r["timestamp"] <= anchor]
        return {"environmentLogs": before[-n:]}

    monkeypatch.setattr(public_audit.railway_api, "gql", gql)
    monkeypatch.setattr(public_audit, "PAGE", 3)
    s = public_audit.Scan({})
    seen = []
    monkeypatch.setattr(s, "text", lambda service, source, text: seen.append(text))
    read, oldest, complete = public_audit.stream("env", 36500, s, {"s": "web"})
    assert sorted(seen) == sorted(r["message"] for r in lines)  # every line once, none twice
    assert (read, oldest, complete) == (10, "2026-01-01T00:00:00", True)


def test_a_walk_that_ran_out_of_pages_says_it_did_not_finish(monkeypatch):
    monkeypatch.setattr(
        public_audit.railway_api,
        "gql",
        lambda q, v: {
            "environmentLogs": [
                {"timestamp": "2999-01-01T00:00:%s" % (v["a"] or "9")[-1:].replace("9", "8").replace("0", "0"), "message": str(v["a"])}
            ]
        },
    )
    monkeypatch.setattr(public_audit, "PAGES", 1)
    assert public_audit.stream("env", 1, public_audit.Scan({}), {})[2] is False


def test_an_audit_that_looked_for_nothing_or_read_nothing_is_not_a_pass(monkeypatch):
    empty = public_audit.Scan({})
    empty.text("web", "deploy log", "a line")
    assert public_audit.verdict(empty, {}, False)[0] == 2
    assert public_audit.verdict(scan(monkeypatch), {SECRET: {"x"}}, False)[0] == 2  # secrets to look for, but no line read
    settings_only = scan(monkeypatch)  # every log query came back empty: the settings alone are not an audit
    settings_only.text("gateway", "image", "ghcr.io/example/gateway:1", log=False)
    settings_only.text("gateway", "domain", "gateway.example.com", log=False)
    assert settings_only.lines == 2 and settings_only.log_lines == 0
    assert public_audit.verdict(settings_only, settings_only.secrets, False)[0] == 2
    settings_only.text("gateway", "deploy log", "listening on 4000")
    assert public_audit.verdict(settings_only, settings_only.secrets, False)[0] == 0


def test_other_peoples_data_fails_the_run_until_it_is_accepted(monkeypatch):
    s = scan(monkeypatch)
    s.text("coder", "deploy log", "user signed in email=jane@example.com")
    assert public_audit.verdict(s, s.secrets, False)[0] == 1
    assert public_audit.verdict(s, s.secrets, True)[0] == 0
    s.text("coder", "deploy log", "key " + SECRET)
    assert public_audit.verdict(s, s.secrets, True)[0] == 1  # accepting personal data never excuses a secret


def test_a_secret_in_a_log_line_is_found_and_never_repeated(monkeypatch):
    s = scan(monkeypatch)
    s.text("gateway", "deploy log", f"starting with master key {SECRET}")
    s.text("coder", "deploy log", f"connect postgresql://postgres:{DB_PASSWORD}@db.internal:5432/coder")
    assert ("secret", "gateway", "deploy log", "gateway.LITELLM_MASTER_KEY") in s.findings
    assert any(k[3].startswith("coder.CODER_PG_CONNECTION_URL") for k in s.findings)
    assert SECRET not in repr(s.findings) and DB_PASSWORD not in repr(s.findings)


def test_a_key_no_variable_holds_is_still_noticed(monkeypatch):
    s = scan(monkeypatch)
    s.text("coder", "build log", "leaked: ydc-sk-0123456789abcdef-ghijklmnopqrstuv")
    kinds = {k[0] for k in s.findings}
    assert kinds == {"key-shaped"}
    assert "ghijklmnopqrstuv" not in repr(s.findings) and "ydc-sk" not in repr(s.findings)  # not even its first characters


def test_ordinary_lines_raise_nothing(monkeypatch):
    s = scan(monkeypatch)
    for line in ("Started HTTP listener at http://0.0.0.0:8080", "GET /api/v2/buildinfo 200", "image sha256:" + "ab" * 32):
        s.text("coder", "deploy log", line)
    assert not s.findings and not s.personal


def test_an_email_address_is_counted_as_someone_elses_data(monkeypatch):
    s = scan(monkeypatch)
    s.text("coder", "deploy log", "user signed in email=jane@example.com")
    assert not s.findings
    assert s.personal == {("coder", "deploy log", "an email address"): 1}


def test_a_visitors_address_is_counted_and_a_containers_is_not(monkeypatch):
    s = scan(monkeypatch)
    s.text("coder", "deploy log", "audit_log Ip=203.0.114.7 UserAgent=curl")  # outside the reserved ranges
    s.text("coder", "deploy log", "listening on 0.0.0.0:8080, peer 10.250.11.4, version 1.110.4")
    assert s.personal == {("coder", "deploy log", "a public IP address"): 1}
