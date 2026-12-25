"""Rigid transforms from neutral assembly STEP coordinates to one closed pose."""
import math

from .linked_head import radial
from .motion import mechanism, _control
from .pose import root_axis
from .swashplate import TailSlider


def rigid(rotation=None, origin=None, target=None):
    import numpy as np
    m = np.eye(4)
    if rotation is not None:
        m[:3,:3] = rotation
    if origin is not None:
        m[:3,3] = np.asarray(origin if target is None else target)-m[:3,:3]@origin
    return m


def turn(axis, angle_deg):
    import numpy as np
    from scipy.spatial.transform import Rotation
    return Rotation.from_rotvec(np.asarray(axis)*math.radians(angle_deg)).as_matrix()


def point(matrix, xyz):
    return matrix[:3,:3]@xyz+matrix[:3,3]


def link_pose(a,b,c,d):
    """Map a to c and b to d with minimal additional twist."""
    import numpy as np
    old,new = np.subtract(b,a),np.subtract(d,c)
    length = np.linalg.norm(old)
    if length < 1.e-7 or abs(length-np.linalg.norm(new)) > 1.e-5:
        raise ValueError("Unresolved rigid link length.")
    u,v = old/length,new/np.linalg.norm(new)
    w = np.cross(u,v)
    if u@v < -.99999999:
        raise ValueError("Unresolved link reversal.")
    skew = np.array([[0,-w[2],w[1]],[w[2],0,-w[0]],[-w[1],w[0],0]])
    return rigid(np.eye(3)+skew+skew@skew/(1+u@v),a,c)


def scissors(project, poses, rotor, plate):
    """Intersect two rigid arm spheres, choosing the outboard knee branch."""
    import numpy as np
    p = project.swashplate.plate
    high = -project.swashplate.drop_mm+p.spacing_mm/2
    for suffix in ("","-opposite"):
        angle = project.azimuth_deg+p.pitch_phase_deg+180/p.pitch_count+(180 if suffix else 0)
        def at(r,z):
            return np.asarray(radial(angle,r,z))
        bottom = at(p.outer_mm/2+5,high)
        top = at(11,high+.72*p.upper_link_mm)
        knee = at(p.outer_mm/2+10,high+.44*p.upper_link_mm)
        x,y = point(plate,bottom),point(rotor,top)
        l,h = np.linalg.norm(bottom-knee),np.linalg.norm(top-knee)
        distance = np.linalg.norm(x-y)
        if not abs(l-h) < distance < l+h:
            raise ValueError("Scissor linkage cannot reach the tilted plate.")
        axis = (y-x)/distance
        along = (l*l-h*h+distance*distance)/(2*distance)
        center = x+along*axis
        out = point(rotor,knee)-center
        out -= axis*(out@axis)
        if np.linalg.norm(out) < 1.e-7:
            raise ValueError("Ambiguous scissor knee.")
        joint = center+math.sqrt(max(0.,l*l-along*along))*out/np.linalg.norm(out)
        poses["plate-pivot"+suffix] = plate
        poses["collar-pivot"+suffix] = rotor
        for label,base,dest in (("lower-scissor",bottom,x),("upper-scissor",top,y)):
            poses[label+suffix] = link_pose(point(rotor,base),point(rotor,knee),dest,joint)@rotor
        poses["knee-pivot"+suffix] = poses["upper-scissor"+suffix]


def guide_capture(project,poses):
    """Signed center margin to the flat guide faces, including their open end."""
    import numpy as np
    from .cyclic_head import GUIDE_TOP_MM, GUIDE_FLOOR_MM, GUIDE_HALF_DEPTH_MM, GUIDE_BEVEL_MM
    p = project.swashplate.plate
    phi = p.servo_phase_deg+180.
    low = -project.swashplate.drop_mm-p.spacing_mm/2
    center = radial(phi,p.outer_mm/2+5,low)
    delta = point(poses["stationary-plate-and-control-balls"],center)-center
    dr = float(delta@np.asarray(radial(phi,1,0)))
    dx = float(delta@np.asarray(radial(phi,0,0,1)))
    dz = float(delta[2])
    return min(GUIDE_TOP_MM-dz, dz-GUIDE_FLOOR_MM-.8-3.,
               GUIDE_HALF_DEPTH_MM-GUIDE_BEVEL_MM-abs(dr),p.guide_gap_mm+.65-abs(dx))


def transforms(project,row):
    """Map every named body explicitly. Missing and extra IDs fail the study."""
    import numpy as np
    p = mechanism(project)
    drop = project.swashplate.drop_mm
    tail = isinstance(p,TailSlider)
    spin = turn((0,0,1),row["azimuth_deg"]-project.azimuth_deg)
    rotor = rigid(spin)
    fixed = rigid()
    slide = rigid(None,(0,0,0),(0,0,row["travel_mm"]))
    if tail:
        poses = {"tail-shaft":rotor,"hub-and-forks":rotor,"rotating-slider":slide@rotor,
                 "slider-bearing":slide,"stationary-control-collar":slide}
        if project.hardware.travel_fit:
            poses["spindle-yoke"] = poses.pop("hub-and-forks")
        high = p.height_mm/2+3-drop
    else:
        r,t,_ = _control(p,drop,row["inputs"])
        lower = rigid(r,(0,0,-drop),t)
        upper = lower@rotor
        high,low = -drop+p.spacing_mm/2,-drop-p.spacing_mm/2
        poses = {"mast":rotor,"spindle-yoke":rotor,"drive-collar":rotor,
                 "gimbal-ball":slide,"rotating-plate-and-pitch-balls":upper,
                 "stationary-plate-and-control-balls":lower,"bearing-envelope":lower,
                 "control-base-and-anti-rotation-guide":fixed,"mast-support-bearing":fixed,
                 "bearing-retainer":lower}
        for i,command in enumerate(row["inputs"],1):
            phi = p.servo_phase_deg+120*(i-1)
            pivot = radial(phi,p.servo_pcd_mm/2,low-p.lower_link_mm,p.servo_arm_mm)
            poses[f"servo-arm-{i}"] = rigid(turn(radial(phi,1,0),command),pivot)
            poses[f"servo-housing-{i}"] = fixed
            poses[f"retainer-screw-{i}"] = lower
            poses[f"servo-mounting-bolt-{2*i-1}"] = fixed
            poses[f"servo-mounting-bolt-{2*i}"] = fixed
        scissors(project,poses,rotor,upper)

    x,z = root_axis(project)
    cone = math.radians(project.precone_deg)
    prefix = "tail-" if tail else ""
    for i,pitch in enumerate(row["pitch_deg"],1):
        angle = project.azimuth_deg+(i-1)*360/p.pitch_count
        pivot = radial(angle,project.root_offset_mm-z*math.sin(cone),z*math.cos(cone),x)
        axis = radial(angle,math.cos(cone),math.sin(cone))
        blade = rotor@rigid(turn(axis,pitch),pivot)
        poses[f"blade-{i}"] = poses[f"{prefix}pitch-horn-{i}"] = blade
        fixed_fork = tail and not project.hardware.travel_fit
        poses[f"retention-pin-{i}"] = rotor if fixed_fork else blade
        if not fixed_fork:
            poses[f"blade-grip-{i}"] = blade
        if project.hardware.stop_deg:
            poses[f"journal-bushing-{i}"] = poses[f"pin-keeper-{i}"] = blade
            poses[f"spindle-stop-{i}"] = rotor
    for rod in row["rods"]:
        kind,idx = rod["name"].lower().split()
        i = int(idx)-1
        if kind=="pitch":
            angle = project.azimuth_deg+p.pitch_phase_deg+i*360/p.pitch_count
            length = p.link_length(project,drop) if tail else p.upper_link_mm
            a,b = [radial(angle,p.pitch_pcd_mm/2,h) for h in (high,high+length)]
            pose = link_pose(point(rotor,a),point(rotor,b),rod["start_mm"],rod["end_mm"])@rotor
            poses[f"{prefix}pitch-link-{idx}"] = pose
        else:
            phi = p.servo_phase_deg+i*120
            a,b = [radial(phi,p.servo_pcd_mm/2,h) for h in (low-p.lower_link_mm,low)]
            poses[f"control-link-{idx}"] = link_pose(a,b,rod["start_mm"],rod["end_mm"])
    return poses
