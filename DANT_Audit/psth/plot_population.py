#!/usr/bin/env python3
"""Standalone demonstration and CLI for the Python Step 6 comparison."""
import argparse
from pathlib import Path
import sys

if __package__ in (None,""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from psth import compare, save, validated
from psth.compute import DATA, SEED
from psth.heatmap import CACHE, RESULTS
import pandas as pd


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    src = cli.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv",type=Path,help="UnitID table, Kept CSV or Audit CSV")
    src.add_argument("--ids",nargs="+",help="Selected UnitIDs")
    src.add_argument("--validate",action="store_true",help="Rebuild and validate all units")
    src.add_argument("--demo",action="store_true",help="Sample up to 40 units for the specified rat")
    cli.add_argument("--rat",help="Limit both rows to one rat")
    cli.add_argument("--reference",choices=["original","subset"],default="original")
    cli.add_argument("--seed",type=int,default=SEED)
    cli.add_argument("--out",type=Path,default=RESULTS/"comparison")
    cli.add_argument("--data",type=Path,default=DATA)
    cli.add_argument("--cache",type=Path,default=CACHE)
    cli.add_argument("--workers",type=int,default=4)
    args = cli.parse_args()
    if args.validate:
        print(validated(args.cache,args.data,force=True,workers=args.workers)[-1])
        return
    auto = None
    if args.demo:
        if not args.rat:
            cli.error("--demo requires --rat")
        ids = pd.read_csv(args.data/"Units_M2_SRT_selected.csv").UnitID
        ids = ids[ids.str.startswith(args.rat+"_")]
        selected = ids.sample(n=min(40,len(ids)),random_state=SEED).tolist()
    elif args.csv:
        selected = pd.read_csv(args.csv)
        if "AutoKept" in selected:
            auto = selected[["UnitID","AutoKept"]].rename(columns={"AutoKept":"Kept"})
    else:
        selected = args.ids
    result = compare(selected,rat=args.rat,reference=args.reference,seed=args.seed,
                     data=args.data,cache=args.cache,workers=args.workers,auto_selection=auto)
    summary = save(result,args.out)
    print(f"{summary['scope']} | {summary['before']} to {summary['kept']} units | {args.out.resolve()}")


if __name__=="__main__":
    main()
