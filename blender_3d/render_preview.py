"""เรนเดอร์พรีวิว 4 มุมด้วย Blender headless — รันผ่าน blender --background --python.

ใช้: blender --background --python render_preview.py -- --glb in.glb --out PREFIX [--size 512]
ได้ PREFIX_0.png..PREFIX_3.png (มุม 0/90/180/270) พิมพ์ `GENJAB_JSON {...}` ตอนจบ.
EEVEE พัง fallback ไป CYCLES (CPU samples ต่ำ) ให้เองทีละมุม.
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector


def _args():
    d = {"size": "512"}
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv):
            d[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    if "glb" not in d or "out" not in d:
        raise SystemExit("need --glb IN --out PREFIX")
    return d


def _fix_vertex_color_material(obj):
    """GLB แบบ vertex-color (TripoSR ไม่ bake) — ต่อ color attribute เข้า Base Color ถ้ายังไม่ต่อ."""
    me = obj.data
    if not (me and me.color_attributes):
        return
    layer = me.color_attributes.active_color
    if layer is None:
        return
    for slot in obj.material_slots:
        mat = slot.material
        if not mat or not mat.use_nodes:
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None or bsdf.inputs["Base Color"].is_linked:
            continue
        attr = mat.node_tree.nodes.new("ShaderNodeVertexColor")
        attr.layer_name = layer.name
        mat.node_tree.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])


def _render_one(scene, engine):
    scene.render.engine = engine
    if engine == "CYCLES":
        scene.cycles.samples = 24
        scene.cycles.device = "CPU"
    bpy.ops.render.render(write_still=True)


def main():
    a = _args()
    size = max(128, int(a["size"]))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    r = bpy.ops.import_scene.gltf(filepath=a["glb"])
    if "FINISHED" not in r:
        print("GENJAB_JSON " + json.dumps({"ok": False, "error": "import glb failed"}))
        raise SystemExit(1)
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not objs:
        print("GENJAB_JSON " + json.dumps({"ok": False, "error": "no mesh in glb"}))
        raise SystemExit(1)
    obj = max(objs, key=lambda o: len(o.data.vertices))
    # จัดกลาง + สเกลให้ด้านยาว ~2 หน่วย
    xs = [obj.matrix_world @ v.co for v in obj.data.vertices]
    cx = sum((v.x for v in xs), 0.0) / len(xs)
    cy = sum((v.y for v in xs), 0.0) / len(xs)
    cz = sum((v.z for v in xs), 0.0) / len(xs)
    obj.location -= Vector((cx, cy, cz))
    dims = obj.dimensions
    s = 2.0 / (max(dims) or 1.0)
    obj.scale = (s, s, s)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.transform_apply(location=True, scale=True)
    _fix_vertex_color_material(obj)
    scene = bpy.context.scene
    scene.render.resolution_x = size
    scene.render.resolution_y = size
    scene.render.film_transparent = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.07, 0.07, 0.08, 1.0)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 1.0
    # สตูดิโอ 3 ดวง
    for name, energy, loc, rot in (
            ("Key", 60.0, (3.0, -3.0, 4.0), (0.9, 0.0, 0.8)),
            ("Fill", 25.0, (-3.5, -1.5, 2.0), (1.1, 0.0, -0.9)),
            ("Rim", 40.0, (0.0, 3.5, 3.0), (0.9, 0.0, 3.1))):
        bpy.ops.object.light_add(type="AREA", location=loc, rotation=rot)
        lamp = bpy.context.object
        lamp.name = name
        lamp.data.energy = energy
        lamp.data.size = 3.0
    bpy.ops.object.camera_add(location=(0.0, -4.5, 1.6))
    cam = bpy.context.object
    scene.camera = cam
    tr = cam.constraints.new("TRACK_TO")
    tr.target = obj
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"
    scene.render.image_settings.file_format = "PNG"
    files, engines = [], []
    for i in range(4):
        ang = math.radians(90.0 * i)
        cam.location = (4.5 * math.sin(ang), -4.5 * math.cos(ang), 1.6)
        bpy.context.view_layer.update()
        scene.render.filepath = "%s_%d.png" % (a["out"], i)
        try:
            _render_one(scene, "BLENDER_EEVEE")
            engines.append("eevee")
        except Exception:  # noqa: BLE001
            _render_one(scene, "CYCLES")
            engines.append("cycles")
        files.append(scene.render.filepath)
    print("GENJAB_JSON " + json.dumps({"ok": True, "result": {"files": files, "engines": engines}}))


try:
    main()
except SystemExit:
    raise
except Exception as e:  # noqa: BLE001 — ให้ caller ได้ JSON เสมอ ไม่ใช่ traceback ล้วน
    import traceback
    print("GENJAB_JSON " + json.dumps(
        {"ok": False, "error": "%s: %s" % (type(e).__name__, str(e)[:300])}))
    traceback.print_exc()
    raise SystemExit(1)
