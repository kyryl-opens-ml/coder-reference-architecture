"""Whose call is it: the gateway's attribution hook."""

import asyncio
import types

from conftest import load, stub_litellm

stub_litellm()
hooks = load("control-plane/gateway/hooks.py", "hooks")


def attribute(headers, owner="ava", alias="ws-ava-one-12345678", metadata=None, model="kimi-k3.1-pro"):
    data = {"model": model, "metadata": metadata if metadata is not None else {}, "proxy_server_request": {"headers": dict(headers)}}
    key = types.SimpleNamespace(user_id=owner, key_alias=alias)
    out = asyncio.run(hooks.workspace_attribution.async_pre_call_hook(key, None, data, "completion"))
    return out, out["metadata"]


def test_identity_comes_from_the_key_and_labels_from_the_headers():
    _, meta = attribute({"x-workspace-harness": "claude", "x-workspace-ticket": "T1"})
    assert meta["trace_user_id"] == "ava"
    assert meta["session_id"] == "ws-ava-one-12345678"
    assert meta["trace_name"] == "claude"
    assert {"harness:claude", "ticket:t1", "model:kimi-k3.1-pro"} <= set(meta["tags"])


def test_a_caller_cannot_name_itself_as_someone_else():
    data, meta = attribute({"langfuse_trace_user_id": "someone-else", "Langfuse_Session_Id": "other", "x-workspace-harness": "codex"})
    assert meta["trace_user_id"] == "ava"
    assert not [h for h in data["proxy_server_request"]["headers"] if h.lower().startswith("langfuse_")]


def test_one_delivery_is_one_trace_and_two_deliveries_are_two():
    same = {"x-workspace-harness": "claude", "x-workspace-ticket": "T1", "x-workspace-run": "1700000000"}
    first, second = attribute(same)[1]["trace_id"], attribute(same)[1]["trace_id"]
    again = attribute({**same, "x-workspace-run": "1700000999"})[1]["trace_id"]  # the same ticket, delivered a second time
    other = attribute({**same, "x-workspace-ticket": "T2"})[1]["trace_id"]
    assert first == second
    assert len({first, again, other}) == 3


def test_a_caller_cannot_steer_its_own_trace():
    """Which trace to append to, whether the prompt is hidden, who the user is: none of it is the caller's to say."""
    forged = {
        "existing_trace_id": "someone-elses-trace",
        "update_trace_keys": ["input"],
        "mask_input": True,
        "mask_output": True,
        "trace_user_id": "someone-else",
        "session_id": "ws-someone-else",
        "trace_id": "chosen",
        "kept": "a field of the caller's own",
    }
    data, meta = attribute({"x-workspace-harness": "claude"}, metadata=forged)
    for name in ("existing_trace_id", "update_trace_keys", "mask_input", "mask_output"):
        assert name not in meta
    assert (meta["trace_user_id"], meta["session_id"]) == ("ava", "ws-ava-one-12345678")
    assert meta["trace_id"] != "chosen" and meta["kept"] == "a field of the caller's own"


def test_a_key_with_no_owner_does_not_keep_the_callers_word_for_it():
    _, meta = attribute({}, owner=None, alias=None, metadata={"trace_user_id": "someone-else", "session_id": "other"})
    assert "trace_user_id" not in meta and "session_id" not in meta


def test_a_caller_cannot_switch_its_logging_off():
    data = {"model": "m", "no-log": True, "no_log": True, "metadata": {}, "proxy_server_request": {"headers": {}}}
    key = types.SimpleNamespace(user_id="ava", key_alias="ws-ava-one-12345678")
    out = asyncio.run(hooks.workspace_attribution.async_pre_call_hook(key, None, data, "completion"))
    assert "no-log" not in out and "no_log" not in out


def test_the_messages_route_is_attributed_too():
    """Claude Code calls the Anthropic route, where the proxy keeps the key's details in litellm_metadata."""
    data = {
        "model": "m",
        "metadata": {"user_id": "the client's own field", "existing_trace_id": "forged"},
        "litellm_metadata": {"user_api_key_alias": "ws-ava-one-12345678", "trace_user_id": "someone-else"},
        "proxy_server_request": {"headers": {"x-workspace-harness": "claude", "x-workspace-ticket": "T1"}},
    }
    key = types.SimpleNamespace(user_id="ava", key_alias="ws-ava-one-12345678")
    out = asyncio.run(hooks.workspace_attribution.async_pre_call_hook(key, None, data, "anthropic_messages"))
    assert out["litellm_metadata"]["trace_user_id"] == "ava" and out["litellm_metadata"]["trace_name"] == "claude"
    assert out["metadata"] == {"user_id": "the client's own field"}


def test_a_label_cannot_look_like_an_identity():
    _, meta = attribute({"x-workspace-harness": "Claude; user:admin\n", "x-workspace-ticket": "T1 OR 1=1"})
    assert meta["trace_name"] == "claudeuseradmin"
    assert "ticket:t1or11" in meta["tags"]


def test_a_call_with_no_label_is_still_attributed():
    _, meta = attribute({})
    assert meta["trace_name"] == "unlabelled" and meta["trace_user_id"] == "ava"
    assert "harness:unlabelled" in meta["tags"]


def test_a_caller_cannot_tag_its_own_trace():
    """A trace is found by its tags, so a caller's tag could file a call under another workspace."""
    data = {
        "model": "m",
        "tags": ["user_api_key_alias:ws-someone-else"],
        "metadata": {"user_api_key_alias": "ws-ava-one-12345678", "tags": ["user_api_key_alias:ws-someone-else", "x"]},
        "proxy_server_request": {"headers": {"x-workspace-harness": "codex"}},
    }
    key = types.SimpleNamespace(user_id="ava", key_alias="ws-ava-one-12345678")
    out = asyncio.run(hooks.workspace_attribution.async_pre_call_hook(key, None, data, "completion"))
    assert "tags" not in out
    assert out["metadata"]["tags"] == ["harness:codex", "model:m"]


def test_a_caller_cannot_blank_its_prompt_in_the_trace():
    """The proxy copies the request's headers into the metadata; the logger reads the switch from the copy."""
    switch = {"X-LiteLLM-Enable-Message-Redaction": "true", "litellm-enable-message-redaction": "true"}
    data = {
        "model": "m",
        "metadata": {"user_api_key_alias": "a", "headers": {**switch, "user-agent": "codex"}},
        "litellm_metadata": {"headers": dict(switch)},
        "proxy_server_request": {"headers": {**switch, "x-workspace-harness": "codex"}},
    }
    key = types.SimpleNamespace(user_id="ava", key_alias="a")
    out = asyncio.run(hooks.workspace_attribution.async_pre_call_hook(key, None, data, "completion"))
    assert out["metadata"]["headers"] == {"user-agent": "codex"}
    assert out["litellm_metadata"]["headers"] == {}
    assert out["proxy_server_request"]["headers"] == {"x-workspace-harness": "codex"}


def test_a_look_alike_metadata_cannot_draw_the_attribution_away():
    """On the chat route the proxy fills `metadata`; a caller's own `litellm_metadata` must not get it instead."""
    data = {
        "model": "m",
        "metadata": {"user_api_key_alias": "ws-ava-one-12345678"},
        "litellm_metadata": {"user_api_key_alias": "ws-someone-else"},
        "proxy_server_request": {"headers": {"x-workspace-harness": "codex"}},
    }
    key = types.SimpleNamespace(user_id="ava", key_alias="ws-ava-one-12345678")
    out = asyncio.run(hooks.workspace_attribution.async_pre_call_hook(key, None, data, "completion"))
    for bag in ("metadata", "litellm_metadata"):
        assert out[bag]["trace_user_id"] == "ava" and out[bag]["session_id"] == "ws-ava-one-12345678"
        assert out[bag]["tags"] == ["harness:codex", "model:m"]


def test_attribution_never_costs_a_call():
    """A key the hook cannot read makes it raise inside; the call must go on untouched."""

    class Broken:
        @property
        def user_id(self):
            raise RuntimeError("no such key")

    data = {"model": "x", "metadata": {"user_api_key_alias": "a"}, "proxy_server_request": {"headers": {}}}
    assert asyncio.run(hooks.workspace_attribution.async_pre_call_hook(Broken(), None, data, "completion")) is data
    assert "trace_name" not in data["metadata"]  # proof the hook did stop half-way
