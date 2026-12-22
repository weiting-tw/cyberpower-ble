"""Print the pip requirements of the Home Assistant components the
integration depends on (bluetooth pulls in usb and bluetooth_adapters).

pytest-homeassistant-custom-component installs Home Assistant itself but not
the requirements of its built-in components, which differ per release.
"""

import json
import pathlib

import homeassistant

components = pathlib.Path(homeassistant.__file__).parent / "components"
requirements: set[str] = set()
for name in ("bluetooth", "bluetooth_adapters", "usb"):
    manifest = json.loads((components / name / "manifest.json").read_text())
    requirements.update(manifest.get("requirements", []))
print("\n".join(sorted(requirements)))
