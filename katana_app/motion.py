"""Rigid pitch linkage study. All dimensions and commands start at neutral CAD."""
from itertools import combinations
import math

from .linked_head import radial
from .pose import root_axis
from .swashplate import CyclicHead, TailSlider


def mechanism(project):
    p = project.swashplate.plate if project.swashplate else None
    if not project.hardware or not isinstance(p,(CyclicHead,TailSlider)):
        raise ValueError("Choose a mounted two-blade cyclic head or tail slider for the linkage study.")
    return p


def segment_distance(a,b,c,d):
    """Minimum over finite segments, including parallel and endpoint cases."""
    import numpy as np
    u,v,w = b-a,d-c,a-c
    A,B,C,D,E = u@u,u@v,v@v,u@w,v@w
    if min(A,C)<1.e-14:
        raise ValueError("Zero length motion link.")
    clamp = lambda x: max(0.,min(1.,x))
    uv = [(0,clamp(E/C)),(1,clamp((B+E)/C)),(clamp(-D/A),0),(clamp((B-D)/A),1)]
    det = A*C-B*B
    if det>1.e-12*A*C:
        s,t = (B*E-C*D)/det,(A*E-B*D)/det
        if 0<s<1 and 0<t<1:
            uv.append((s,t))
    return min(float(np.linalg.norm(w+s*u-t*v)) for s,t in uv)


def _pitch(origin,axis,tip,eye,length):
    """Invert the horn circle against the rod sphere on the neutral branch."""
    import numpy as np
    center = origin+axis*((tip-origin)@axis)
    u = tip-center
    v = np.cross(axis,u)
    w = center-eye
    a,b = w@u,w@v
    c = (length**2-w@w-u@u)/2
    amplitude = math.hypot(a,b)
    if amplitude<1.e-9 or abs(c)>amplitude+1.e-8:
        raise ValueError("Pitch rod cannot reach the horn.")
    shift = math.atan2(b,a)
    delta = math.acos(min(1.,max(-1.,c/amplitude)))
    theta = min((math.remainder(shift+s*delta,math.tau) for s in (-1,1)),key=abs)
    if abs(math.degrees(theta))>45:
        raise ValueError("Pitch outside the +/-45 degree study range.")
    point = center+math.cos(theta)*u+math.sin(theta)*v
    if abs(np.linalg.norm(point-eye)-length)>1.e-5:
        raise ValueError("Pitch link closure unresolved.")
    return math.degrees(theta),point


def _control(plate,drop,commands):
    import numpy as np
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation
    p = plate
    r,h,L = p.servo_pcd_mm/2,p.spacing_mm/2,p.servo_arm_mm
    base,lower = [],[]
    for i,command in enumerate(commands):
        phi = p.servo_phase_deg+120*i
        t = math.radians(command)
        base.append(radial(phi,r,-drop-h-p.lower_link_mm+L*math.sin(t),L*(1-math.cos(t))))
        lower.append(radial(phi,r,-h))
    base = np.array(base)
    def pose(x):
        return Rotation.from_rotvec([x[0],x[1],0]).as_matrix(),np.array([0.,0.,x[2]-drop])
    def ends(x):
        R,T = pose(x)
        return lower@R.T+T
    def error(x):
        return np.linalg.norm(ends(x)-base,axis=1)-p.lower_link_mm
    fit = least_squares(error,[0.,0.,0.],bounds=([-.6,-.6,-p.lower_link_mm],[.6,.6,p.lower_link_mm]),
                        ftol=1.e-12,xtol=1.e-12,gtol=1.e-12)
    if not fit.success or max(abs(error(fit.x)))>1.e-5 or math.hypot(*fit.x[:2])>math.radians(30):
        raise ValueError("Control rods cannot close within the 30 degree plate tilt study limit.")
    R,T = pose(fit.x)
    links = [(f"Control {i+1}",a,b,p.rod_diameter_mm/2,p.lower_link_mm)
             for i,(a,b) in enumerate(zip(base,ends(fit.x)))]
    return R,T,links


def study_options(values):
    """Capture only finite JSON scalars for the read-only assembly worker."""
    if not isinstance(values,dict) or set(values)-{"pair","surface_tolerance_mm"} != {"commands","steps","rod_limit_deg"}:
        raise ValueError("Enter motion commands, sample count and optional rod limit.")
    inputs,steps,limit = (values[key] for key in ("commands","steps","rod_limit_deg"))
    if (not isinstance(inputs,(list,tuple)) or len(inputs) not in (1,3)
            or any(type(x) not in (float,int) or not math.isfinite(x) for x in inputs)
            or type(steps) is not int or not 4<=steps<=72 or
            (limit is not None and (type(limit) not in (float,int) or not math.isfinite(limit)))):
        raise ValueError("Invalid motion inputs.")
    result = dict(commands=list(inputs),steps=steps,rod_limit_deg=limit)
    if "pair" in values or "surface_tolerance_mm" in values:
        result.update(_fit_options(values.get("pair"),values.get("surface_tolerance_mm",0.)))
    return result


def _fit_options(pair,tolerance):
    from .model import finite
    finite(tolerance,"Per-face tolerance",0.,1.)
    if pair is not None and (not isinstance(pair,(list,tuple)) or len(pair)!=2 or pair[0]==pair[1]
                             or any(not isinstance(k,str) or not k or len(k)>120 for k in pair)):
        raise ValueError("Choose two different component IDs.")
    return dict(pair=None if pair is None else list(pair),surface_tolerance_mm=tolerance)


def sweep(project, commands, steps=12, *, rod_limit_deg=None, solids=False, preview=False,
          pair=None, surface_tolerance_mm=0.):
    """Sweep signed travel and a full turn. Return explicit failures for unreachable poses."""
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("Install Katana tooling for motion studies.") from exc
    p = mechanism(project)
    _fit_options(pair,surface_tolerance_mm)
    if pair is not None and not solids:
        raise ValueError("Continuous pair checks require moving solids.")
    fit = None
    if project.hardware.stop_deg:
        from .spindle_service import allowance
        fit = allowance(project,surface_tolerance_mm)
    drop = project.swashplate.drop_mm
    tail = isinstance(p,TailSlider)
    if len(commands)!=(1 if tail else 3) or not all(math.isfinite(x) for x in commands):
        raise ValueError("Enter one finite slider travel in mm or three finite servo angles in degrees.")
    if not isinstance(steps,int) or not 4<=steps<=72 or max(map(abs,commands))>(100 if tail else 90):
        raise ValueError("Use 4 to 72 azimuth samples, servo travel within 90 degrees or slider travel within 100 mm.")
    if rod_limit_deg is not None and (not math.isfinite(rod_limit_deg) or not 0<=rod_limit_deg<=90):
        raise ValueError("Enter a permissible rod angle between 0 and 90 degrees.")
    mast = (p.shaft_mm if tail else p.mast_mm)/2
    height = p.height_mm/2+3 if tail else p.spacing_mm/2
    length = p.link_length(project,drop) if tail else p.upper_link_mm
    data = []
    for fraction in (0.,.5,1.,-.5,-1.):
        inputs = [fraction*x for x in commands]
        try:
            if tail:
                R,T,control = np.eye(3),np.array([0.,0.,-drop+inputs[0]]),[]
                if T[2]+height+1.5 >= -project.hub_thickness_mm/2:
                    raise ValueError("Slider reaches the hub plane.")
            else:
                R,T,control = _control(p,drop,inputs)
        except ValueError as exc:
            data.append(dict(fraction=fraction,inputs=inputs,status="unreachable",reason=str(exc)))
            continue
        for j in range(steps):
            az = project.azimuth_deg+360*j/steps
            row = dict(fraction=fraction,inputs=inputs,azimuth_deg=az,travel_mm=float(T[2]+drop),
                       tilt_deg=math.degrees(math.acos(min(1.,max(-1.,R[2,2])))))
            data.append(row)
            links = list(control)
            pitches = []
            for i in range(p.pitch_count):
                angle = az+i*360/p.pitch_count
                phi = angle+p.pitch_phase_deg
                tip = np.array(radial(phi,p.pitch_pcd_mm/2,height-drop+length))
                eye = R@radial(phi,p.pitch_pcd_mm/2,height)+T
                x,z = root_axis(project)
                cone = math.radians(project.precone_deg)
                pivot = np.array(radial(angle,project.root_offset_mm-z*math.sin(cone),z*math.cos(cone),x))
                axis = np.array(radial(angle,math.cos(cone),math.sin(cone)))
                try:
                    pitch,point = _pitch(pivot,axis,tip,eye,length)
                except ValueError as exc:
                    row.update(status="unreachable",reason=f"Blade {i+1}. {exc}")
                    break
                pitches.append(pitch)
                links.append((f"Pitch {i+1}",eye,point,.95 if tail else 1.15,length))
            else:
                span = 2*max(project.span_mm,drop+length+p.outer_mm)
                shaft = ("Mast",np.array([0.,0.,-span]),np.array([0.,0.,span]),mast,2*span)
                gap,a,b = min((segment_distance(x[1],x[2],y[1],y[2])-x[3]-y[3],x[0],y[0])
                              for x,y in combinations(links+[shaft],2))
                angles = {n:math.degrees(math.atan2(math.hypot(*(b-a)[:2]),abs(b[2]-a[2])))
                          for n,a,b,_,_ in links}
                row.update(pitch_deg=pitches,clearance_mm=gap,closest_pair=[a,b],
                           status="contact" if gap<=0 else "closed",
                           max_error_mm=max(abs(math.dist(a,b)-L) for _,a,b,_,L in links),
                           max_rod_angle_deg=max(angles.values()),
                           rods=[dict(name=n,start_mm=a.tolist(),end_mm=b.tolist()) for n,a,b,_,_ in links])
                if rod_limit_deg is not None and row["max_rod_angle_deg"]>rod_limit_deg+1.e-8:
                    row["limit_exceeded"] = max(angles,key=angles.get)
                    if gap>0:
                        row.update(status="limit",reason=f"{row['limit_exceeded']} exceeds the requested rod angle.")
    if fit:
        for row in data:
            if "pitch_deg" not in row:
                continue
            row["stop_margin_deg"] = fit["minimum_stop_deg"]-max(map(abs,row["pitch_deg"]))
            if row["stop_margin_deg"]<=1.e-8:
                row.update(status="stop",reason="Pitch reaches or crosses the stop envelope.")
        fit["minimum_margin_deg"] = min((r["stop_margin_deg"] for r in data if "stop_margin_deg" in r),default=None)
        fit["status"] = ("HOLD" if min(fit["lower_gaps_mm"].values())<=0 or
                         fit["minimum_margin_deg"] is None or fit["minimum_margin_deg"]<=1.e-8 or
                         min(fit["stop_dog_overlap_mm"],fit["retaining_land_mm"])<=0 else "review")
    closed = [r for r in data if "clearance_mm" in r]
    report = dict(geometry_hash=project.geometry_hash(),units="mm",mode="slider mm" if tail else "servo degrees",
                input_amplitudes=list(commands),rows=data,rod_limit_deg=rod_limit_deg,
                first_contact=next((r for r in data if r["status"]=="contact"),None),
                min_clearance_mm=min((r["clearance_mm"] for r in closed),default=None),
                first_issue=next((r for r in data if r["status"]!="closed"),None),
                scope="Zero-collective neutral reference. Fixed horns, constant rod lengths. Sampled rod shafts and mast. "
                      "Joints, guides, housings and blades require separate clearance checks. Static CAD unchanged.")
    if fit:
        report["spindle_fit"] = fit
    if solids:
        try:
            from .motion_solids import check_solids
            return check_solids(project,report,preview=preview,pair=pair,tolerance=surface_tolerance_mm)
        except ImportError as exc:
            raise RuntimeError("Install Katana tooling with CadQuery and VTK to check moving solids.") from exc
    return report
