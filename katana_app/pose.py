"""Captured operating collective applied rigidly about a straight root axis."""
import math


def collective_angle(operating_point):
    from .model import finite
    return finite(operating_point.collective_deg if operating_point is not None else 0, "Collective", -60, 60)


def root_axis(project):
    root=project.stations[0]
    return root.sweep_mm+(project.twist_axis_fraction-.25)*root.chord_mm, root.dihedral_mm


def pitch_point(project, point, collective_deg):
    if collective_deg == 0:
        return point
    ax,az=root_axis(project)
    x,y,z=point
    cs,sn=math.cos(math.radians(collective_deg)),math.sin(math.radians(collective_deg))
    return ax+(x-ax)*cs+(z-az)*sn, y, az-(x-ax)*sn+(z-az)*cs


def pitch_entities(occ, project, entities, collective_deg):
    if collective_deg:
        ax,az=root_axis(project)
        occ.rotate(entities,ax,0,az,0,1,0,math.radians(collective_deg))


def cad_pose_hash(project, operating_point=None):
    from .model import fingerprint
    return fingerprint({"geometry_hash":project.geometry_hash(),"collective_deg":collective_angle(operating_point),"pose_revision":1})
