"""An error may say what kind of failure it was, never what was in the request."""

import e2e
import pytest
import railway_api

# Stands in for a token. Low in variety on purpose: a secret scanner should not take it for one.
TOKEN = "tok-aaaaaaaaaaaaaaaaaaaaaaaa"


def quoting_the_request(*args, **kwargs):
    # What http.client raises for a header value with a line ending in it: the value, whole.
    raise ValueError("Invalid header value b'%s\\r'" % TOKEN)


def test_the_end_to_end_check_does_not_print_a_token_it_could_not_send(monkeypatch):
    monkeypatch.setattr(e2e.urllib.request, "urlopen", quoting_the_request)
    status, text = e2e.http("https://coder.invalid/api/v2/buildinfo", {"Coder-Session-Token": TOKEN + "\r"})
    assert status == 0 and text == "ValueError"


def test_a_token_pasted_with_a_line_ending_is_trimmed(monkeypatch):
    for name in e2e.NEEDS:
        monkeypatch.setenv(name, "https://example.invalid/ \r\n" if name.endswith("_URL") else TOKEN + "\r\n")
    e2e.configure()
    assert e2e.TOKEN == TOKEN and e2e.MASTER == TOKEN and e2e.CODER == "https://example.invalid"


def test_the_railway_helper_does_not_print_its_token(monkeypatch):
    monkeypatch.setenv("RAILWAY_TOKEN", TOKEN)
    monkeypatch.setattr(railway_api.urllib.request, "urlopen", quoting_the_request)
    with pytest.raises(SystemExit) as stop:
        railway_api.gql("query { projectToken { projectId } }")
    assert TOKEN not in str(stop.value) and "ValueError" in str(stop.value)


def test_no_key_is_only_known_when_the_gateway_answered(monkeypatch):
    answers = {
        "down": (0, "TimeoutError"),
        "refused": (401, {"error": "no"}),
        "none": (200, {"keys": []}),
        "one": (200, {"keys": [{"token": "h"}]}),
    }
    monkeypatch.setattr(e2e, "gateway", lambda path, *a, **k: answers[path.rsplit("=", 1)[1]])
    assert e2e.gateway_key("down") == (False, None) and e2e.gateway_key("refused") == (False, None)
    assert e2e.gateway_key("none") == (True, None) and e2e.gateway_key("one") == (True, {"token": "h"})
