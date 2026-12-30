# SPDX-License-Identifier: GPL-3.0-or-later
"""Freeze simple static, per-material POINT Mapping nodes into UV corners on a copy."""
import math

import bpy

bl_info = {
    "name": "Atlas UV Copy",
    "author": "Atlas UV Copy contributors",
    "version": (0, 1, 0),
    "blender": (4, 3, 0),
    "location": "Object > Make Atlas UV Export Copy",
    "description": "Preserve an existing atlas by baking static 2D Mapping into mesh UVs on a copy",
    "category": "UV",
}

ALLOWED_NODES = {"BSDF_PRINCIPLED", "OUTPUT_MATERIAL", "TEX_IMAGE", "MAPPING", "TEX_COORD", "UVMAP"}
ALLOWED_IMAGE_INPUTS = {"Base Color", "Alpha", "Roughness", "Metallic", "Emission Color", "Emission Strength"}

class Unsupported(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Unsupported(message)


def mapping_spec(mapping, uv_name):
    require(mapping.type == "MAPPING" and mapping.vector_type == "POINT", "Only POINT Mapping is supported")
    inputs = mapping.inputs
    require(len(inputs["Vector"].links) == 1, "Mapping input must be one UV socket")
    source_link = inputs["Vector"].links[0]
    source = source_link.from_node
    require(source_link.from_socket.name == "UV" and source.type in {"UVMAP", "TEX_COORD"}, "Mapping must be directly sourced from a UV Map or Texture Coordinate UV")
    require(not source.from_instancer, "Instancer coordinates are unsupported")
    if source.type == "UVMAP":
        require(source.uv_map in {"", uv_name}, "UV Map must reference this mesh's only UV layer")
    require(not any(inputs[n].is_linked for n in ("Location", "Rotation", "Scale")), "Mapping controls must not have links")
    location, rotation, scale = (tuple(inputs[n].default_value) for n in ("Location", "Rotation", "Scale"))
    require(all(math.isfinite(v) for v in location + rotation + scale), "Mapping transform must be finite")
    require(location[2] == 0 and rotation[0] == 0 and rotation[1] == 0 and scale[2] == 1 and scale[0] != 0 and scale[1] != 0, "Only non-degenerate, planar XY POINT mapping is supported")
    require(all(link.to_node.type == "TEX_IMAGE" and link.to_socket.name == "Vector" for link in mapping.outputs["Vector"].links), "Mapping output must only feed Image Texture Vector sockets")
    return (location[0], location[1], rotation[2], scale[0], scale[1])


def uv_transform(uv, spec):
    """POINT mapping uses scale -> Z rotation -> translation, pivot at UV zero."""
    dx, dy, rz, sx, sy = spec
    x, y = uv[0] * sx, uv[1] * sy
    c, s = math.cos(rz), math.sin(rz)
    return (c * x - s * y + dx, s * x + c * y + dy)


def material_plan(material, uv_name):
    require(material is not None and material.use_nodes and material.node_tree is not None, "Every used material must use a node tree")
    tree = material.node_tree
    require(material.animation_data is None and tree.animation_data is None, "Animated materials or node values are not supported")
    nodes = tree.nodes
    require(all(n.type in ALLOWED_NODES and not n.mute for n in nodes), "Only direct UV -> POINT Mapping -> Image -> Principled materials are supported")
    principled = [n for n in nodes if n.type == "BSDF_PRINCIPLED"]
    outputs = [n for n in nodes if n.type == "OUTPUT_MATERIAL"]
    require(len(principled) == len(outputs) == 1, "Use one Principled BSDF and one Material Output")
    bsdf, output = principled[0], outputs[0]
    require(output.is_active_output and len(output.inputs["Surface"].links) == 1 and output.inputs["Surface"].links[0].from_node == bsdf, "Principled BSDF must feed the active output")
    require(all(not socket.is_linked or (socket.name in ALLOWED_IMAGE_INPUTS and all(link.from_node.type == "TEX_IMAGE" for link in socket.links)) for socket in bsdf.inputs), "Only direct image colour/alpha/scalar Principled inputs are supported; normal/tangent/procedural graphs are excluded")
    require(not output.inputs["Volume"].is_linked and not output.inputs["Displacement"].is_linked, "Volume/displacement are unsupported")
    images = [n for n in nodes if n.type == "TEX_IMAGE"]
    require(bool(images), "Material has no image texture")
    specs, replacements = [], []
    for image in images:
        require(image.image is not None and image.image.source in {"FILE", "GENERATED"} and image.projection == "FLAT", "Use an ordinary flat image; tiled/sequence/movie/other projections are unsupported")
        vector = image.inputs["Vector"]
        require(len(vector.links) == 1, "Every image must have one explicit Mapping input")
        mapping = vector.links[0].from_node
        require(vector.links[0].from_socket.name == "Vector" and mapping.type == "MAPPING", "Every image must be directly mapped by a POINT Mapping node")
        require(not any(socket.is_linked for socket in image.inputs if socket.name != "Vector"), "Additional Image Texture inputs are unsupported")
        require(any(socket.is_linked for socket in image.outputs), "Disconnected Image Texture is unsupported")
        require(all(link.to_node == bsdf and link.to_socket.name in ALLOWED_IMAGE_INPUTS for socket in image.outputs for link in socket.links), "Image output must feed supported Principled channels directly")
        specs.append(mapping_spec(mapping, uv_name))
        replacements.append((image.name, mapping.name))
    require(all(s == specs[0] for s in specs), "Different mappings within one material cannot share one output UV map")
    # Reject UV source consumers other than these mapping nodes: a changed UV must not change unrelated shader evaluation.
    mapped = {mapping for _, mapping in replacements}
    for node in nodes:
        if node.type == "MAPPING":
            require(node.name in mapped, "Unused Mapping node is unsupported")
        if node.type in {"UVMAP", "TEX_COORD"}:
            require(all(link.from_socket.name == "UV" and link.to_node.type == "MAPPING" and link.to_node.name in mapped and link.to_socket.name == "Vector" for out in node.outputs for link in out.links), "UV/coordinate source feeds unrelated shader nodes")
    return specs[0], replacements


def analyze(obj):
    require(obj is not None and obj.type == "MESH" and obj.mode == "OBJECT", "Select one mesh in Object Mode (convert hair curves to mesh first)")
    mesh = obj.data
    require(not obj.modifiers and mesh.shape_keys is None and obj.animation_data is None, "Apply modifiers and use a static mesh without shape keys or animation")
    require(len(mesh.uv_layers) == 1, "Exactly one real mesh UV layer is required")
    require(mesh.polygons and mesh.loops, "Mesh must contain polygon corners")
    require(all(slot.link == "DATA" for slot in obj.material_slots), "Object-linked material slots are unsupported")
    uv = mesh.uv_layers[0]
    require(uv.active_render and mesh.uv_layers.active == uv, "The mesh's UV layer must be active for rendering")
    plans = {}
    for poly in mesh.polygons:
        i = poly.material_index
        require(i < len(mesh.materials), "Polygon has an invalid material slot")
        if i not in plans:
            plans[i] = material_plan(mesh.materials[i], uv.name)
        spec = plans[i][0]
        for k in poly.loop_indices:
            point = uv.data[k].uv
            require(all(math.isfinite(n) for n in point) and all(math.isfinite(n) and abs(n) <= 1e6 for n in uv_transform(point, spec)), "UV is non-finite or outside the safe numeric range")
    require(len(plans) == len(mesh.materials), "Remove unused material slots before making an export copy")
    return plans


def make_copy(obj, collection=None):
    """Preflight source; create only an independent mesh and material copy. Never alter source images."""
    plans = analyze(obj)
    if collection is None:
        collection = bpy.context.collection
    clone = obj.copy()
    clone.name = obj.name + "_AtlasUV"
    clone.data = obj.data.copy()
    mats = []
    try:
        uv = clone.data.uv_layers[0]
        for poly in clone.data.polygons:
            spec = plans[poly.material_index][0]
            for k in poly.loop_indices:
                uv.data[k].uv = uv_transform(uv.data[k].uv, spec)
        for idx, (_, replacements) in plans.items():
            mat = clone.data.materials[idx].copy()
            mats.append(mat)
            mat.name = clone.data.materials[idx].name + "_AtlasUV"
            clone.data.materials[idx] = mat
            tree = mat.node_tree
            for image_name, mapping_name in replacements:
                image, mapping = tree.nodes[image_name], tree.nodes[mapping_name]
                src = mapping.inputs["Vector"].links[0].from_socket
                tree.links.remove(image.inputs["Vector"].links[0])
                tree.links.new(src, image.inputs["Vector"])
            for mapping_name in {name for _, name in replacements}:
                tree.nodes.remove(tree.nodes[mapping_name])
        clone.data.update()
        collection.objects.link(clone)
        return clone
    except Exception:
        mesh = clone.data
        bpy.data.objects.remove(clone, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        for mat in mats:
            if mat.users == 0:
                bpy.data.materials.remove(mat)
        raise


class OBJECT_OT_atlas_uv_copy(bpy.types.Operator):
    bl_idname = "object.atlas_uv_copy"
    bl_label = "Make Atlas UV Export Copy"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and len(context.selected_objects) == 1 and context.active_object is not None and context.active_object.type == "MESH" and context.active_object in context.selected_objects

    def execute(self, context):
        try:
            clone = make_copy(context.active_object, context.collection)
        except Unsupported as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        for selected in context.selected_objects:
            selected.select_set(False)
        clone.select_set(True)
        context.view_layer.objects.active = clone
        self.report({"INFO"}, "Export copy selected. Original mesh/materials/atlas retained.")
        return {"FINISHED"}


def menu(self, context):
    self.layout.operator(OBJECT_OT_atlas_uv_copy.bl_idname)


def register():
    bpy.utils.register_class(OBJECT_OT_atlas_uv_copy)
    bpy.types.VIEW3D_MT_object.append(menu)


def unregister():
    bpy.types.VIEW3D_MT_object.remove(menu)
    bpy.utils.unregister_class(OBJECT_OT_atlas_uv_copy)
