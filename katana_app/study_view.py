"""Read-only desktop charts for a saved tooling study or linkage sweep."""
import csv
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .session import Document, read_record, atomic_write, json_bytes


def _window(parent,title):
    window = tk.Toplevel(parent)
    window.title(title)
    window.geometry("970x675")
    window.minsize(780,510)
    return window


def _table(parent,names,widths):
    frame = ttk.Frame(parent)
    frame.pack(fill="both",expand=True,padx=12,pady=6)
    tree = ttk.Treeview(frame,columns=names,show="headings",height=8)
    scroll = ttk.Scrollbar(frame,command=tree.yview)
    scroll.pack(side="right",fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(fill="both",expand=True)
    for header,width in zip(names,widths):
        tree.heading(header,text=header)
        tree.column(header,width=width,anchor="w")
    return tree


def _csv(folder,name):
    path = folder/name
    if not path.is_file():
        return []
    if path.stat().st_size>16*1024*1024:
        raise ValueError(f"{name} exceeds the desktop chart size limit.")
    with path.open(encoding="utf8",newline="") as fp:
        return list(csv.DictReader(fp))


def open_study(app,folder=None):
    folder = folder or filedialog.askdirectory(parent=app.root,title="Open mold or layer study")
    if not folder:
        return
    try:
        return study(app.root,Path(folder))
    except (OSError,ValueError,KeyError,TypeError,csv.Error,AttributeError,IndexError) as exc:
        messagebox.showerror("Cannot read study",str(exc),parent=app.root)


def study(parent,folder):
    data = read_record(folder/"manifest.json")
    mold,stack = data.get("mold"),data.get("laminate")
    if mold and "pulls" in mold:
        from .mold_study import summary
        description = summary(data)
        rows = [[r["half"],f"{r['setup_z_mm']:+.5f}",f"{r['overlap_mm3']:.6g}",
                 ", ".join(f"{x:.3f}" for x in (r["bounds_mm"] or []))] for r in mold["pulls"]]
        win = _window(parent,"Withdrawal  /  "+folder.name)
        ttk.Label(win,text=description,wraplength=870).pack(anchor="w",padx=15,pady=12)
        tree = _table(win,("Half","Pull Z (mm)","Overlap (mm3)","Overlap bounds XYZ (mm)"),(90,140,140,460))
        for row in rows:
            tree.insert("","end",values=row)
        ttk.Label(win,text="Discrete pulls and mesh checks are engineering studies. Confirm release independently.").pack(pady=8)
        return win
    if not stack:
        raise ValueError("Choose a folder containing a layer or mold study manifest.")
    limits = _csv(folder,"layer-limits.csv")
    sections = _csv(folder,"layer-sections.csv")+_csv(folder,"layer-refined.csv")
    limits.sort(key=lambda r:float(r.get("retained_fraction") or 1.))
    worst = stack.get("worst_retained")
    overview = [data["status"],stack["method"]]
    edge = stack.get("edge_fill")
    if edge:
        checks = edge["depth_screen"]
        for sample in _csv(folder,"ply-depth.csv"):
            _,number,side = sample["ply"].split("-")
            measured = sample.get("measured_mm")
            ratio = float(measured)/float(sample["scheduled_mm"]) if measured else ""
            limits.append(dict(sample,ply=number,side=side,condition="Ply depth "+sample["status"],
                               retained_fraction=ratio))
        limits.sort(key=lambda r:float(r.get("retained_fraction") or 0.))
        overview.append(f"Root fill   Leading {edge['root_leading_mm']:.3f} mm   "
                        f"Trailing {edge['root_trailing_mm']:.3f} mm   "
                        f"Fill mass {edge['resin_mass_g']:.3f} g   "
                        f"Retained chord {edge['retained_chord_fraction']:.1%}")
        overview.append(f"Ply depth   {checks['lines']} lines   {checks['thin']} thin   "
                        f"{checks['unresolved']} unresolved   {len(checks['unmeasured_plies'])} unmeasured plies")
    if "insert" in stack:
        lining,cloth = stack["insert"],stack["drape"]
        peak = cloth["worst_shear"]
        overview.append(f"Trailing insert   {lining['mass_saved_g']:.3f} g saved    {lining['cover_mm']:.4f} mm cover    "
                        f"Peak fabric shear {peak['shear_deg']:+.2f} deg on ply {peak['ply']} {peak['side']} "
                        f"at {peak['span_fraction']:.1%} span. Inspect fiber-map.csv.")
    if worst:
        overview.append(f"Lowest retained depth {worst['retained_fraction']:.2%} at {worst['span_fraction']:.2%} span. "
                        "Review ply drops and edge closeouts before using nominal thickness.")
    if stack.get("intersection_error"):
        overview.append(stack["intersection_error"])
    if stack.get("intersections"):
        check = stack["intersections"]
        overview.append("3D check (mm3)   "+"    ".join(f"{k} {check[k+'_mm3']:.5g}" for k in ("overlap","missing","excess")))
    overview.append("Measured / nominal (g)   "+"    ".join(
        f"{r['material']}  {r['measured_mass_g']:.3f} / {r['nominal_mass_g']:.3f}" for r in stack["materials"]))
    win = _window(parent,"Ply and core review  /  "+folder.name)
    ttk.Label(win,text="\n".join(overview),wraplength=875).pack(anchor="w",padx=15,pady=10)
    charts = ttk.Frame(win)
    charts.pack(fill="x",padx=14)
    chart = tk.Canvas(charts,width=400,height=188,background="#111922",highlightthickness=0)
    chart.pack(side="left",fill="x",expand=True)
    section = tk.Canvas(charts,width=350,height=188,background="#17222e",highlightthickness=0)
    section.pack(side="right",fill="x",expand=True)
    from .geometry import sample_sections
    from .planform import effective_stations
    doc = Document.open(folder/"project.katana")
    profile = sample_sections(doc.project)
    radii = [st.radius_fraction for st in effective_stations(doc.project)]
    table = _table(win,("Span","Condition","Side / probe","Ply","Depth left","Gap mm","Overlap mm","Excess mm"),
                   (85,180,115,65,90,90,90,90))
    entries = []
    for r in limits+sections:
        retained = r.get("retained_fraction")
        vals = [f"{float(r['span_fraction']):.3%}",r.get("condition") or r.get("status"),
                r.get("side") or r.get("probe"),r.get("ply",""),f"{float(retained):.2%}" if retained else ""]
        vals.extend(f"{float(r[k]):.4g}" if r.get(k) else "" for k in ("gap_mm","overlap_mm","excess_mm"))
        table.insert("","end",iid=str(len(entries)),values=vals)
        entries.append(r)
    position = tk.StringVar(win)
    ttk.Label(win,textvariable=position).pack(pady=5)
    def plot(event=None):
        chart.delete("all")
        width = max(100,chart.winfo_width()-76)
        for y,label in ((24,"100%"),(87,"50%"),(150,"0%")):
            chart.create_text(48,y,text=label,fill="#b9c7d2",anchor="e")
            chart.create_line(55,y,width+55,y,fill="#41505c")
        chart.create_text(55,174,text="Root     /     Retained depth at section samples",anchor="w",fill="white")
        chart.create_text(55+width,174,text="Tip",anchor="e",fill="white")
        for row in limits:
            if row["retained_fraction"]:
                x = 55+width*float(row["span_fraction"])
                v = float(row["retained_fraction"])
                y = 150-126*min(v,1.12)
                flag = row["condition"]!="Ply depth measured" if edge else v<.5
                chart.create_oval(x-2,y-2,x+2,y+2,fill="#ff9069" if flag else "#5edbc5",outline="")
        if table.selection():
            row = entries[int(table.selection()[0])]
            x = 55+width*float(row["span_fraction"])
            chart.create_line(x,14,x,154,fill="white",dash=(4,3))
            where = "   ".join(k+"  "+str(row[k]) for k in
                               ("index_from_trailing_edge","x_mm","y_mm","z_mm","rechecked") if row.get(k))
            if "scheduled_mm" in row:
                actual = f"{float(row['measured_mm']):.5f} mm" if row.get("measured_mm") else "unresolved"
                where = f"Scheduled {float(row['scheduled_mm']):.5f} mm    Measured {actual}    Chord index {row['index_from_trailing_edge']}"
            position.set(where or "See the selected section row for the local measurement.")
            # Reconstruct the sampled section in the study's local blade frame.
            # Mark both skins at the retained-depth index or the actual probe X.
            from bisect import bisect_left
            r = float(row["span_fraction"])
            i = min(len(radii)-1,max(1,bisect_left(radii,r)))
            t = (r-radii[i-1])/(radii[i]-radii[i-1])
            pairs = [((1-t)*a[0]+t*b[0],(1-t)*a[2]+t*b[2]) for a,b in zip(profile[i-1],profile[i])]
            section.delete("all")
            w = max(160,section.winfo_width())
            xs,zs = zip(*pairs)
            scale = min((w-40)/max(1.e-6,max(xs)-min(xs)),110/max(1.e-6,max(zs)-min(zs)))
            def xy(x,z):
                return w/2+(x-(min(xs)+max(xs))/2)*scale,93-(z-(min(zs)+max(zs))/2)*scale
            section.create_polygon([v for pt in pairs for v in xy(*pt)],outline="#8fbacc",fill="#263947")
            if edge:
                for lo,hi in ((0,edge["trailing_index"]),(edge["leading_index"],len(pairs)//2)):
                    band = pairs[lo:hi+1]+[pairs[-1-j] for j in range(hi,lo-1,-1)]
                    section.create_polygon([v for pt in band for v in xy(*pt)],outline="#ffc75f",fill="#75592b")
            section.create_text(16,18,anchor="w",text=f"Sampled profile at {r:.3%} span",fill="white")
            for sample in limits:
                if abs(float(sample["span_fraction"])-r)>1.e-7 or not sample["index_from_trailing_edge"]:
                    continue
                j = int(sample["index_from_trailing_edge"])
                if sample["condition"] == "pole compression":
                    j = min(range(len(pairs)//2+1), key=lambda k: abs(pairs[k][0]-float(sample["x_mm"])))
                if not 0<=j<len(pairs):
                    continue
                color = "#ffc75f" if "fallback" in sample["condition"] else "#ff886e"
                if edge and sample["condition"]=="Ply depth measured":
                    color = "#5edbc5"
                for pt in (pairs[j],pairs[-1-j]):
                    px,pz = xy(*pt)
                    section.create_oval(px-2,pz-2,px+2,pz+2,outline=color,fill=color)
            idx = row.get("index_from_trailing_edge")
            if row.get("condition") != "pole compression" and idx and 0<=int(idx)<len(pairs):
                x = pairs[int(idx)][0]
            elif row.get("x_mm"):
                x = float(row["x_mm"])
            else:
                return
            marker = xy(x,0)[0]
            section.create_line(marker,34,marker,154,fill="white",dash=(3,2))
            legend = "Gold   fill    /    Green   measured    /    Coral   review" if edge else "Coral   thinning     /     Yellow   offset fallback"
            section.create_text(16,174,anchor="w",fill="#ffe3bc" if edge else "#ffab92",text=legend)
    chart.bind("<Configure>",plot)
    section.bind("<Configure>",plot)
    table.bind("<<TreeviewSelect>>",plot)
    if entries:
        table.selection_set("0")
    return win


def motion_view(app):
    from .motion import mechanism, sweep, TailSlider
    from .viewport import ModelViewport
    project = app.document.project
    try:
        tail = isinstance(mechanism(project),TailSlider)
    except ValueError as exc:
        messagebox.showinfo("Linkage motion",str(exc),parent=app.root)
        return
    window = _window(app.root,"Linkage motion  /  "+project.name)
    form = ttk.Frame(window,padding=10)
    form.pack(fill="x")
    values = []
    for i,default in enumerate([1] if tail else [5,-5,3]):
        ttk.Label(form,text="Slider (mm)" if tail else f"Servo {i+1} (deg)").pack(side="left")
        value = tk.StringVar(window,str(default))
        values.append(value)
        ttk.Entry(form,textvariable=value,width=7).pack(side="left",padx=7)
    rod_limit = tk.StringVar(window,"")
    ttk.Label(form,text="Rod limit (deg)").pack(side="left")
    ttk.Entry(form,textvariable=rod_limit,width=6).pack(side="left",padx=5)
    message = tk.StringVar(window)
    ttk.Label(window,textvariable=message,wraplength=860).pack(anchor="w",padx=14,pady=4)
    view = ModelViewport(window,width=560,height=185)
    view.toolbar(window).pack(fill="x",padx=12)
    view.pack(fill="x",padx=12)
    table = _table(window,("Travel","Azimuth","Status","Pitch angles (deg)","Gap mm","Rod tilt","Closure mm"),
                   (70,80,110,310,85,80,90))
    detail = tk.StringVar(window)
    ttk.Label(window,textvariable=detail,wraplength=870).pack(pady=7)
    data = {}
    def show(event=None):
        if not table.selection() or not data:
            return
        item = data["rows"][int(table.selection()[0])]
        nodes = [pt for rod in item.get("rods",[]) for pt in (rod["start_mm"],rod["end_mm"])]
        view.set_geometry(nodes,[(j,j+1) for j in range(0,len(nodes),2)],fit=True)
        detail.set(item.get("reason") or "Closest pair   "+" / ".join(item["closest_pair"])+
                   "     |     Rod centerlines at inputs "+", ".join(f"{v:+.2f}" for v in item["inputs"]))
    table.bind("<<TreeviewSelect>>",show)
    def run():
        table.delete(*table.get_children())
        data.clear()
        try:
            cap = float(rod_limit.get()) if rod_limit.get().strip() else None
            data.update(sweep(project,[float(v.get()) for v in values],rod_limit_deg=cap))
        except (ValueError,ImportError,RuntimeError) as exc:
            message.set(str(exc))
            return
        first = data["first_issue"]
        message.set(("Review flagged poses. " if first else "All sampled rod poses closed. ")+data["scope"])
        for i,row in enumerate(data["rows"]):
            def fmt(key):
                return f"{row[key]:.4g}" if key in row else ""
            table.insert("","end",iid=str(i),values=[f"{row['fraction']:+.0%}",fmt("azimuth_deg"),
                row["status"],", ".join(f"{v:+.2f}" for v in row.get("pitch_deg",[])),
                fmt("clearance_mm"),fmt("max_rod_angle_deg"),fmt("max_error_mm")])
        index = str(data["rows"].index(first)) if first else "0"
        table.selection_set(index)
        table.see(index)
    def save():
        if data:
            file = filedialog.asksaveasfilename(parent=window,defaultextension=".json",title="Save new sweep report")
            if file:
                try:
                    atomic_write(Path(file),json_bytes(data),overwrite=False)
                except (ValueError,OSError) as exc:
                    messagebox.showerror("Cannot save report",str(exc),parent=window)
    ttk.Button(form,text="Sweep +/- travel",command=run).pack(side="left",padx=5)
    ttk.Button(form,text="Save JSON...",command=save).pack(side="right")
    def invalidate(*_):
        if data:
            data.clear()
            table.delete(*table.get_children())
            message.set("Inputs changed. Sweep again to update the diagram and report.")
            view.set_geometry([],[])
            detail.set("")
    for var in [*values,rod_limit]:
        var.trace_add("write",invalidate)
    run()
    return window
