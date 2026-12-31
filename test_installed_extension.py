# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the operator from an installed/enabled extension, not source import."""
import importlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy

EXTENSION = "bl_ext.user_default.atlas_uv_copy"
assert EXTENSION in bpy.context.preferences.addons, "Install the zip with --enable first"
package = importlib.import_module(EXTENSION)
implementation = importlib.import_module(EXTENSION + ".atlas_uv_copy")
root = Path(__file__).resolve().parent
assert root not in Path(implementation.__file__).resolve().parents, "Do not test checkout instead of installed code"
sys.path.insert(0, str(root))
import test_native_blender as fixture

# Use the same fixtures but call the enabled extension's registered public operator.
with TemporaryDirectory(prefix="atlas-installed-test-") as directory:
    base = Path(directory)
    source, _, atlas = fixture.create_fixture(base)
    before = fixture.snapshot(source)
    atlas_hash = fixture.sha(atlas)
    expected = fixture.reference(source)
    assert bpy.ops.object.atlas_uv_copy() == {"FINISHED"}
    clone = bpy.context.active_object
    assert clone != source
    exported = fixture.export_reimport(clone, base / "installed.fbx")
    result = fixture.uv_by_vertex(exported)
    assert result.keys() == expected.keys()
    assert all(fixture.close(result[key], expected[key]) for key in expected)
    assert fixture.snapshot(source) == before
    assert atlas_hash == fixture.sha(atlas)
    assert atlas.read_bytes() in (base / "installed.fbx").read_bytes()
    print(f"INSTALLED_EXTENSION_PASS {len(result)}/{len(expected)} UV corners; unchanged original and embedded atlas")
