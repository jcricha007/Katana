"""Orthographic CAD inspection with independent cameras for each workspace."""
import math
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageColor, ImageDraw, ImageTk

from .theme import palette_for


class ModelViewport(tk.Canvas):
    """Render the current geometry without changing the engineering model."""

    VIEWS = {"Isometric": (-0.76, 0.55), "Top": (0.0, math.pi / 2),
             "Front": (0.0, 0.0), "Side": (math.pi / 2, 0.0),
             "Bottom": (0., -math.pi/2), "Rear": (math.pi, 0.), "Left": (-math.pi/2, 0.)}

    def __init__(self, master, **kwargs):
        super().__init__(master, background=palette_for(master)["canvas"], highlightthickness=0,
                         takefocus=True, **kwargs)
        self.vertices = []
        self.edges = []
        self._paths = []
        self._dense = None
        self.faces = []
        self.yaw, self.pitch = self.VIEWS["Isometric"]
        self.zoom = 1.0
        self.pan_x = self.pan_y = 0.0
        self.center = (0.0, 0.0, 0.0)
        self._fit_span = (1.0, 1.0)
        self._fit_offset = (0.0, 0.0)
        self.mode = tk.StringVar(self, "Wireframe")
        self.orientation = tk.StringVar(self, "Isometric")
        self.grid_visible = tk.BooleanVar(self, False)
        self.units = "mm"
        self._image = None
        self._can_translate = False
        self._timer = None
        self._settle = None
        self._cube_click = False
        self._anchor = (0, 0)
        self.bind("<Configure>", self._queue_draw)
        self.bind("<ButtonPress-1>", self._begin)
        self.bind("<ButtonPress-3>", self._begin)
        self.bind("<B1-Motion>", self._pan)
        self.bind("<B3-Motion>", self._orbit)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-4>", self._wheel)
        self.bind("<Button-5>", self._wheel)
        self.bind("<Key-f>", lambda _event: self.fit())
        self.bind("<Home>", lambda _event: self.fit())

    @property
    def shaded(self):
        return self.mode.get() != "Wireframe"

    @shaded.setter
    def shaded(self, value):
        self.mode.set("Both" if value else "Wireframe")

    def toolbar(self, parent):
        bar = ttk.Frame(parent, padding=(4, 5))
        bar.pack(fill="x")
        for var, choices, width, action in (
            (self.orientation, tuple(self.VIEWS), 10, lambda: self.set_view(self.orientation.get())),
            (self.mode, ("Wireframe", "Surface", "Both"), 10, self.draw),
        ):
            box = ttk.Combobox(bar, textvariable=var, values=choices, state="readonly", width=width)
            box.pack(side="left", padx=2)
            box.bind("<<ComboboxSelected>>", lambda _, callback=action: callback())
        ttk.Button(bar, text="Fit", width=4, command=self.fit).pack(side="left", padx=2)
        ttk.Checkbutton(bar, text="Grid", variable=self.grid_visible, command=self.draw).pack(side="left", padx=3)
        return bar

    def _queue_draw(self, _event=None):
        if self._timer is None:
            self._timer = self.after_idle(self.draw)

    def _queue_motion(self):
        # Coalesce pointer events, then refine just the final camera position.
        if self._settle is not None:
            self.after_cancel(self._settle)
        self._settle = self.after(130, self.draw)
        if self._timer is None:
            self._timer = self.after_idle(self._draw_motion)

    def _draw_motion(self):
        self._timer = None
        self._paint(interactive=True)

    def _cancel_draws(self):
        for timer in (self._timer, self._settle):
            if timer is not None:
                self.after_cancel(timer)
        self._timer = self._settle = None

    def destroy(self):
        self._cancel_draws()
        super().destroy()

    @property
    def camera(self):
        return self.yaw, self.pitch, self.zoom, self.pan_x, self.pan_y

    def set_geometry(self, vertices, edges, faces=(), *, fit=False):
        self.vertices = [tuple(point) for point in vertices]
        self.edges = list(edges)
        # Sections and circular hardware arrive as consecutive edge runs.
        # Batch each run without bridging gaps or dropping any edges.
        self._paths = []
        for a, b in self.edges:
            if self._paths and self._paths[-1][-1] == a:
                self._paths[-1].append(b)
            else:
                self._paths.append([a, b])
        self.faces = list(faces)
        self._dense = None
        if len(vertices) > 6000:
            try:
                from .display_mesh import DisplayMesh
                self._dense = DisplayMesh(self.vertices, self.edges, self.faces)
            except ImportError:
                pass  # The minimal, non-CAD installation only requires Pillow.
        if fit:
            self.fit()
        else:
            self.draw()

    def fit(self, points=None):
        points = self.vertices if points is None else points
        if points:
            bounds = [(min(v[i] for v in points), max(v[i] for v in points))
                      for i in range(3)]
            self.center = tuple((low + high) / 2 for low, high in bounds)
            cy, sy = math.cos(self.yaw), math.sin(self.yaw)
            cp, sp = math.cos(self.pitch), math.sin(self.pitch)
            projected = []
            for vertex in points:
                x, y, z = (value - center for value, center in zip(vertex, self.center))
                projected.append((x * cy - y * sy, z * cp - (x * sy + y * cy) * sp))
            limits = [(min(point[i] for point in projected), max(point[i] for point in projected))
                      for i in range(2)]
            self._fit_span = tuple(max(high - low, 1e-6) for low, high in limits)
            self._fit_offset = tuple((low + high) / 2 for low, high in limits)
        self.zoom = 1.0
        self.pan_x = self.pan_y = 0.0
        self.draw()

    def set_view(self, name):
        self.yaw, self.pitch = self.VIEWS[name]
        self.orientation.set(name)
        self.fit()

    def _begin(self, event):
        self.focus_set()
        self._cube_click = False
        for tag in self.gettags("current"):
            if tag.startswith("face-"):
                name = tag[5:]
                if event.num == 3:
                    name = {"Top":"Bottom", "Front":"Rear", "Side":"Left",
                            "Bottom":"Top", "Rear":"Front", "Left":"Side"}.get(name, name)
                self._cube_click = True
                self.set_view(name)
                return
        self._anchor = (event.x, event.y)

    def _pan(self, event):
        if self._cube_click:
            return
        dx, dy = event.x - self._anchor[0], event.y - self._anchor[1]
        self._anchor = (event.x, event.y)
        self.pan_x += dx
        self.pan_y += dy
        # A complete image can slide off screen and back without losing edges.
        # Cropped frames and the world-space grid need a new projection.
        if self._can_translate and self._timer is None:
            self.move("model", dx, dy)
        else:
            self._queue_motion()

    def _orbit(self, event):
        if self._cube_click:
            return
        dx, dy = event.x - self._anchor[0], event.y - self._anchor[1]
        self._anchor = (event.x, event.y)
        self.orientation.set("Custom")
        self.yaw += dx / 150
        self.pitch = max(-math.pi / 2, min(math.pi / 2, self.pitch + dy / 150))
        self._queue_motion()

    def _wheel(self, event):
        up = getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0
        old = self.zoom
        self.zoom = min(80., max(.05, old * (1.16 if up else 1/1.16)))
        self.pan_x += (1-self.zoom/old)*(event.x-self.winfo_width()/2-self.pan_x)
        self.pan_y += (1-self.zoom/old)*(event.y-self.winfo_height()/2-self.pan_y)
        self._queue_motion()
        return "break"

    def draw(self, _event=None):
        self._cancel_draws()
        self._paint(interactive=False)

    def _paint(self, *, interactive):
        self._can_translate = False
        self.delete("all")
        self._image = None
        width, height = max(self.winfo_width(), 1), max(self.winfo_height(), 1)
        if not self.vertices:
            return
        # Fit against the visible projection, so long thin blades use the canvas.
        # Saved spans retain scale during edits; resizing adapts to the new canvas.
        scale = min(width * .80 / self._fit_span[0], height * .80 / self._fit_span[1]) * self.zoom
        cy, sy, cp, sp = math.cos(self.yaw), math.sin(self.yaw), math.cos(self.pitch), math.sin(self.pitch)
        projected = []
        cx, cy0, cz = self.center
        if self._dense is not None:
            projected = self._dense.project(self, width, height, scale, interactive)
        else:
            for vx, vy, vz in self.vertices:
                x, y, z = vx - cx, vy - cy0, vz - cz
                u, depth = x * cy - y * sy, x * sy + y * cy
                v, depth = z * cp - depth * sp, z * sp + depth * cp
                projected.append((width / 2 + self.pan_x + (u - self._fit_offset[0]) * scale,
                                  height / 2 + self.pan_y - (v - self._fit_offset[1]) * scale, depth * scale))
        p = palette_for(self)
        step = self._scale_step(scale)
        grid = []
        if self.grid_visible.get():
            spacing = step*scale
            x0,y0,z0 = self.center
            u0 = -x0*cy+y0*sy-self._fit_offset[0]
            v0 = -z0*cp+(x0*sy+y0*cy)*sp-self._fit_offset[1]
            for start, size, horizontal in ((width/2+self.pan_x+u0*scale, width, False),
                                             (height/2+self.pan_y-v0*scale, height, True)):
                x = start % spacing
                while x <= size:
                    coords = (0,x,width,x) if horizontal else (x,0,x,height)
                    grid.append(coords)
                    self.create_line(*coords, fill=p["grid"])
                    x += spacing
        self._render(projected, width, height, p, grid, interactive)
        if width >= 320 and height >= 205:
            self._cube(width-64, 61, cy, sy, cp, sp, p)
            self._axes(44, height-46, cy, sy, cp, sp, p)
            x, y = width-22, height-24
            self.create_line(x-step*scale,y-4,x-step*scale,y,x,y,x,y-4,fill=p["muted"])
            label = step/25.4 if self.units == "in" else step
            self.create_text(x, y-13, anchor="e", text=f"{label:g} {self.units}", fill=p["muted"])
        if width >= 560 and height >= 240:
            self.create_text(width/2, height-20, fill=p["muted"],
                             text="Left drag  Pan     Right drag  Orbit     Scroll  Zoom     F  Fit")

    def _scale_step(self, scale):
        unit = 25.4 if self.units == "in" else 1.
        raw = 100 / (unit*scale)
        base = 10**math.floor(math.log10(raw))
        return unit*base*max(x for x in (1,2,5) if base*x <= raw*(1+1.e-12))

    def _render(self, points, width, height, p, grid, interactive):
        # Limit image allocation to the visible part of the model.
        if width < 2 or height < 2:
            return
        if self._dense is None:
            x0, y0, x1, y1 = (min(q[0] for q in points), min(q[1] for q in points),
                              max(q[0] for q in points), max(q[1] for q in points))
        else:
            x0, y0 = points[:, :2].min(axis=0)
            x1, y1 = points[:, :2].max(axis=0)
        left = max(0, math.floor(x0)-3)
        top = max(0, math.floor(y0)-3)
        w = min(width, math.ceil(x1)+3)-left
        h = min(height, math.ceil(y1)+3)-top
        if w <= 0 or h <= 0:
            return
        self._can_translate = (not grid and left > 0 and top > 0
                               and left + w < width and top + h < height)
        factor = 1 if interactive else (3 if w*h <= 950000 else 2 if w*h < 2500000 else 1)
        # Tk on Windows spends most of a wireframe redraw processing sparse
        # alpha regions. Bake the background and any underlying grid into RGB.
        image = Image.new("RGB", (w*factor, h*factor), p["canvas"])
        pen = ImageDraw.Draw(image)
        for x0, y0, x1, y1 in grid:
            pen.line(((round(x0)-left)*factor, (round(y0)-top)*factor,
                      (round(x1)-left)*factor, (round(y1)-top)*factor),
                     fill=p["grid"], width=factor)
        if self._dense is not None:
            self._dense.draw(self, pen, points, left, top, factor, p, interactive)
        else:
            self._polygons(pen, points, left, top, factor, p)
        if factor > 1:
            image = image.resize((w,h), Image.Resampling.LANCZOS)
        self._image = ImageTk.PhotoImage(image, master=self)
        self.create_image(left, top, anchor="nw", image=self._image, tags=("model",))

    def _polygons(self, pen, points, left, top, factor, p):
        xy = [((x-left)*factor, (y-top)*factor) for x,y,_ in points]
        mode = self.mode.get()
        if mode != "Wireframe":
            # Painter's order along the orthographic viewing axis.
            for face in sorted(self.faces, key=lambda f: sum(points[i][2] for i in f)/len(f)):
                a,b,c = (points[i] for i in face[:3])
                ux,uy,uz = (b[i]-a[i] for i in range(3))
                vx,vy,vz = (c[i]-a[i] for i in range(3))
                nx,ny,nz = uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx
                length = math.hypot(nx,ny,nz)
                if length:
                    # Match the XY pixel scale in depth so zooming does not
                    # flatten the lighting on cylindrical parts.
                    light = (-.48*nx - .64*ny + .6*nz) / length
                    light = max(0., light if nz >= 0 else -light)
                    shade = int(48 + 148*light + 35*light**12)
                    pen.polygon([xy[i] for i in face], fill=(shade,shade+9,shade+17))
        if mode != "Surface" or not self.faces:
            wire = ImageColor.getrgb(p["wire"])
            for path in self._paths:
                pen.line([xy[i] for i in path], fill=wire, width=factor)

    @staticmethod
    def _basis(cy, sy, cp, sp):
        return ((cy,sy*sp,sy*cp), (-sy,cy*sp,cy*cp), (0.,-cp,sp))

    def _axes(self, x, y, cy, sy, cp, sp, p):
        for label,(dx,dy,_) in zip("XYZ", self._basis(cy,sy,cp,sp)):
            if math.hypot(dx,dy) > .15:
                self.create_line(x,y,x+dx*24,y+dy*24, arrow="last", fill=p["muted"])
                self.create_text(x+dx*34,y+dy*34,text=label,fill=p["muted"],font=("Segoe UI",8))

    def _cube(self, x, y, cy, sy, cp, sp, p):
        basis = self._basis(cy,sy,cp,sp)
        for i,(positive,negative) in enumerate((("Side","Left"),("Front","Rear"),("Top","Bottom"))):
            dx,dy,depth = basis[i]
            if abs(depth) < 1.e-6:
                continue
            sign = 1 if depth > 0 else -1
            name = positive if sign > 0 else negative
            cx,cy0 = x+25*sign*dx,y+25*sign*dy
            u,v = basis[(i+1)%3],basis[(i+2)%3]
            corners = [(cx+25*(j*u[0]+k*v[0]),cy0+25*(j*u[1]+k*v[1]))
                       for j,k in ((-1,-1),(1,-1),(1,1),(-1,1))]
            tag = "face-"+name
            self.create_polygon(corners, outline=p["line"], fill=p[("raised","panel","active")[i]],
                                activefill=p["selection"], tags=(tag,"cube"))
            if abs(depth) > .34:
                self.create_text(cx,cy0,text=name.upper(),font=("Segoe UI",7,"bold"),
                                 fill=p["foreground"],tags=(tag,"cube"))
        self.create_text(x,y+54,text="ISO", fill=p["muted"],activefill=p["accent"],
                         font=("Segoe UI",8,"bold"),tags=("face-Isometric","cube"))
