# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Blender test entry point: blender --background --factory-startup --python test_native_blender.py."""
import hashlib
import math
from pathlib import Path
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import atlas_uv_copy as addon


def close(a, b):
    return all(abs(x-y) <= 1e-6 for x, y in zip(a,b))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def create_fixture(base):
    img = bpy.data.images.new("Own asymmetric color atlas", width=32, height=16, alpha=True)
    pixels = []
    for y in range(16):
        for x in range(32):
            pixels.extend((x/31, y/15, ((x*3+y*5)%19)/18, ((x+y*3)%13)/12))
    img.pixels.foreach_set(pixels)
    atlas = base / "atlas.png"
    img.filepath_raw = str(atlas)
    img.file_format = "PNG"
    img.save()
    img = bpy.data.images.load(str(atlas), check_existing=False)
    assert img.source == "FILE"
    materials = []
    transforms = [((.05,.10,0),(0,0,0),(.35,.20,1)), ((.75,.05,0),(0,0,math.pi/2),(.20,.30,1)), ((.60,.85,0),(0,0,math.pi),(-.25,.20,1))]
    for i, (translation, rotation, scale) in enumerate(transforms):
        material = bpy.data.materials.new(f"CardGroup{i}")
        material.use_nodes = True
        tree = material.node_tree
        bsdf = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        src = tree.nodes.new("ShaderNodeUVMap" if i%2 else "ShaderNodeTexCoord")
        if src.type == "UVMAP":
            src.uv_map = "Atlas"
        mapping = tree.nodes.new("ShaderNodeMapping")
        mapping.vector_type = "POINT"
        mapping.inputs["Location"].default_value = translation
        mapping.inputs["Rotation"].default_value = rotation
        mapping.inputs["Scale"].default_value = scale
        tree.links.new(src.outputs["UV"], mapping.inputs["Vector"])
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tree.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
        tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        tree.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        if i == 2:
            other = tree.nodes.new("ShaderNodeTexImage")
            other.image = img
            tree.links.new(mapping.outputs["Vector"], other.inputs["Vector"])
            tree.links.new(other.outputs["Color"], bsdf.inputs["Roughness"])
        materials.append(material)
    vertices, faces = [], []
    for i in range(12):
        x, y = float(i%4)*2, float(i//4)*2
        first = len(vertices)
        vertices.extend([(x,y,0),(x+1,y,0),(x+1,y+1,0),(x,y+1,0)])
        faces.append(tuple(range(first, first+4)))
    mesh = bpy.data.meshes.new("Own synthetic cards")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Own synthetic twelve cards", mesh)
    bpy.context.collection.objects.link(obj)
    uv = mesh.uv_layers.new(name="Atlas")
    uv.active_render = True
    for material in materials:
        mesh.materials.append(material)
    for i, poly in enumerate(mesh.polygons):
        poly.material_index = i % 3
        for loop, point in zip(poly.loop_indices, [(0,0),(1,0),(1,1),(0,1)]):
            uv.data[loop].uv = point
    select(obj)
    return obj, img, atlas


def snapshot(obj):
    return (
        obj.data.as_pointer(),
        tuple(tuple(v.co) for v in obj.data.vertices),
        tuple(tuple(c.uv) for c in obj.data.uv_layers[0].data),
        tuple(p.material_index for p in obj.data.polygons),
        tuple((m.as_pointer(), tuple((n.name, n.type, tuple(n.inputs["Location"].default_value), tuple(n.inputs["Rotation"].default_value), tuple(n.inputs["Scale"].default_value)) for n in m.node_tree.nodes if n.type == "MAPPING"), tuple((l.from_node.name,l.from_socket.name,l.to_node.name,l.to_socket.name) for l in m.node_tree.links), tuple(n.image.as_pointer() for n in m.node_tree.nodes if n.type == "TEX_IMAGE")) for m in obj.data.materials),
    )


def xyz(obj, vertex):
    return tuple(round(v,4) for v in obj.matrix_world @ vertex.co)


def uv_by_vertex(obj):
    assert len(obj.data.uv_layers) == 1, len(obj.data.uv_layers)
    data = obj.data.uv_layers[0].data
    result = {}
    for poly in obj.data.polygons:
        for loop in poly.loop_indices:
            vertex = obj.data.vertices[obj.data.loops[loop].vertex_index]
            key = xyz(obj, vertex)
            assert key not in result, key
            result[key] = tuple(data[loop].uv)
    return result


def corner_uvs(obj):
    """Key corners independently of polygon ordering; shared vertices may have different UVs."""
    assert len(obj.data.uv_layers) == 1
    data = obj.data.uv_layers[0].data
    result = {}
    for poly in obj.data.polygons:
        points = [xyz(obj,obj.data.vertices[x]) for x in poly.vertices]
        center = tuple(round(sum(p[i] for p in points)/len(points),4) for i in range(3))
        for loop in poly.loop_indices:
            vertex = obj.data.vertices[obj.data.loops[loop].vertex_index]
            key = (center, xyz(obj,vertex))
            assert key not in result
            result[key] = tuple(data[loop].uv)
    return result


def reference(obj):
    # Independently derived analytic transforms, not addon.uv_transform.
    formulas = [lambda u,v: (.05+.35*u,.10+.20*v), lambda u,v: (.75-.30*v,.05+.20*u), lambda u,v: (.60+.25*u,.85-.20*v)]
    result = {}
    for poly in obj.data.polygons:
        for loop in poly.loop_indices:
            vertex = obj.data.vertices[obj.data.loops[loop].vertex_index]
            u,v = obj.data.uv_layers[0].data[loop].uv
            result[xyz(obj,vertex)] = formulas[poly.material_index](u,v)
    return result


def export_reimport(obj, path):
    select(obj)
    result = bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, path_mode="COPY", embed_textures=True, bake_anim=False, add_leaf_bones=False)
    assert result == {"FINISHED"}
    original_ids = set(o.as_pointer() for o in bpy.data.objects)
    result = bpy.ops.import_scene.fbx(filepath=str(path))
    assert result == {"FINISHED"}
    imported = [o for o in bpy.data.objects if o.type == "MESH" and o.as_pointer() not in original_ids]
    assert len(imported) == 1, imported
    assert len(imported[0].data.uv_layers) == 1
    return imported[0]


def seam_case(source, base):
    mesh = bpy.data.meshes.new("Two adjacent cards sharing geometric edge")
    mesh.from_pydata([(0,6,0),(1,6,0),(2,6,0),(0,7,0),(1,7,0),(2,7,0)], [], [(0,1,4,3),(1,2,5,4)])
    mesh.update()
    obj = bpy.data.objects.new("Seam fixture",mesh)
    bpy.context.collection.objects.link(obj)
    for mat in source.data.materials[:2]:
        mesh.materials.append(mat)
    uv = mesh.uv_layers.new(name="Atlas")
    uv.active_render=True
    expected = {}
    for i, poly in enumerate(mesh.polygons):
        poly.material_index = i
        points = [xyz(obj,mesh.vertices[x]) for x in poly.vertices]
        center = tuple(round(sum(p[a] for p in points)/len(points),4) for a in range(3))
        for loop, (u,v) in zip(poly.loop_indices, [(0,0),(1,0),(1,1),(0,1)]):
            uv.data[loop].uv=(u,v)
            point = xyz(obj,mesh.vertices[mesh.loops[loop].vertex_index])
            expected[(center,point)] = ((.05+.35*u,.10+.20*v) if i==0 else (.75-.30*v,.05+.20*u))
    source_values=corner_uvs(obj)
    select(obj)
    assert bpy.ops.object.atlas_uv_copy() == {"FINISHED"}
    clone=bpy.context.active_object
    cloned = corner_uvs(clone)
    assert cloned.keys()==expected.keys() and all(close(cloned[k],expected[k]) for k in expected)
    # Each of the two common geometric vertices has two distinct UV values.
    common = [tuple(v for key,v in cloned.items() if key[1]==(1.0,y,0.0)) for y in (6.0,7.0)]
    assert all(len(v)==2 and not close(v[0],v[1]) for v in common)
    native=export_reimport(clone,base/"seam.fbx")
    restored=corner_uvs(native)
    assert restored.keys()==expected.keys() and all(close(restored[k],expected[k]) for k in expected)
    assert corner_uvs(obj)==source_values
    print("Shared geometric edge: two material UV seams separate, native FBX 8/8 corner values preserved")


def negative(label, obj, mutate, revert):
    mutate()
    counts = tuple(len(x) for x in (bpy.data.objects,bpy.data.meshes,bpy.data.materials))
    try:
        addon.make_copy(obj)
    except addon.Unsupported as ex:
        print(f"NEGATIVE {label}: {ex}")
    else:
        raise AssertionError(f"Expected rejection: {label}")
    finally:
        revert()
    assert counts == tuple(len(x) for x in (bpy.data.objects,bpy.data.meshes,bpy.data.materials))


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon.register()
    with tempfile.TemporaryDirectory(prefix="atlas-uv-native-") as d:
        base = Path(d)
        source, img, atlas = create_fixture(base)
        source_state = snapshot(source)
        atlas_sha = sha(atlas)
        expected = reference(source)
        originals = uv_by_vertex(source)
        baseline = export_reimport(source, base/"baseline.fbx")
        baseline_uvs = uv_by_vertex(baseline)
        assert baseline_uvs.keys() == expected.keys()
        old_matches = sum(close(baseline_uvs[k],expected[k]) for k in expected)
        assert old_matches < len(expected), old_matches
        assert all(close(baseline_uvs[k], originals[k]) for k in originals), "Unexpected baseline changed raw UVs"
        print(f"Baseline native FBX expected transformed corner matches {old_matches}/{len(expected)}; raw native UV matches {len(originals)}/{len(originals)}")
        select(source)
        assert bpy.ops.object.atlas_uv_copy() == {"FINISHED"}
        clone = bpy.context.active_object
        assert clone != source and clone.data != source.data
        assert clone.data.uv_layers[0].active_render
        assert snapshot(source) == source_state
        assert sha(atlas) == atlas_sha
        assert tuple(p.material_index for p in clone.data.polygons) == tuple(p.material_index for p in source.data.polygons)
        assert all(m != s for m,s in zip(clone.data.materials,source.data.materials))
        assert all(n.image == img for m in clone.data.materials for n in m.node_tree.nodes if n.type == "TEX_IMAGE")
        assert not any(n.type == "MAPPING" for m in clone.data.materials for n in m.node_tree.nodes)
        assert all(close(uv_by_vertex(clone)[k],expected[k]) for k in expected)
        output = export_reimport(clone, base/"candidate.fbx")
        result = uv_by_vertex(output)
        assert result.keys() == expected.keys()
        matches = sum(close(result[k],expected[k]) for k in expected)
        print(f"Candidate native FBX transformed corner matches {matches}/{len(expected)}, {len(clone.data.polygons)} cards, {len(clone.data.materials)} material slots, one UV channel")
        assert matches == len(expected)
        assert len(output.data.materials) == 3
        assert atlas.read_bytes() in (base/"candidate.fbx").read_bytes(), "Exact saved source PNG not present as embedded FBX bytes"
        print("Exact source PNG bytes embedded in candidate FBX")
        assert snapshot(source) == source_state
        assert sha(atlas) == atlas_sha
        print(f"Source mesh/material links/UVs and atlas bytes preserved, SHA256 {atlas_sha}")
        seam_case(source,base)
        tree = source.data.materials[0].node_tree
        mapping = next(n for n in tree.nodes if n.type == "MAPPING")
        tex = next(n for n in tree.nodes if n.type == "TEX_IMAGE")
        src = mapping.inputs["Vector"].links[0].from_node
        for mode in ("VECTOR","TEXTURE","NORMAL"):
            negative(mode,source,lambda mode=mode:setattr(mapping,"vector_type",mode),lambda:setattr(mapping,"vector_type","POINT"))
        negative("linked Scale",source,lambda:tree.links.new(src.outputs["UV"],mapping.inputs["Scale"]),lambda:tree.links.remove(mapping.inputs["Scale"].links[0]))
        negative("non-planar X rotation",source,lambda:setattr(mapping.inputs["Rotation"],"default_value",(.3,0,0)),lambda:setattr(mapping.inputs["Rotation"],"default_value",(0,0,0)))
        negative("Generated coordinates",source,lambda:tree.links.new(src.outputs["Generated"],mapping.inputs["Vector"]),lambda:tree.links.new(src.outputs["UV"],mapping.inputs["Vector"]))
        negative("TexCoord instancer",source,lambda:setattr(src,"from_instancer",True),lambda:setattr(src,"from_instancer",False))
        src1 = next(n for n in source.data.materials[1].node_tree.nodes if n.type == "UVMAP")
        negative("UVMap instancer",source,lambda:setattr(src1,"from_instancer",True),lambda:setattr(src1,"from_instancer",False))
        unused = bpy.data.materials.new("Unused material")
        negative("unused slots",source,lambda:source.data.materials.append(unused),lambda:source.data.materials.pop(index=len(source.data.materials)-1))
        bpy.data.materials.remove(unused)
        negative("UV layers >1",source,lambda:source.data.uv_layers.new(name="Other"),lambda:source.data.uv_layers.remove(source.data.uv_layers["Other"]))
        bsdf = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        negative("normal mapping",source,lambda:tree.links.new(tex.outputs["Color"],bsdf.inputs["Normal"]),lambda:tree.links.remove(bsdf.inputs["Normal"].links[0]))
        tree2 = source.data.materials[2].node_tree
        mapping2 = next(n for n in tree2.nodes if n.type == "MAPPING")
        texture2 = [n for n in tree2.nodes if n.type == "TEX_IMAGE"][1]
        extra = tree2.nodes.new("ShaderNodeMapping")
        extra.inputs["Location"].default_value = (.1,0,0)
        src2 = mapping2.inputs["Vector"].links[0].from_socket
        tree2.links.new(src2,extra.inputs["Vector"])
        negative("different image transforms",source,lambda:tree2.links.new(extra.outputs["Vector"],texture2.inputs["Vector"]),lambda:tree2.links.new(mapping2.outputs["Vector"],texture2.inputs["Vector"]))
        tree2.nodes.remove(extra)
        negative("non-flat image",source,lambda:setattr(tex,"projection","BOX"),lambda:setattr(tex,"projection","FLAT"))
        negative("modifier",source,lambda:source.modifiers.new("TestMirror","MIRROR"),lambda:source.modifiers.remove(source.modifiers["TestMirror"]))
        print("PASS 14 failure cases; positive operator and native FBX roundtrip; no source asset changes")
        print(f"Blender {bpy.app.version_string}")
    addon.unregister()


if __name__ == "__main__":
    main()
