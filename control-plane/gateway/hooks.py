"""Who made each model call: attribution for the trace store, set at the gateway.

Traces are read across all workspaces (in Langfuse), not inside one. For that
view to be worth reading, every trace has to say whose call it was, from which
workspace, by which harness and for which ticket. This hook writes those four
onto the request before it is logged:

  user      the owner of the key the gateway authenticated         (identity)
  session   that key's alias: ws-<owner>-<workspace>-<id>          (identity)
  name      the harness that called: claude, codex, opencode, ...  (a label)
  tags      harness:<name>, ticket:<id>, model:<model>             (labels)
  trace     one per delivery of a ticket by a harness (all of its calls are
            the trace's steps); one per call for anything else

Identity comes from the key, so a workspace cannot pass for another one.
For the same reason everything a caller could say about its own trace is
removed first: the fields the trace logger would take from the request's
metadata (which trace to append to, whether to hide the prompt, who the user
is), and the `no-log` switch that would keep the call out of the store.
The harness and ticket are labels the workspace's own proxy adds as headers
(x-workspace-harness, x-workspace-ticket): useful for reading cost by harness
and by ticket, not proof of anything. They are cut down to a short, plain
token here, so a label can never look like an identity tag.
"""

import re
import uuid

from litellm.integrations.custom_logger import CustomLogger

_LABEL = re.compile(r"[^a-z0-9._-]")

# What the trace logger reads from a request's metadata. None of it is the caller's to set.
_CALLER_TRACE_KEYS = (
    "existing_trace_id",
    "update_trace_keys",
    "mask_input",
    "mask_output",
    "trace_id",
    "trace_name",
    "trace_user_id",
    "session_id",
    "generation_name",
    "generation_id",
    "parent_observation_id",
    "trace_metadata",
    "trace_version",
    "trace_release",
    "version",
    "debug_langfuse",
    "prompt",
)


def _strip_caller_claims(data):
    """Remove what a caller put in the request to steer its own trace."""
    for switch in ("no-log", "no_log"):
        data.pop(switch, None)
    for name in ("metadata", "litellm_metadata"):
        bag = data.get(name)
        if isinstance(bag, dict):
            for key in _CALLER_TRACE_KEYS:
                bag.pop(key, None)


def _label(value, default):
    token = _LABEL.sub("", str(value or "").lower())[:32]
    return token or default


def _headers(data):
    """The request's headers, lower-cased. Headers named langfuse_* are removed
    from the request on the way: the trace logger would let them overwrite the
    trace's user and session, which here must come from the key alone."""
    request = data.get("proxy_server_request")
    headers = request.get("headers") if isinstance(request, dict) else None
    if not isinstance(headers, dict):
        return {}
    for name in [k for k in headers if isinstance(k, str) and k.lower().startswith("langfuse_")]:
        del headers[name]
    return {str(k).lower(): v for k, v in headers.items()}


def _metadata(data):
    """The dict the proxy already filled with the key's details: `litellm_metadata`
    on the Anthropic Messages route, `metadata` everywhere else."""
    for name in ("litellm_metadata", "metadata"):
        value = data.get(name)
        if isinstance(value, dict) and ("user_api_key_alias" in value or "user_api_key_hash" in value):
            return value
    value = data.get("metadata")
    if not isinstance(value, dict):
        value = data["metadata"] = {}
    return value


class WorkspaceAttribution(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        try:
            _strip_caller_claims(data)
            headers = _headers(data)
            meta = _metadata(data)
            harness = _label(headers.get("x-workspace-harness"), "unlabelled")
            ticket = _label(headers.get("x-workspace-ticket"), "")
            owner = getattr(user_api_key_dict, "user_id", None)
            alias = getattr(user_api_key_dict, "key_alias", None)

            meta["trace_name"] = harness
            if owner:
                meta["trace_user_id"] = str(owner)
            if alias:
                meta["session_id"] = str(alias)
            # Without an id of its own, a trace takes the session's, and every
            # call of a workspace lands in one endless trace. A delivery (one
            # harness on one ticket, started at one moment) is one trace; any
            # other call is its own.
            run = _label(headers.get("x-workspace-run"), "")
            if ticket:
                meta["trace_id"] = uuid.uuid5(uuid.NAMESPACE_URL, "/".join((str(alias), harness, ticket, run))).hex
            else:
                meta["trace_id"] = str(data.get("litellm_call_id") or uuid.uuid4())
            tags = [t for t in (meta.get("tags") or []) if isinstance(t, str)]
            tags.append("harness:" + harness)
            if ticket:
                tags.append("ticket:" + ticket)
            model = data.get("model")
            if isinstance(model, str) and model:
                tags.append("model:" + _label(model, "unknown"))
            meta["tags"] = tags
        except Exception:  # noqa: S110
            # Attribution must never cost anyone a model call.
            pass
        return data


workspace_attribution = WorkspaceAttribution()
