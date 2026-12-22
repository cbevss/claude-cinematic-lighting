"""A procedural still life for testing rigs: a glossy bottle, a matte sphere and a chrome sphere. Needs bpy.

The matte sphere shows key direction and ratio; the chrome sphere shows where
every source sits and how large it looks, the same job as the grey and chrome
balls shot on a film set.
"""
from __future__ import annotations

import math

import bpy

BOTTLE_PROFILE = (  # (radius, height) in metres, bottom to top
    (0.0, 0.0), (0.056, 0.0), (0.062, 0.006), (0.062, 0.168), (0.058, 0.184), (0.024, 0.214),
    (0.021, 0.224), (0.021, 0.236),
)
CAP_PROFILE = ((0.0, 0.232), (0.025, 0.232), (0.025, 0.268), (0.022, 0.272), (0.0, 0.272))


def _material(name, color, roughness, metallic=0.0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metallic
    return material


def _lathe(name, profile, material, location, segments=96):
    vertices, faces = [], []
    for radius, height in profile:
        for i in range(segments):
            angle = 2.0 * math.pi * i / segments
            vertices.append((radius * math.cos(angle), radius * math.sin(angle), height))
    for ring in range(len(profile) - 1):
        for i in range(segments):
            a, b = ring * segments + i, ring * segments + (i + 1) % segments
            faces.append((a, b, b + segments, a + segments))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.set_sharp_from_angle(angle=math.radians(40.0))
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _sphere(name, radius, location, material):
    profile = [(radius * math.sin(math.pi * i / 48), radius * (1.0 - math.cos(math.pi * i / 48))) for i in range(49)]
    return _lathe(name, profile, material, (location[0], location[1], location[2] - radius))


def build(width: int = 960, height: int = 540):
    """Empty the file, build the still life on the floor plane z = 0 and add a camera. Returns the subject objects."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    subject = [
        _lathe("Bottle", BOTTLE_PROFILE, _material("Glossy teal", (0.012, 0.11, 0.12), 0.12), (-0.04, 0.0, 0.0)),
        _lathe("Cap", CAP_PROFILE, _material("Brushed metal", (0.75, 0.66, 0.52), 0.32, 1.0), (-0.04, 0.0, 0.0)),
        _sphere("Matte", 0.055, (0.085, -0.03, 0.055), _material("Matte clay", (0.42, 0.36, 0.31), 0.85)),
        _sphere("Chrome", 0.028, (-0.14, -0.05, 0.028), _material("Chrome", (0.9, 0.9, 0.9), 0.02, 1.0)),
    ]
    camera = bpy.data.cameras.new("Camera")
    camera.lens = 70.0
    camera.sensor_width = 36.0
    obj = bpy.data.objects.new("Camera", camera)
    scene.collection.objects.link(obj)
    obj.location = (0.0, -1.15, 0.36)
    obj.rotation_euler = (math.radians(90.0 - 11.5), 0.0, 0.0)
    scene.camera = obj
    scene.render.resolution_x, scene.render.resolution_y = width, height
    bpy.context.view_layer.update()
    return subject
