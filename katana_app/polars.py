"""Bounded user-supplied static polar grids and positive-hover inflow roots."""
import csv
from dataclasses import asdict, dataclass
from functools import cached_property
import hashlib
import itertools
import math
from pathlib import Path
import re

HEADER = ["radius_fraction", "reynolds", "mach", "alpha_deg", "cl", "cd"]


@dataclass(frozen=True)
class PolarTable:
    rows: tuple[tuple[float, ...], ...]
    geometry_hash: str
    source_sha256: str
    source: str
    kinematic_viscosity_m2_s: float = 1.48e-5
    speed_of_sound_m_s: float = 343
    allow_re_mach_clamp: bool = False

    def __post_init__(self):
        from .model import finite
        rows=tuple(tuple(row) for row in self.rows)
        if not 2<=len(rows)<=32768 or any(len(row)!=6 for row in rows):
            raise ValueError("Polar data requires 2–32768 rows with six numeric columns.")
        bounds=((0,1),(1,1e9),(0,2),(-180,180),(-10,10),(0,10))
        for row in rows:
            for key,value,(lo,hi) in zip(HEADER,row,bounds): finite(value,key,lo,hi)
        object.__setattr__(self,"rows",tuple(sorted(tuple(float(v) for v in row) for row in rows)))
        for value in (self.geometry_hash,self.source_sha256):
            if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):
                raise ValueError("Polar source and geometry hashes must be SHA-256 values.")
        if not isinstance(self.source,str) or not 1<=len(self.source)<=300:
            raise ValueError("Polar source label must contain 1–300 characters.")
        finite(self.kinematic_viscosity_m2_s,"Kinematic viscosity",1e-8,.01)
        finite(self.speed_of_sound_m_s,"Speed of sound",50,2000)
        if type(self.allow_re_mach_clamp) is not bool:
            raise ValueError("Polar range policy must be boolean.")
        self.interpolator

    @cached_property
    def data_hash(self):
        from .model import fingerprint
        return fingerprint(asdict(self))

    @cached_property
    def interpolator(self):
        return PolarInterpolator(self)


class PolarInterpolator:
    def __init__(self, table):
        self.table=table
        self.axes=tuple(tuple(sorted({row[i] for row in table.rows})) for i in range(4))
        if len(self.axes[3])<2 or any(len(axis)>limit for axis,limit in zip(self.axes,(16,32,16,721))):
            raise ValueError("Polar grid needs at least two angles and no more than 16 radii, 32 Reynolds levels, 16 Mach levels and 721 angles.")
        self.values={row[:4]:row[4:] for row in table.rows}
        if len(self.values)!=len(table.rows) or math.prod(len(axis) for axis in self.axes)!=len(table.rows):
            raise ValueError("Polar CSV must be a complete rectangular grid without duplicate coordinates.")

    @staticmethod
    def weights(axis, value, clamp=False, logarithmic=False):
        if not math.isfinite(value): raise ValueError("Polar query is nonfinite.")
        epsilon=1e-10*max(1,abs(axis[0]),abs(axis[-1]))
        outside=value<axis[0]-epsilon or value>axis[-1]+epsilon
        if outside and not clamp:
            raise ValueError(f"Polar query {value:g} is outside [{axis[0]:g}, {axis[-1]:g}].")
        value=min(max(value,axis[0]),axis[-1])
        if value==axis[0]: return ((axis[0],1.),), outside
        if value==axis[-1]: return ((axis[-1],1.),), outside
        left,right=next((a,b) for a,b in zip(axis,axis[1:]) if a<=value<=b)
        t=(math.log(value/left)/math.log(right/left)) if logarithmic else (value-left)/(right-left)
        return ((left,1-t),(right,t)), outside

    def evaluate(self, radius, reynolds, mach, alpha):
        weights=[];clamped=False
        for i,(axis,value) in enumerate(zip(self.axes,(radius,reynolds,mach,alpha))):
            options,outside=self.weights(axis,value,clamp=i==0 or (i in (1,2) and self.table.allow_re_mach_clamp),logarithmic=i==1)
            weights.append(options)
            clamped |= outside and i in (1,2)
        cl=cd=0.
        for corner in itertools.product(*weights):
            key=tuple(v for v,w in corner);weight=math.prod(w for v,w in corner)
            lift,drag=self.values[key];cl+=weight*lift;cd+=weight*drag
        return cl,cd,clamped


def import_polars(path, project, **settings):
    path=Path(path)
    with path.open("rb") as stream: raw=stream.read(4*1024*1024+1)
    if len(raw)>4*1024*1024: raise ValueError("Polar CSV exceeds 4 MiB.")
    try:
        reader=csv.DictReader(raw.decode("utf-8-sig").splitlines())
        if reader.fieldnames!=HEADER:
            raise ValueError("Polar CSV header must be "+",".join(HEADER))
        rows=[]
        for row in reader:
            if None in row or len(rows)>=32768: raise ValueError("Polar CSV has extra columns or too many rows.")
            rows.append(tuple(float(row[key]) for key in HEADER))
        return PolarTable(tuple(rows),project.geometry_hash(),hashlib.sha256(raw).hexdigest(),path.name,**settings)
    except (UnicodeError,TypeError,KeyError) as exc:
        raise ValueError(f"Invalid polar CSV: {exc}") from exc


def solve_polar_annulus(table, radius, theta, chord, tip_speed, solidity, blades, tip_loss, max_iterations, tolerance):
    """Balance dCT/dr = 4 F lambda^2 r against static tabulated lift.

    Uses the same small-angle, no-swirl hover model as the original solver.
    Multiple detected inflow roots or an unbracketed state are refused.
    """
    from .analysis import AnalysisError, ConvergenceError, _tip_factor
    interp=table.interpolator
    nu,a=table.kinematic_viscosity_m2_s,table.speed_of_sound_m_s
    alpha_min,alpha_max=map(math.radians,(interp.axes[3][0],interp.axes[3][-1]))
    lo=max(0.,(theta-alpha_max)*radius)
    hi=(theta-alpha_min)*radius
    if not table.allow_re_mach_clamp:
        speed_min=max(interp.axes[1][0]*nu/chord,interp.axes[2][0]*a)
        speed_max=min(interp.axes[1][-1]*nu/chord,interp.axes[2][-1]*a)
        if speed_max<tip_speed*radius:
            raise AnalysisError(f"Polar Reynolds/Mach coverage excludes r/R={radius:.4f}.")
        lo=max(lo,math.sqrt(max(0.,(speed_min/tip_speed)**2-radius**2)))
        hi=min(hi,math.sqrt(max(0.,(speed_max/tip_speed)**2-radius**2)))
    if hi<lo:
        raise AnalysisError(f"Polar angle/Reynolds/Mach coverage has no admissible inflow at r/R={radius:.4f}.")
    def evaluate(inflow):
        speed=tip_speed*math.hypot(radius,inflow)
        reynolds=speed*chord/nu;mach=speed/a
        alpha=math.degrees(theta-inflow/radius)
        try: cl,cd,clamped=interp.evaluate(radius,reynolds,mach,alpha)
        except ValueError as exc: raise AnalysisError(f"r/R={radius:.4f}: {exc}") from exc
        factor=_tip_factor(blades,radius,inflow,1e-6) if tip_loss else 1.
        residual=4*factor*inflow**2*radius-.5*solidity*cl*radius**2
        return residual,factor,cl,cd,reynolds,mach,int(clamped)
    samples={lo+(hi-lo)*i/64 for i in range(65)}
    samples.update((theta-math.radians(alpha))*radius for alpha in interp.axes[3] if lo<(theta-math.radians(alpha))*radius<hi)
    sampled=[(value,evaluate(value)) for value in sorted(samples)]
    exact=[(value,data) for value,data in sampled if data[0]==0]
    brackets=[(left,right) for left,right in zip(sampled,sampled[1:]) if left[1][0]*right[1][0]<0]
    if len(exact)+len(brackets)>1:
        raise AnalysisError(f"Multiple polar inflow roots detected at r/R={radius:.4f}; this operating point is ambiguous.")
    if exact:
        inflow,data=exact[0];iteration=0
    elif brackets:
        (lo,ldata),(hi,hdata)=brackets[0]
        for iteration in range(1,max_iterations+1):
            inflow=(lo+hi)/2;data=evaluate(inflow)
            if abs(data[0])<=tolerance: break
            if ldata[0]*data[0]<0: hi=inflow
            else: lo,ldata=inflow,data
        else: raise ConvergenceError(f"Polar inflow did not converge at r/R={radius:.4f}.")
    else:
        inflow,data=min(sampled,key=lambda item:abs(item[1][0]));iteration=0
        if abs(data[0])>tolerance:
            raise AnalysisError(f"No positive-hover polar root within data coverage at r/R={radius:.4f}.")
    residual,factor,cl,cd,reynolds,mach,clamped=data
    if cl<0: raise AnalysisError("Tabulated hover model does not accept negative local loading.")
    return inflow,factor,abs(residual),iteration,cl,cd,reynolds,mach,clamped
