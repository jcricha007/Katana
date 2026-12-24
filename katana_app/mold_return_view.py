"""Display a completed receiving inspection without changing either folder."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from .session import atomic_write, json_bytes


def show(parent,report):
    window = tk.Toplevel(parent)
    window.title("KATANA | Returned mold")
    page = ttk.Frame(window,padding=14)
    page.pack(fill="both",expand=True)
    ttk.Label(page,text=f"Returned mold    /    {report['status']}    /    mm").pack(anchor="w")
    ttk.Label(page,text=f"Source {report['package_hash'][:16]}    "
              f"Per face {report['surface_mm']:.5f}    STEP limit {report['exchange_mm']:.5f}    "
              f"Reverse stroke {report['required_reverse_mm']:.5f}").pack(anchor="w",pady=6)
    lines = list(report["flags"]) or ["Measured checks complete. Independent engineering review required."]
    lines.append("\nSTEP comparison")
    for role,row in report["exchange"].items():
        lines.append(f"{role.capitalize()}    Bounds drift {row['bounds_shift_mm']:.6f}    "
                     f"Centroid shift {row['centroid_shift_mm']:.6f}    Volume change {row['relative_volume_change']:.4%}")
    if report.get("guides"):
        lines.append("\nRadial fits after variation")
        for row in report["guides"]:
            lines.append(f"{row['half'].capitalize()} {row['guide']}    Diameter {row['diameter_mm']:.5f}    "
                         f"Axis error {row['axis_offset_mm']:.5f}    Remaining {row['remaining_mm']:+.5f}")
    if report.get("pulls"):
        lines.append(f"\nCavity deviation margin {report['cavity_margin_mm']:+.5f}")
        for role,row in report["pulls"].items():
            suffix = " (probe limit)" if row["limited_by_probe"] else ""
            lines.append(f"{role.capitalize()}    Sampled withdrawal margin {row['sampled_margin_mm']:+.5f}{suffix}"
                         f"    Reverse overlap {row['reverse_overlap_mm3']:.6g} mm³")
    lines.extend(("",report["scope"]))
    box = tk.Text(page,wrap="word",width=92,height=23,padx=8,pady=6)
    scroll = ttk.Scrollbar(page,command=box.yview)
    box.configure(yscrollcommand=scroll.set)
    box.insert("1.0","\n".join(lines))
    box.configure(state="disabled")
    def save():
        name = filedialog.asksaveasfilename(parent=window,title="Save new inspection report",
                                            defaultextension=".json",filetypes=[("JSON","*.json")])
        if name:
            try:
                atomic_write(name,json_bytes(report),overwrite=False)
            except (OSError,ValueError) as exc:
                messagebox.showerror("Choose a new filename",str(exc),parent=window)
    controls = ttk.Frame(page)
    controls.pack(side="bottom",fill="x",pady=(8,0))
    ttk.Button(controls,text="Save report...",command=save).pack(side="left")
    ttk.Button(controls,text="Close",command=window.destroy).pack(side="right")
    scroll.pack(side="right",fill="y")
    box.pack(side="left",fill="both",expand=True)
    return window
