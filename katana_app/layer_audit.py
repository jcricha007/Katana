"""Measured material totals and independent local sections of the STEP stack."""
import csv

from .cad_sections import LineSection


def materials(solids, schedule, net):
    """Keep unlike densities and source revisions separate, including closeouts."""
    rows = {}

    def add(material, density, card, basis, volume):
        key = (material, density, card.get("source", ""), card.get("revision", ""))
        row = rows.setdefault(key, dict(material=material, density_kg_m3=density,
            source=key[2], revision=key[3], nominal_volume_mm3=0., measured_volume_mm3=0.))
        row[basis+"_volume_mm3"] += volume

    remaining = net
    for layer in schedule["layers"]:
        volume = layer["area_mm2"]*layer["thickness_mm"]
        add(layer["material"], layer["density_kg_m3"], layer, "nominal", volume)
        remaining -= volume
    add(schedule["fill_material"] or "unassigned void", schedule["fill_density_kg_m3"],
        {}, "nominal", remaining)
    for item in solids.values():
        if "density_kg_m3" in item:
            add(item["material"], item["density_kg_m3"], item.get("ply", item),
                "measured", item["volume_mm3"])
    for row in rows.values():
        for basis in ("nominal", "measured"):
            row[basis+"_mass_g"] = row[basis+"_volume_mm3"]*row["density_kg_m3"]*1.e-6
        row["mass_change_g"] = row["measured_mass_g"]-row["nominal_mass_g"]
    return list(rows.values())


def compare_intervals(envelope, bodies):
    """Integrate missing, multiply covered and excess lengths independently."""
    events = []
    for name, ranges in [("", envelope), *bodies.items()]:
        for start, end in ranges:
            events.extend(((start, name, 1), (end, name, -1)))
    active = set()
    previous = gap = overlap = excess = 0.
    for t, name, change in sorted(events):
        width = t-previous
        inside = "" in active
        count = len(active)-int(inside)
        if inside and not count:
            gap += width
        if count > 1:
            overlap += width
        if not inside and count:
            excess += width
        if change == 1:
            active.add(name)
        else:
            active.remove(name)
        previous = t
    return gap, overlap, excess


def table(path, rows):
    with path.open("w", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def audit_sections(stage, finished, parts, probes, *, filename="layer-sections.csv"):
    """Compare independent reopened solids along lines between station planes."""
    query = LineSection(finished)
    readers = {name: LineSection(shape) for name, shape in parts.items()}
    extent = finished.BoundingBox().DiagonalLength*2
    rows = []
    for r, label, point, direction in probes:
        row = dict(span_fraction=r, probe=label, x_mm=point[0], y_mm=point[1], z_mm=point[2],
                   gap_mm=None, overlap_mm=None, excess_mm=None, rechecked="", status="measured",
                   original_gap_mm=None, original_overlap_mm=None, original_excess_mm=None, original_status="")
        rows.append(row)
        try:
            measured = {}
            retries = []
            for name, reader in [("finished-blade",query), *readers.items()]:
                before = reader.recovered
                measured[name] = reader.intervals(point, direction, extent)
                if reader.recovered != before:
                    retries.append(name)
            row["rechecked"] = " ".join(retries)
            envelope = measured.pop("finished-blade")
        except ValueError as exc:
            row["original_status"] = f"{name} - {exc}"
            envelope = []
        if envelope:
            values = compare_intervals(envelope,measured)
            if max(values) <= .001:
                row["gap_mm"],row["overlap_mm"],row["excess_mm"] = values
                continue
            row["original_gap_mm"],row["original_overlap_mm"],row["original_excess_mm"] = values
        elif not row["original_status"]:
            row["original_status"] = "No blade material on line"
        # Coincident station seams can also return an even number of false
        # crossings, or no crossings at all. Keep the raw result for review.
        row["rechecked"] = "solid Boolean"
        try:
            envelope = query.solid_intervals(point,direction,extent)
            if not envelope:
                raise ValueError("No blade material on line")
            measured = {key:q.solid_intervals(point,direction,extent) for key,q in readers.items()}
            row["gap_mm"],row["overlap_mm"],row["excess_mm"] = compare_intervals(envelope,measured)
        except (ValueError,RuntimeError) as exc:
            row["status"] = f"Unresolved solid section - {exc}"
    table(stage/filename, rows)
    valid = [row for row in rows if row["gap_mm"] is not None]
    if not valid:
        raise ValueError("No usable layer sections on STEP readback.")
    return dict(measured=len(valid), unresolved=len(rows)-len(valid),
                rechecked=sum(bool(r["rechecked"]) for r in valid),
                **{"max_"+key:max(row[key] for row in valid)
                   for key in ("gap_mm", "overlap_mm", "excess_mm")})
