"""Display-only caches. CAD validation always uses the unmodified solids."""
import math

import numpy as np
from PIL import ImageColor


def triangles(faces):
    # Keep the original polygon perimeter for wire display.
    if not faces:
        return np.empty((0, 3), dtype=np.int32)
    if all(len(f) == 3 for f in faces):
        return np.asarray(faces, dtype=np.int32)
    return np.array([(f[0], a, b) for f in faces for a, b in zip(f[1:], f[2:])],
                    dtype=np.int32).reshape(-1, 3)


def cluster(vertices, faces):
    """Collapse nearby vertices for a temporary orbit surface only."""
    if len(faces) <= 9000:
        return faces
    lo = vertices.min(axis=0)
    span = np.maximum(vertices.max(axis=0)-lo, 1.e-8)
    for resolution in (48, 30, 18, 12):
        xyz = np.floor((vertices-lo)*(resolution/span)).astype(np.int64)
        keys = xyz @ np.array([1, 64, 4096])
        _, first, lookup = np.unique(keys, return_index=True, return_inverse=True)
        simple = lookup.reshape(-1)[faces]
        a, b, c = simple.T
        simple = simple[(a != b) & (a != c) & (b != c)]
        if len(simple) <= 9000:
            break
    if not len(simple):
        return faces
    return first[simple]


class DisplayMesh:
    def __init__(self, vertices, edges, faces):
        self.xyz = np.asarray(vertices, dtype=float)
        self.faces = triangles(faces)
        wire, links = np.unique(np.asarray(edges, dtype=np.int32).reshape(-1), return_inverse=True)
        self.wire = self.xyz[wire]
        self.links = links.reshape(-1, 2)
        self.motion = None

    def project(self, view, width, height, scale, interactive):
        if (view.mode.get() == "Wireframe" or not len(self.faces)) and len(self.links):
            xyz = self.wire
        else:
            xyz = self.xyz
        cy, sy = math.cos(view.yaw), math.sin(view.yaw)
        cp, sp = math.cos(view.pitch), math.sin(view.pitch)
        transform = np.array([[cy,-sy,0], [sy*sp,cy*sp,-cp], [sy*cp,cy*cp,sp]])*scale
        x, y = view._fit_offset
        center = (width/2 + view.pan_x-x*scale, height/2 + view.pan_y+y*scale, 0.)
        return np.einsum('ij,kj->ik', xyz-view.center, transform) + center

    def draw(self, view, pen, points, left, top, factor, palette, interactive):
        mode = view.mode.get()
        xy = (points[:, :2] - (left, top))*factor
        if mode != "Wireframe" and len(self.faces):
            faces = self.faces
            if interactive:
                if self.motion is None:
                    self.motion = cluster(self.xyz, self.faces)
                faces = self.motion
            a, b, c = points[faces].transpose(1, 0, 2)
            normal = np.cross(b-a,c-a)
            light = np.einsum('ij,j->i', normal, [-.48,.64,.6])
            light *= np.where(normal[:,2] >= 0, 1., -1.)
            light /= np.maximum(1.e-12, np.linalg.norm(normal, axis=1))
            light = np.clip(light, 0, 1)
            shade = (48+148*light+35*light**12).astype(np.uint8)
            order = np.argsort(a[:,2]+b[:,2]+c[:,2], kind='stable')
            colors = [(i,i+9,i+17) for i in range(239)]
            polygons = xy[faces[order]].reshape(-1,6)
            # Batch the numeric work. Pillow receives only pixel coordinates.
            for offset in range(0,len(order),8192):
                rows = slice(offset,offset+8192)
                for polygon, color in zip(polygons[rows].tolist(),shade[order[rows]].tolist()):
                    pen.polygon(polygon,fill=colors[color])
        if mode != "Surface" or not len(self.faces):
            color = ImageColor.getrgb(palette["wire"])
            if mode == "Both" and len(self.faces):
                paths = xy.tolist()
                for path in view._paths:
                    pen.line([tuple(paths[i]) for i in path],fill=color,width=factor)
            else:
                for pair in xy[self.links].reshape(-1,4).tolist():
                    pen.line(pair, fill=color, width=factor)
