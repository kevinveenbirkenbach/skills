from __future__ import annotations

import json
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

TEXTURE_EDGE = 1024
IMAGE_QUALITY = 80
LAMP_SHARE = 0.35
RED_SHARE = 0.2
LAMP_COLOUR = "#D5944B"
PAINT_COLOUR = "#674733"


def linear(colour: str) -> tuple[float, float, float]:
    """Args:
        colour: an sRGB hex colour of the style guide's palette.

    Returns:
        The colour as linear RGB, the space Blender's material inputs take.
    """
    channels = [int(colour[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    return tuple(value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels)


def encoded(colour: str) -> tuple[float, float, float]:
    return tuple(int(colour[index:index + 2], 16) / 255 for index in (1, 3, 5))


def reset() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def load(path: str) -> list:
    """Args:
        path: a GLB file.

    Returns:
        The objects the import added to the scene.
    """
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    return [one for one in bpy.data.objects if one not in before]


def drop(objects: list) -> None:
    for one in objects:
        bpy.data.objects.remove(one, do_unlink=True)


def meshes() -> list:
    return [one for one in bpy.data.objects if one.type == "MESH"]


def bounds(objects: list) -> tuple[Vector, Vector]:
    """Args:
        objects: mesh objects of the scene.

    Returns:
        (lowest, highest) corner of the world-space box around their
        evaluated vertices, so a skinned mesh counts in its current pose.
    """
    graph = bpy.context.evaluated_depsgraph_get()
    points = []
    for one in objects:
        evaluated = one.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        points.extend(one.matrix_world @ vertex.co for vertex in mesh.vertices)
        evaluated.to_mesh_clear()
    low = Vector(tuple(min(point[axis] for point in points) for axis in range(3)))
    high = Vector(tuple(max(point[axis] for point in points) for axis in range(3)))
    return low, high


def factor(low: Vector, high: Vector, axis: str, metres: float) -> float:
    """Args:
        low: lowest corner of the model's box, Z up.
        high: highest corner.
        axis: "height" binds the vertical extent, "length" the longer
            horizontal side.
        metres: the size the binding side gets.

    Returns:
        The uniform scale that gives the binding side its size.
    """
    extent = high - low
    measured = extent.z if axis == "height" else max(extent.x, extent.y)
    return metres / measured


def texels(image) -> np.ndarray:
    """Returns:
        The image's pixels as an array of rows (bottom row first, the
        order UV v runs in), RGBA in the image's own colour encoding.
    """
    width, height = image.size
    flat = np.empty(width * height * 4, np.float32)
    image.pixels.foreach_get(flat)
    return flat.reshape(height, width, 4)


def hue_saturation(pixels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Returns:
        (hue in degrees, saturation, value) of every pixel.
    """
    red, green, blue = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    top = pixels[..., :3].max(-1)
    bottom = pixels[..., :3].min(-1)
    saturation = np.where(top > 0, (top - bottom) / np.maximum(top, 1e-6), 0)
    hue = np.degrees(np.arctan2(np.sqrt(3) * (green - blue), 2 * red - green - blue)) % 360
    return hue, saturation, top


def lamp_mask(pixels: np.ndarray) -> np.ndarray:
    hue, saturation, _ = hue_saturation(pixels)
    return (pixels[..., 0] >= 0.8) & (saturation >= 0.45) & (hue >= 14) & (hue <= 56)


def red_mask(pixels: np.ndarray) -> np.ndarray:
    hue, saturation, value = hue_saturation(pixels)
    return ((hue < 12) | (hue > 345)) & (saturation > 0.5) & (value > 0.35)


def base_image(one):
    """Returns:
        The image of the object's first material's base-colour texture, None
        when it has none.
    """
    material = one.active_material
    if material is None or material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            links = node.inputs["Base Color"].links
            if links and links[0].from_node.type == "TEX_IMAGE":
                return links[0].from_node.image
    return None


def shares(one, mask: np.ndarray) -> list[float]:
    """Args:
        one: a mesh object with a UV map.
        mask: a texel mask of its base texture, rows bottom first.

    Returns:
        Per polygon, the share of the texels inside its UV triangles that
        the mask holds.
    """
    height, width = mask.shape
    uv = one.data.uv_layers.active.data
    found = []
    for polygon in one.data.polygons:
        corners = [uv[index].uv for index in polygon.loop_indices]
        inside = total = 0
        for third in range(1, len(corners) - 1):
            a, b, c = (np.array((corner[0] * width, corner[1] * height)) for corner in (corners[0], corners[third], corners[third + 1]))
            left, right = int(max(min(a[0], b[0], c[0]), 0)), int(min(max(a[0], b[0], c[0]) + 1, width))
            low, high = int(max(min(a[1], b[1], c[1]), 0)), int(min(max(a[1], b[1], c[1]) + 1, height))
            if right <= left or high <= low:
                continue
            xs, ys = np.meshgrid(np.arange(left, right) + 0.5, np.arange(low, high) + 0.5)
            area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(area) < 1e-9:
                continue
            w1 = ((b[0] - xs) * (c[1] - ys) - (c[0] - xs) * (b[1] - ys)) / area
            w2 = ((c[0] - xs) * (a[1] - ys) - (a[0] - xs) * (c[1] - ys)) / area
            hit = (w1 >= 0) & (w2 >= 0) & (w1 + w2 <= 1)
            inside += int(mask[low:high, left:right][hit].sum())
            total += int(hit.sum())
        found.append(inside / total if total else 0.0)
    return found


def separate(one, polygons: list[int], name: str):
    """Args:
        one: a mesh object.
        polygons: indices of the polygons to move out.
        name: the new object's and mesh's name.

    Returns:
        The new object that holds those polygons; one keeps the rest.
    """
    bpy.ops.object.select_all(action="DESELECT")
    one.select_set(True)
    bpy.context.view_layer.objects.active = one
    wanted = set(polygons)
    bpy.ops.object.mode_set(mode="EDIT")
    edited = bmesh.from_edit_mesh(one.data)
    for element in (*edited.verts, *edited.edges, *edited.faces):
        element.select_set(False)
    for face in edited.faces:
        face.select_set(face.index in wanted)
    edited.select_flush_mode()
    bmesh.update_edit_mesh(one.data)
    bpy.ops.mesh.separate(type="SELECTED")
    bpy.ops.object.mode_set(mode="OBJECT")
    made = next(other for other in bpy.context.selected_objects if other is not one)
    made.name = name
    made.data.name = name
    return made


def glowing(material, name: str):
    """Returns:
        A copy of the material that glows in the lamp colour of the palette.
    """
    copy = material.copy()
    copy.name = name
    node = next(node for node in copy.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    node.inputs["Emission Color"].default_value = (*linear(LAMP_COLOUR), 1.0)
    node.inputs["Emission Strength"].default_value = 1.0
    return copy


def plain(name: str, colour: str):
    material = bpy.data.materials.new(name)
    node = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    node.inputs["Base Color"].default_value = (*linear(colour), 1.0)
    node.inputs["Roughness"].default_value = 1.0
    return material


def cut_lamps(one) -> int:
    """Returns:
        How many lamp meshes were cut: the polygons whose texels are mostly
        lit lamp colours move to one mesh lamp-0 with a glowing material.
    """
    image = base_image(one)
    if image is None:
        return 0
    found = [index for index, share in enumerate(shares(one, lamp_mask(texels(image)))) if share >= LAMP_SHARE]
    if not found or len(found) == len(one.data.polygons):
        return 0
    lamp = separate(one, found, "lamp-0")
    lamp.data.materials[0] = glowing(lamp.data.materials[0], "lamp")
    return 1


def paint_out_red(one) -> int:
    """Returns:
        How many polygons took the plain wood material: those mostly in the
        signal red the island's angle pictures put on the customs gate. The
        red texels left on other polygons are painted wood as well.
    """
    image = base_image(one)
    pixels = texels(image)
    mask = red_mask(pixels)
    found = [index for index, share in enumerate(shares(one, mask)) if share >= RED_SHARE]
    pixels[mask, :3] = encoded(PAINT_COLOUR)
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    one.data.materials.append(plain("paint", PAINT_COLOUR))
    slot = len(one.data.materials) - 1
    for index in found:
        one.data.polygons[index].material_index = slot
    return len(found)


def shrink_textures() -> None:
    for image in bpy.data.images:
        width, height = image.size
        if max(width, height) > TEXTURE_EDGE:
            scale = TEXTURE_EDGE / max(width, height)
            image.scale(max(1, round(width * scale)), max(1, round(height * scale)))


def triangles() -> int:
    return sum(len(polygon.vertices) - 2 for one in meshes() for polygon in one.data.polygons)


def reduce(budget: int) -> None:
    """Args:
        budget: the triangle budget of the model's class (408 decision 4).
    """
    count = triangles()
    if count <= budget:
        return
    for one in meshes():
        bpy.context.view_layer.objects.active = one
        modifier = one.modifiers.new("reduce", "DECIMATE")
        modifier.ratio = budget / count * 0.98
        bpy.ops.object.modifier_apply(modifier=modifier.name)


def export(path: str, animated: bool) -> None:
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", export_image_format="JPEG", export_image_quality=IMAGE_QUALITY, export_yup=True, export_tangents=False,
                              export_animations=animated, export_animation_mode="NLA_TRACKS", export_skins=animated, export_unused_images=False)


def static(job: dict) -> dict:
    """Args:
        job: {name, source, out, axis, metres, budget, lamps, paint_red}.

    Returns:
        What processing cut: {lamps, painted}.
    """
    reset()
    drop([one for one in load(job["source"]) if one.type != "MESH"])
    parts = meshes()
    parts[0].name = parts[0].data.name = "body"
    bpy.ops.object.select_all(action="DESELECT")
    for one in parts:
        one.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    low, high = bounds(parts)
    scale = factor(low, high, job["axis"], job["metres"])
    centre = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    for one in parts:
        one.data.transform(Matrix.Diagonal((scale, scale, scale, 1.0)) @ Matrix.Translation(-centre))
    shrink_textures()
    reduce(job["budget"])
    painted = paint_out_red(parts[0]) if job["paint_red"] else 0
    lamps = cut_lamps(parts[0]) if job["lamps"] else 0
    export(job["out"], False)
    return {"lamps": lamps, "painted": painted}


def figure(job: dict) -> dict:
    """Args:
        job: {name, clips: {clip: source}, out, metres, budget}; every clip
            file holds the same mesh on the same skeleton with one action.

    Returns:
        The clips merged, in track order.
    """
    reset()
    order = list(job["clips"])
    added = load(job["clips"][order[0]])
    rig = next(one for one in added if one.type == "ARMATURE")
    drop([one for one in added if one.type == "MESH" and one.parent is not rig])
    body = next(one for one in added if one.type == "MESH" and one.parent is rig)
    body.name = body.data.name = "body"
    rig.data.pose_position = "REST"
    low, high = bounds([body])
    rig.scale = rig.scale * (job["metres"] / (high.z - low.z))
    bpy.context.view_layer.update()
    low, high = bounds([body])
    rig.location = rig.location - Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    bpy.context.view_layer.update()
    actions = {order[0]: rig.animation_data.action}
    for clip in order[1:]:
        other = load(job["clips"][clip])
        actions[clip] = next(one for one in other if one.type == "ARMATURE").animation_data.action
        drop(other)
    rig.animation_data.action = None
    for track in list(rig.animation_data.nla_tracks):
        rig.animation_data.nla_tracks.remove(track)
    for clip in order:
        action = actions[clip]
        action.name = clip
        action.use_fake_user = True
        track = rig.animation_data.nla_tracks.new()
        track.name = clip
        strip = track.strips.new(clip, int(action.frame_range[0]), action)
        strip.action_slot = action.slots[0]
    bpy.data.orphans_purge(do_recursive=True)
    shrink_textures()
    reduce(job["budget"])
    rig.data.pose_position = "POSE"
    export(job["out"], True)
    return {"clips": order}


def main() -> int:
    jobs = json.loads(sys.stdin.read())
    for job in jobs:
        done = figure(job) if "clips" in job else static(job)
        print("MODEL " + json.dumps({"name": job["name"], **done}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
