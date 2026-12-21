"""Load the modules under test by file path.

Deliberately not a package import: custom_components/cyberpower_ble/__init__.py
imports Home Assistant, and these tests run without it.
"""

import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPONENT = ROOT / "custom_components" / "cyberpower_ble"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


protocol = _load("cyberpower_protocol", COMPONENT / "protocol.py")
util = _load("cyberpower_util", COMPONENT / "util.py")
