"""Non-mutating inspection of a captured CAD tessellation and its components."""
import math
import tkinter as tk
from tkinter import ttk

from .pose import cad_pose_hash
from .viewport import ModelViewport


def subset(mesh, keys, section=None):
    """Return only selected faces and edges, or unsmoothed plane intersections."""
    bodies = [x for x in mesh["stats"]["bodies"] if x["id"] in keys]
    if not bodies:
        raise ValueError("At least one component must be visible.")
    points = mesh["vertices"]
    faces = []
    for item in bodies:
        i = item["face_start"]
        faces.extend(mesh["faces"][i:i+item["mesh_faces"]])
    if section is None:
        if len(bodies) == len(mesh["stats"]["bodies"]):
            return points,mesh["edges"],faces
        ids = {i for face in faces for i in face}
        mapping = {v:i for i,v in enumerate(sorted(ids))}
        return ([points[i] for i in mapping],
                [(mapping[i],mapping[j]) for i,j in mesh["edges"] if i in ids and j in ids],
                [tuple(mapping[i] for i in face) for face in faces])
    axis,offset = section
    if axis not in (0,1,2) or not math.isfinite(offset):
        raise ValueError("Enter a finite cut location in mm.")
    vertices,segments = [],[]
    for face in faces:
        hits = []
        for a,b in zip(face,face[1:]+face[:1]):
            p,q = points[a],points[b]
            if (p[axis]<offset) != (q[axis]<offset):
                t = (offset-p[axis])/(q[axis]-p[axis])
                hits.append(tuple(x+t*(y-x) for x,y in zip(p,q)))
        if len(hits)==2 and math.dist(*hits)>1.e-9:
            segments.append((len(vertices),len(vertices)+1))
            vertices.extend(hits)
    if not segments:
        raise ValueError("The section misses the visible parts. Change the plane or position.")
    return vertices,segments,[]


def inspect(app, mesh):
    rows = mesh["stats"]["bodies"]
    catalog = {r["id"]:r for r in rows}
    win = tk.Toplevel(app.root)
    win.title("Assembly inspection  /  "+app.document.project.name)
    win.geometry("1110x700")
    win.minsize(820,480)
    controls = ttk.Frame(win,padding=10)
    controls.pack(side="left",fill="y")
    main = ttk.Frame(win,padding=10)
    main.pack(side="right",fill="both",expand=True)
    view = ModelViewport(main,width=520,height=300)
    view.toolbar(main).pack(fill="x")
    note = tk.StringVar(win)
    ttk.Label(main,textvariable=note,wraplength=560).pack(side="bottom",fill="x",pady=6)
    view.pack(fill="both",expand=True)
    ttk.Label(controls,text="Select one or more parts").pack(anchor="w")
    table = ttk.Treeview(controls,columns=("state","part"),show="headings",height=12,selectmode="extended")
    table.heading("state",text="Shown")
    table.heading("part",text="Component")
    table.column("state",width=55,anchor="center")
    table.column("part",width=225)
    scroll = ttk.Scrollbar(controls,orient="vertical",command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    table.pack(fill="both",expand=True)
    scroll.place(in_=table,relx=1,rely=0,relheight=1,anchor="ne")
    for r in rows:
        table.insert("","end",iid=r["id"],values=("Yes",r["name"]))
    shown = set(catalog)
    cut = tk.StringVar(win,"Z")
    at = tk.StringVar(win,"0")
    measure = tk.StringVar(win)
    def selected(event=None):
        keys = table.selection()
        if not keys:
            measure.set("No selection")
            return
        items = [catalog[k] for k in keys]
        sizes = [max(x["bounds_mm"][i+3] for x in items)-min(x["bounds_mm"][i] for x in items) for i in range(3)]
        info = [f"{len(keys)} selected   /   {sum(x['volume_mm3'] for x in items):,.2f} mm3",
                "CAD box XYZ (mm)   "+" x ".join(f"{v:.3f}" for v in sizes)]
        if len(keys)==2:
            a,b = (x["bounds_mm"] for x in items)
            gap = math.hypot(*(max(0,a[i]-b[i+3],b[i]-a[i+3]) for i in range(3)))
            info.append(f"Box separation {gap:.4f} mm (lower bound)")
        measure.set("\n".join(info))
    def render(action):
        new = set(shown)
        selection = set(table.selection())
        if action=="Hide":
            new -= selection
        elif action=="Isolate":
            new = selection
        elif action=="Show all":
            new = set(catalog)
        try:
            plane = ("XYZ".index(cut.get()),float(at.get())) if action=="Cut" else None
            v,e,f = subset(mesh,new,plane)
        except ValueError as exc:
            note.set(str(exc))
            return
        shown.clear()
        shown.update(new)
        for key in catalog:
            table.set(key,"state","Yes" if key in new else "-")
        view.set_geometry(v,e,f,fit=True)
        if plane:
            dims = [max(col)-min(col) for col in zip(*v)]
            note.set("Section from display triangles. XYZ extents (mm)   "+" x ".join(f"{d:.3f}" for d in dims))
        else:
            note.set(f"{len(shown)} visible. Snapshot {mesh['stats']['cad_pose_hash'][:12]}. "
                     "Export uses selected rows, independently of visibility.")
    def export():
        if (app._draft_dirty or app._draft_error or not table.selection() or
                cad_pose_hash(app.document.project,app.document.operating_point)!=mesh["stats"]["cad_pose_hash"]):
            note.set("Select parts from the current pose. Reopen inspection after edits.")
            return
        if app.export_design_package("assembly",options=list(table.selection())):
            note.set("Checking selected components in the background. See the main export status.")
    table.bind("<<TreeviewSelect>>",selected)
    controls_row = ttk.Frame(controls)
    controls_row.pack(fill="x",pady=6)
    for action in ("Hide","Isolate","Show all"):
        ttk.Button(controls_row,text=action,command=lambda k=action:render(k)).pack(side="left",expand=True,fill="x")
    ttk.Label(controls,text="Section plane and position (mm)").pack(anchor="w")
    plane_row = ttk.Frame(controls)
    plane_row.pack(fill="x",pady=4)
    ttk.Combobox(plane_row,textvariable=cut,values=list("XYZ"),width=4,state="readonly").pack(side="left")
    ttk.Entry(plane_row,textvariable=at,width=10).pack(side="left",padx=4)
    for label in ("Cut","Reset"):
        ttk.Button(plane_row,text=label,width=7,command=lambda k=label:render(k)).pack(side="left")
    ttk.Label(controls,textvariable=measure,wraplength=300).pack(anchor="w",pady=6)
    ttk.Button(controls,text="Export selected STEP and manifest...",command=export).pack(fill="x")
    table.selection_set(rows[0]["id"])
    render("Show all")
    return win
