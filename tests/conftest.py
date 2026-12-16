"""Shared helpers: load a script by path (several have no .py suffix or a hyphen
in the name, because they are commands inside a workspace) and stand in for
the two packages the scripts use that the tests do not install."""

import importlib.machinery
import importlib.util
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "template"))


def load(relative: str, name: str):
    """Import the file at `relative` (from the repository root) as module `name`."""
    path = str(ROOT / relative)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def stub_litellm() -> None:
    """hooks.py subclasses LiteLLM's CustomLogger; the tests need only the name."""
    if "litellm" in sys.modules:
        return
    custom_logger = types.ModuleType("litellm.integrations.custom_logger")
    custom_logger.CustomLogger = type("CustomLogger", (), {})
    integrations = types.ModuleType("litellm.integrations")
    integrations.custom_logger = custom_logger
    litellm = types.ModuleType("litellm")
    litellm.integrations = integrations
    sys.modules.update({"litellm": litellm, "litellm.integrations": integrations, "litellm.integrations.custom_logger": custom_logger})
