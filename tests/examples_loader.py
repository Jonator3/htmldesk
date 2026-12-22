"""Import ``examples/<name>/app.py`` for a test (one module per example, shared by all tests)."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_example(*parts):
    name = "example_" + "_".join(parts)
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT.joinpath("examples", *parts, "app.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[name] = module
    return sys.modules[name]
