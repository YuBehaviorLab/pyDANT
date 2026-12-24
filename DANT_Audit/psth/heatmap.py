"""Subset and compare the validated SRT population in two aligned heatmap rows."""
from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
import json
import shlex

import numpy as np
import pandas as pd

from .compute import (BIN, COUNTS, DATA, FPS, HERE, RATES, SEED, TIMES, landmarks, plans,
                      rank_normalize, rebuild, require, validated)

RESULTS = HERE.parent / "results/psth"
CACHE = RESULTS / "validated"
COLORS = ["#062e61", "#2265ad", "#4295c1", "#93c5dc", "#d5e2f0", "#f5f9f3",
          "#fedbc9", "#f7a580", "#d75f4e", "#b5172f", "#68011d"]


def unit_ids(selection):
    """Accept UnitIDs, an audit export, a DataFrame, or a CSV path."""
    if isinstance(selection, (str, Path)):
        if str(selection).lower().endswith(".csv"):
            selection = pd.read_csv(selection, dtype={"UnitID":str})
        else:
            selection = [str(selection)]
    if isinstance(selection,pd.DataFrame):
        require("UnitID" in selection, "CSV needs a UnitID column.")
        if "Action" in selection:
            require(selection.Action.isin(["Keep","Exclude","Hold"]).all(), "Unknown audit action.")
            selection = selection.loc[selection.Action!="Exclude"]
        if "Kept" in selection:
            keep = selection.Kept.astype(str).str.lower()
            require(keep.isin(["1","0","true","false"]).all(), "Expected Kept to be true or false.")
            selection = selection.loc[keep.isin(["1","true"])]
        selection = selection.UnitID.tolist()
    ids = list(selection)
    require(ids and all(isinstance(v,str) and v.strip() for v in ids),"Select at least one valid UnitID.")
    ids = [v.strip() for v in ids]
    require(len(ids)==len(set(ids)),"Duplicate UnitID in selection.")
    return ids


@dataclass
class Comparison:
    rat: str
    reference: str
    seed: int
    units: pd.DataFrame
    panels: list
    refs: dict
    report: dict
    data: Path


def compare(selection, *, rat=None, reference="original", seed=SEED, data=DATA,
            cache=CACHE, workers=4, auto_selection=None):
    """Reproduce Step 6 once, then compare all Step 4 rows in scope to a subset."""
    data = Path(data)
    require(reference in ("original","subset"), "Choose original or subset landmarks.")
    table, z, refs, report = validated(cache,data,workers=workers)
    mask = np.ones(len(table),bool) if rat is None else table.RatName.eq(rat).to_numpy()
    require(mask.any(), "Unknown rat.")
    def choose(source):
        ids = unit_ids(source)
        extra = set(ids)-set(table.UnitID)
        require(not extra, "UnitID outside Step 4: "+str(sorted(extra)[:3]))
        selected = table.UnitID.isin(ids).to_numpy() & mask
        require(selected.any(),"No selected units for this rat.")
        return selected
    keep = choose(selection)
    units = table.loc[mask,["UnitID","RatName","SessionName","ClusterID","PopulationRow"]].copy()
    units["Kept"] = keep[mask]
    if auto_selection is not None:
        units["AutoKept"] = choose(auto_selection)[mask]
    if reference=="subset" or seed!=SEED:
        if reference=="subset":
            refs = landmarks(z["medians"][keep])
        draw,_ = plans(table,data,seed)
        z = rank_normalize(rebuild(table.loc[mask],draw,refs,data,workers))
    else:
        # Reuse validated Python SDFs. Filter the stable global ranking in population order.
        z = {k:a[mask] for k,a in z.items() if k!="order"}
        rows = np.flatnonzero(np.isfinite(z["RankingPeak70RiseTimeMs"]) & (z["counts"][:,1:]>0).all(axis=1))
        z["order"] = rows[np.argsort(z["RankingPeak70RiseTimeMs"][rows],kind="stable")]
    units[list(COUNTS)] = z["counts"]
    for name in ("CenterHz","RangeHz","DenominatorHz","RankingPeakTimeMs",
                 "RankingPeak70RiseTimeMs","RankingPeak70ThresholdHz"):
        units[name] = z[name]
    panels = []
    for stage,active in (("Before",np.ones(len(units),bool)),("After",keep[mask])):
        ordered = z["order"][active[z["order"]]]
        rank = np.full(len(units),np.nan)
        rank[ordered] = np.arange(1,len(ordered)+1)
        units["HeatmapRank"+stage] = pd.array(rank, dtype="Int64")
        panels.append((stage,int(active.sum()),[z[k][ordered] for k in RATES[1:]]))
    units["HeatmapIncluded"] = units.HeatmapRankBefore.notna()
    return Comparison(rat or "All rats", reference,seed,units,panels,refs,report,data)


def render(c,base):
    from matplotlib import rc_context
    from matplotlib.figure import Figure
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    from matplotlib.cm import ScalarMappable
    from matplotlib.ticker import MaxNLocator, StrMethodFormatter

    palette = LinearSegmentedColormap.from_list("Step6a",COLORS,N=256)
    ink,soft,teal = "#152f42","#435e70","#00695e"
    norm = Normalize(-.5,.5)
    with rc_context({"font.family":"DejaVu Sans","font.size":8,"text.color":ink,
                     "axes.labelcolor":ink,"xtick.color":ink,"ytick.color":ink,
                     "pdf.fonttype":42,"pdf.compression":9,"axes.linewidth":.55}):
        fig = Figure(figsize=(8.15,8.6), facecolor="white")
        fig.text(.093,.959,"M2 population activity",weight="bold",size=15)
        fig.text(.955,.959,c.rat,weight="bold",size=13,color=teal,ha="right")
        label = "Original population" if c.reference=="original" else "Selected subset"
        fig.text(.093,.932,f"{label} landmarks  ·  Same trial split and normalization in both rows",color=soft,size=8.5)
        for col,(x,w) in enumerate(((.093,.342),(.478,.4275))):
            fp = FPS[col]
            fig.text(x+w/2,.885,("750 ms FP   ·   held-out trials","1,500 ms FP   ·   all trials")[col],
                     weight="bold",ha="center",size=10)
            times = TIMES[fp]
            for y,(stage,count,matrices) in zip((.512,.113),c.panels):
                matrix = matrices[col]
                n = len(matrix)
                h = .292
                if col==0:
                    fig.text(x,y+h+.045,stage,weight="bold",size=10.5,color=teal)
                    desc = f"{count:,} units" if n==count else f"{n:,} plotted of {count:,} units"
                    if stage=="After":
                        desc += f"   ·   {len(c.units)-count:,} excluded"
                    fig.text(x+.089,y+h+.045,desc,color=soft,size=8.5)
                ax = fig.add_axes([x,y,w,h])
                if n:
                    ax.imshow(matrix,extent=((times[0]-BIN/2)/1000,(times[-1]+BIN/2)/1000,n+.5,.5),
                              aspect="auto",origin="upper",interpolation="none",cmap=palette,norm=norm)
                    ax.set_ylim(n+.5,.5)
                else:
                    ax.text(.5,.5,"No eligible heatmap rows",transform=ax.transAxes,ha="center",va="center")
                ax.set_xlim(times[0]/1000,2)
                ax.set_xticks([-1,0,1,2])
                ax.tick_params(length=2.4,width=.55,labelsize=7.5,pad=3)
                if col==0 and n:
                    ticks = MaxNLocator(nbins=4,integer=True).tick_values(1,max(2,n))
                    ticks = [1]+[int(v) for v in ticks if .14*n < v <= .88*n and v>1]
                    ax.set_yticks(sorted(set(ticks+[n])))
                    ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
                    ax.set_ylabel("Unit rank",size=8)
                else:
                    ax.set_yticks([])
                ax.spines[["top","right","left"]].set_visible(False)
                ax.spines["bottom"].set_color(soft)
                events = c.refs[fp]/1000
                names = ("Press","Trigger","Release","Port entry")
                for i,(event,name) in enumerate(zip(events,names)):
                    ax.axvline(event,ls=(0,(1.1,2.4)),lw=.55,color="#192734",alpha=.8)
                    offset = (0, -7, 8, 0)[i]
                    if i==3 and event>1.65:
                        offset = -10
                    ax.annotate(name, (event,1), xycoords=("data","axes fraction"),
                                xytext=(offset,6),textcoords="offset points",size=7,ha="center",va="bottom",
                                arrowprops=dict(arrowstyle="-",lw=.55,color=soft,shrinkA=0,shrinkB=1),
                                color=soft,annotation_clip=False)
        for y in (.512,.113):
            cb = fig.colorbar(ScalarMappable(norm=norm,cmap=palette),cax=fig.add_axes([.924,y,.012,.292]),
                              ticks=[-.5,0,.5])
            cb.outline.set_visible(False)
            cb.ax.tick_params(labelsize=7,length=2,width=.5)
            cb.set_label("Normalized rate",size=7.5,labelpad=4)
        fig.text(.5,.058,"Warped time from trigger (s)",ha="center",size=9)
        fig.text(.5,.023,"Units ordered by the 70% rising edge on the 750 ms ranking trials",ha="center",size=8,color=soft)
        fig.savefig(base.with_suffix(".pdf"),metadata={"Title":f"{c.rat} | M2 population activity before and after selection"})
        fig.savefig(base.with_suffix(".png"),dpi=600)
        fig.clear()


def save(c, folder, *, context=None, published_folder=None):
    """Write a figure, row ledger and a same-stem reproducibility note outside Data."""
    folder = Path(folder).resolve()
    require(not folder.is_relative_to(c.data.resolve()),"Write figures outside the original Data directory.")
    folder.mkdir(parents=True, exist_ok=True)
    name = c.rat.replace(" ","_")+"_population_PSTH"
    base = folder/name
    c.units.to_csv(base.with_suffix(".csv"),index=False)
    render(c,base)
    summary = dict(scope=c.rat,stem=name,reference=c.reference,seed=c.seed,
                   before=len(c.units),kept=int(c.units.Kept.sum()),
                   plotted=[len(p[2][0]) for p in c.panels],
                   landmarks_ms={str(k):v.tolist() for k,v in c.refs.items()},
                   validation=c.report,context=context or {})
    base.with_suffix(".json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    published = Path(published_folder or folder).resolve()
    cmd = ["python","psth/plot_population.py","--csv",str(published/(name+".csv")),
           "--reference",c.reference,"--seed",str(c.seed),"--data",str(c.data),"--out",str(published/"rerun")]
    if c.rat!="All rats":
        cmd.extend(["--rat",c.rat])
    refs = "\n".join(f"- FP {fp} ms uses "+", ".join(f"{x:.6f}" for x in targets)+" ms."
                     for fp,targets in c.refs.items())
    omitted = ", ".join(c.units.loc[~c.units.HeatmapIncluded,"UnitID"]) or "None"
    note = f"""# {c.rat} population activity before and after selection

The top row contains {summary['before']:,} Step 4 units ({summary['plotted'][0]:,} plotted). The bottom row retains {summary['kept']:,} units ({summary['plotted'][1]:,} plotted). An excluded unit has no after rank. The CSV records the precise subset used here, including any unresolved recordings that remain in the audit copy.

The left column shows held-out 750 ms trials. The right column shows all eligible 1,500 ms trials. Ranking trials supply each unit's mean, range plus 5 Hz and rising edge. Both rows share the {c.reference} landmarks in press, trigger, release and port-entry order.

{refs}

**Units without an eligible rising edge or enough trials**
{omitted}

## Inputs and code

- Read-only inputs in `{c.data}` include `Units_M2_SRT_selected.csv`, `SDFs/<UnitID>.mat` and the Step 6 population MAT, unit timing and trial split files in `Population/`.
- `{HERE}/compute.py` rebuilds and validates the SDFs. `{HERE}/heatmap.py` selects and plots the rows.
- `{name}.pdf` and `{name}.png` show the same comparison. `{name}.csv` lists the units and ranks. `{name}.json` records the landmarks, validation errors and available review counts at generation time.

## Reproduce the panels

Run from `{HERE.parent}` in the m2fig environment. The command reads this snapshot and writes a separate copy.

```sh
{shlex.join(cmd)}
```
"""
    base.with_suffix(".md").write_text(note)
    return summary
