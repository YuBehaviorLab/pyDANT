"""Export spatial waveform maps and an offline, searchable review browser."""

from functools import lru_cache
from itertools import groupby
import json
from pathlib import Path

import h5py
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def channel(site):
    return "Ch" + str(site["ch"]) if site["ch"] != "" else "Site " + str(site["id"])


def samples(trace):
    # Display precision only. Full-precision predictions are in traces.npz.
    return [float(f"{v:.6g}") if np.isfinite(v) else None for v in trace]


def records(rows, arrays, source, sites, mapping, geometry):
    """Use original acquisition geometry, including gaps. Never sort by channel ID."""
    with h5py.File(source) as h:
        s = h["spikeInfo"]
        xyz = np.column_stack(
            [
                h[s[f][()].ravel()[0]][()].ravel()
                for f in ("Xcoords", "Ycoords", "Kcoords")
            ]
        )
        refs = s["Waveform"][()].ravel()
        active = mapping(sites, len(xyz), xyz)
        _, pitches = geometry(xyz)
        key = lambda r: r["row_1based"]
        for k, group in groupby(sorted(rows, key=key), key=key):
            group = list(group)
            top = group[0]
            ids = (
                active[top["session_index"]]
                if sites
                else dict.fromkeys(range(len(xyz)), "")
            )
            w = h[refs[k - 1]][()].T
            fixes = {}
            included = set()
            for r in group:
                i = r["site_1based"] - 1
                r["png"] = f"png/row_{k:06d}.png"
                fix = dict(
                    new=samples(arrays[k - 1, i][1]),
                    oldAmp=r["original_ptp"],
                    amp=r["predicted_ptp"],
                    ratio=r["observed_fraction"],
                    corr=r["neighbor_r"],
                    evidence=r["evidence"],
                    twin=r["twin_channel"],
                    twinSite=r["twin_site"],
                    err=r["twin_error"],
                    n=r["session_units"],
                    lo=r["below_site"],
                    hi=r["above_site"],
                    donors=json.loads(r["donor_sites"]),
                    weights=json.loads(r["kriging_weights"]),
                )
                fixes[i] = fix
                included.update(z - 1 for z in fix["donors"])
            # Show both columns, extra measured waveforms beyond donors, and
            # the full span between repairs. Do not collapse unrecorded rows.
            low = min(xyz[i, 1] - 4 * pitches[i] for i in fixes)
            high = max(xyz[i, 1] + 4 * pitches[i] for i in fixes)
            show = [
                j for j in ids if xyz[j, 2] == top["shank"] and low <= xyz[j, 1] <= high
            ]
            if not (set(fixes) | included) <= set(show):
                raise ValueError("Map would omit a target or a donor")
            cells = []
            for j in sorted(show, key=lambda j: (-xyz[j, 1], xyz[j, 0])):
                cell = dict(
                    id=j + 1,
                    ch=ids[j],
                    x=float(xyz[j, 0]),
                    y=float(xyz[j, 1]),
                    wave=samples(w[j]),
                )
                if j in fixes:
                    cell["fix"] = fixes[j]
                cells.append(cell)
            yield dict(
                row=k,
                unit=top["unit_id"],
                session=top["session_index"],
                date=top["date"],
                shank=top["shank"],
                peak=top["peak_channel"],
                action=top["action"],
                png=top["png"],
                cells=cells,
            )


@lru_cache(None)
def font(size, bold=False):
    from matplotlib import get_data_path

    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(str(Path(get_data_path()) / "fonts" / "ttf" / name), size)


def plot_map(unit, path):
    """Put the trace centres at physical x and y, with the probe tip below."""
    ink, muted, teal, copper, blue = (
        "#183448",
        "#516879",
        "#006d62",
        "#be4d1c",
        "#295f94",
    )
    cells = unit["cells"]
    targets = [c for c in cells if "fix" in c]
    donors = {j for c in targets for j in c["fix"]["donors"]}
    xs = sorted({c["x"] for c in cells})
    ys = sorted({c["y"] for c in cells})
    dx = min(np.diff(xs)) if len(xs) > 1 else 32
    dy = min(np.diff(ys))
    # Equal spatial scale on both axes. Adapt to staggered arrays.
    zoom = max(12, 360 / dx, 134 / dy)
    cw = int(dx * zoom)
    rh = int(dy * zoom)
    mw = int((xs[-1] - xs[0]) * zoom) + cw
    mh = int((ys[-1] - ys[0]) * zoom) + rh
    sw = 500
    width = max(1140, 140 + mw + sw)
    height = max(900, 210 + mh, 320 + len(targets) * 305)
    canvas = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(canvas)

    def label(x, y, s, size=18, color=ink, bold=False, anchor="lm"):
        d.text(
            (int(x), int(y)), str(s), font=font(size, bold), fill=color, anchor=anchor
        )

    def line(x, y, x2, y2, col="#ccdbe2", lw=1):
        d.line((x, y, x2, y2), fill=col, width=lw)

    label(32, 40, unit["unit"], 28, ink, True)
    label(
        width - 32,
        40,
        f"Row {unit['row']}   /   Shank {unit['shank']}   /   {unit['action'].capitalize()}",
        19,
        muted,
        False,
        "rm",
    )
    label(32, 85, "Measured", 18, ink, True)
    label(170, 85, "Kriging donor", 18, blue, True)
    label(356, 85, "Observed at target", 18, copper, True)
    label(581, 85, "Kriged estimate", 18, teal, True)
    line(26, 111, width - 26, 111)
    ox, oy = 111, 167
    label(ox - 12, 139, "y (µm)", 17, muted, True, "rm")
    for x in xs:
        label(
            ox + cw / 2 + (x - xs[0]) * zoom,
            139,
            f"x = {x:g} µm",
            18,
            muted,
            True,
            "mm",
        )
    for y in ys:
        label(
            ox - 12, oy + rh / 2 + (ys[-1] - y) * zoom, f"{y:g}", 18, muted, False, "rm"
        )
    values = [
        v
        for c in cells
        for a in [c["wave"], c.get("fix", {}).get("new", [])]
        for v in a
        if v is not None
    ]
    high = max(0, max(values))
    low = min(0, min(values))
    for c in cells:
        x = ox + (c["x"] - xs[0]) * zoom
        y = oy + (ys[-1] - c["y"]) * zoom
        fix = c.get("fix")
        flag = c["id"] in donors
        color = teal if fix else blue if flag else ink
        d.rounded_rectangle(
            (x + 4, y + 4, x + cw - 4, y + rh - 4),
            radius=10,
            fill="#e5f5f0" if fix else "#f1f6fb" if flag else "#fafbfc",
            outline=teal if fix else "#d4e1eb",
            width=3 if fix else 1,
        )
        label(x + 17, y + 25, channel(c), 18, color, True)
        label(
            x + cw - 18,
            y + 25,
            "Target" if fix else "Donor" if flag else "Measured",
            16,
            color,
            False,
            "rm",
        )
        yval = lambda v: y + 48 + (high - v) / (high - low) * (rh - 71)
        line(x + 17, yval(0), x + cw - 17, yval(0), "#bdcfd8")

        def trace(data, col, lw):
            part = []
            for n, v in enumerate(data):
                if v is None:
                    part = []
                    continue
                point = (x + 18 + (cw - 36) * n / (len(data) - 1), yval(v))
                if part:
                    d.line((part, point), fill=col, width=lw)
                part = point

        if fix:
            trace(fix["new"], teal, 4)
        trace(c["wave"], copper if fix else color, 3)
    sx = width - sw + 14
    label(sx, 142, "Why this site?", 23, ink, True)
    lookup = {c["id"]: channel(c) for c in cells}
    for n, c in enumerate(targets):
        f = c["fix"]
        y = 190 + n * 305
        label(sx, y, f"{channel(c)}    ·    Site {c['id']}", 22, teal, True)
        label(
            sx,
            y + 37,
            f"Between {lookup[f['lo']]} and {lookup[f['hi']]}    ·    r = {f['corr']:.3f}",
            18,
        )
        label(
            sx, y + 72, f"{len(f['donors'])} measured donors on this shank", 18, muted
        )
        prev = f"{f['oldAmp']:.2f}" if f["oldAmp"] != "" else "Missing"
        label(sx, y + 112, "Peak-to-peak amplitude", 17, muted, True)
        label(sx, y + 147, f"{prev}   →   {f['amp']:.2f}", 22, ink, True)
        label(sx, y + 184, f"Observed fraction    {f['ratio']:.1%}", 18)
        twin = (
            "Ch" + str(f["twin"]) if f["twin"] != "" else "site " + str(f["twinSite"])
        )
        status = (
            f"Resembles {twin} across {f['n']} units"
            if f["evidence"] == "session_twin"
            else (
                "Flat original trace"
                if f["evidence"] == "flat"
                else "No finite samples"
            )
        )
        label(sx, y + 221, status, 18, muted)
        line(sx, y + 256, width - 30, y + 256)
    y = 190 + len(targets) * 305
    for text in [
        "Shared scale for all channels",
        f"Samples 0–{len(cells[0]['wave'])-1}   ·   Range {low:.1f} to {high:.1f}",
        "Amplitude in input units",
        "Larger y is farther from the probe tip.",
        "Both axes use the same spatial scale.",
    ]:
        label(sx, y, text, 17, muted)
        y += 32
    canvas.save(path, compress_level=3)


def render(out, rows, arrays, cmd, source, sites, mapping, geometry):
    (out / "png").mkdir()
    units = list(records(rows, arrays, source, sites, mapping, geometry))
    for unit in units:
        path = out / unit["png"]
        plot_map(unit, path)
        contacts = ", ".join(channel(c) for c in unit["cells"] if "fix" in c)
        path.with_suffix(".md").write_text(
            f"# {unit['unit']} · DANT row {unit['row']}\n\n[Figure]({path.name}) shows {contacts} and adjacent recorded "
            f"contacts in their physical positions, with larger y farther from the tip. All traces share one amplitude scale. "
            "Green estimates use zero-shift Laplacian kriging of measured donors (blue). Orange shows observed targets. "
            "See [the browser](../index.html#row="
            + str(unit["row"])
            + ") for individual weights and the [ledger](../candidates.csv) for evidence. "
            "Source files and hashes are in [run.json](../run.json). The original flanks and estimate are in [traces.npz](../traces.npz). "
            "The scripts are waveform_qc/touchup.py, kriging.py and gallery.py. Reproduce from the run folder in a new sibling directory.\n\n"
            f"```bash\n{cmd}\n```\n",
            encoding="utf-8",
        )
    template = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    payload = json.dumps(units, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    (out / "index.html").write_text(
        template.replace("/*UNIT_DATA*/[]", payload), encoding="utf-8"
    )
