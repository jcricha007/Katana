"""A3 vector sheet using a shared display list for PDF and SVG."""
from html import escape


def pdf(stream):
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1190.55118 841.88976] /Resources << /Font << /F 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length %d >>\nstream\n"%len(stream)+stream+b"\nendstream"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i,obj in enumerate(objects,1):
        offsets.append(len(out))
        out.extend(b"%d 0 obj\n"%i+obj+b"\nendobj\n")
    start = len(out)
    out.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for position in offsets:
        out.extend(b"%010d 00000 n \n"%position)
    out.extend(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n"%start+b"%%EOF\n")
    return out


def draw_sheet(stage,record,project,elevations,views,tol):
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 420 297">']
    ops = ["2.83464567 0 0 2.83464567 0 0 cm 0.09 0.16 0.22 RG 0.09 0.16 0.22 rg"]
    def line(points, weight=.25):
        coords = " ".join(f"{x:.4f},{y:.4f}" for x,y in points)
        svg.append(f'<polyline points="{coords}" fill="none" stroke="#172938" stroke-width="{weight}"/>')
        ops.append(f"{weight} w "+" ".join(f"{x:.4f} {297-y:.4f} "+("l" if i else "m")
                                          for i,(x,y) in enumerate(points))+" S")
    def text(x,y,s,size=3.2):
        s = "".join(c if 32<=ord(c)<127 else "?" for c in s)
        svg.append(f'<text x="{x}" y="{y}" fill="#172938" font-size="{size}" font-family="Arial">{escape(s)}</text>')
        ops.append(f"BT /F {size} Tf {x} {297-y} Td <{s.encode().hex()}> Tj ET")
    line([(8,8),(412,8),(412,289),(8,289),(8,8)],.45)
    text(15,20,"KATANA    /    "+project.name[:45],5)
    text(294,20,"DESIGN REVIEW    /    A3    /    mm",4)
    for y in (26,98,166,243,267):
        line([(8,y),(412,y)])
    def view(data,x0,y0,w,h):
        name,paths,width,height = data
        xs,ys = zip(*(p for path in paths for p in path))
        a,b,c,d = min(xs),max(xs),min(ys),max(ys)
        scale = min((w-38)/max(b-a,.001),(h-30)/max(d-c,.001))
        left = x0+(w-12-scale*(b-a))/2
        right = left+scale*(b-a)
        top = y0+(h-scale*(d-c))/2
        bottom = top+scale*(d-c)
        text(x0+6,y0+8,f"{name}    /    SCALE {scale:.4g}:1")
        for path in paths:
            line([(left+(x-a)*scale,bottom-(y-c)*scale) for x,y in path],.32)
        if name.startswith("PLAN"):
            for label, station in (("A",project.root_bore_offset_mm), ("B",project.span_mm*.5),
                                   ("C",project.span_mm*.85)):
                x = left + (station-a)*scale
                line([(x,top-4),(x,top-1)])
                text(x-1,top-4.5,label,2.8)
        base = bottom+6
        line([(left,bottom+1),(left,base+2),(left,base),(right,base),(right,bottom+1)],.15)
        for x in (left,right):
            line([(x-1,base+1),(x+1,base-1)])
        text((left+right)/2-6,base+5,f"{width:.3f}")
        line([(right+1,top),(right+5,top),(right+5,bottom),(right+1,bottom)],.15)
        text(right+7,(top+bottom)/2+1,f"{height:.3f}",2.9)
    view(elevations[0],8,26,404,72)
    view(elevations[1],8,98,404,68)
    for i,item in enumerate(views):
        view(item,8+134*i,166,134,77)
    text(15,253,f"ROOT BORE   DIA {project.bore_diameter_mm:.3f} THRU    /    X 0.000    Y {project.root_bore_offset_mm:.3f}    /    AXIS Z",3.8)
    text(15,261,f"PROPOSED LINEAR TOLERANCE +/- {tol:.3f} mm    /    SETUP COORDINATES    /    DIMENSIONS GOVERN")
    text(15,277,"GEOMETRY   "+record["geometry_hash"][:16]+"      POSE   "+record["cad_pose_hash"][:16])
    text(15,284,"PACKAGE     "+record["package_hash"][:16]+"      /      FINISHED STEP SECTIONS")
    line([(292,280),(392,280)])
    for x in (292,392):
        line([(x,278),(x,282)])
    text(307,276,"100 mm   /   PRINT AT 100%")
    (stage/"blade-sheet.svg").write_text("\n".join(svg+["</svg>"]),encoding="utf8")
    (stage/"blade-sheet.pdf").write_bytes(pdf("\n".join(ops).encode("ascii")))
