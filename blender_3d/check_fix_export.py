"""ตรวจ/ซ่อม/export โมเดล 3D ด้วย Blender headless — รันผ่าน blender --background --python.

ใช้: blender --background --python check_fix_export.py -- --glb in.glb --outdir DIR [--size-mm 100]
พิมพ์ `GENJAB_JSON {...}` บรรทัดเดียวตอนจบให้ local3d_gen.py อ่าน (exit 0 = สำเร็จ).
"""
import json
import os
import sys

import bpy


def _args():
    d = {"size-mm": "100"}
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    i = 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv):
            d[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    if "glb" not in d or "outdir" not in d:
        raise SystemExit("need --glb IN --outdir DIR")
    return d


def _mesh_stats(obj):
    import bmesh
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    xs = [v.co.x for v in bm.verts] or [0.0]
    ys = [v.co.y for v in bm.verts] or [0.0]
    zs = [v.co.z for v in bm.verts] or [0.0]
    st = {
        "verts": len(bm.verts),
        "faces": len(bm.faces),
        "bbox": [max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)],
        "nonmanifold_edges": sum(1 for e in bm.edges if not e.is_manifold),
        "hole_edges": sum(1 for e in bm.edges if e.is_boundary),
        "loose_verts": sum(1 for v in bm.verts if not v.link_faces),
    }
    bm.free()
    return st


def _repair(obj):
    import bmesh
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    before = len(bm.verts)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bm.verts.ensure_lookup_table()
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return {"merged_verts": before - len(me.vertices)}


def main():
    a = _args()
    size_mm = max(1.0, float(a["size-mm"]))
    os.makedirs(a["outdir"], exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    r = bpy.ops.import_scene.gltf(filepath=a["glb"])
    if "FINISHED" not in r:
        print("GENJAB_JSON " + json.dumps({"ok": False, "error": "import glb failed"}))
        raise SystemExit(1)
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not objs:
        print("GENJAB_JSON " + json.dumps({"ok": False, "error": "no mesh in glb"}))
        raise SystemExit(1)
    bpy.context.view_layer.objects.active = objs[0]
    for o in objs:
        o.select_set(True)
    if len(objs) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    pre = _mesh_stats(obj)
    fix = _repair(obj)
    post = _mesh_stats(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    glb_out = os.path.join(a["outdir"], "model.glb")
    bpy.ops.export_scene.gltf(filepath=glb_out, export_format="GLB", use_selection=True)
    maxd = max(post["bbox"]) or 1.0
    obj.scale = (size_mm / 1000.0 / maxd,) * 3
    bpy.ops.object.transform_apply(scale=True)
    stl_out = os.path.join(a["outdir"], "model_print.stl")
    bpy.ops.wm.stl_export(filepath=stl_out)
    out = {"ok": True, "result": {
        "before": pre, "repair": fix, "after": post,
        "print_mm": [round(v / maxd * size_mm, 2) for v in post["bbox"]],
        "watertight": post["hole_edges"] == 0 and post["nonmanifold_edges"] == 0,
        "files": {"glb": glb_out, "stl": stl_out},
    }}
    print("GENJAB_JSON " + json.dumps(out))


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
