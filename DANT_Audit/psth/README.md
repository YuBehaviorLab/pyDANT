# Before-and-after population heatmaps

This optional analysis expects the lab’s Step 6 SRT cache. The core audit and reviewer work without that cache. Set `SRT_DATA` to a directory containing all of the following files from the same selection.

```text
Units_M2_SRT_selected.csv
Population/Step6_SRT_population_activity.mat
Population/Step6_SRT_population_trial_split.csv
Population/Step6_SRT_population_unit_timing.csv
SDFs/<UnitID>.mat
```

The activity cache uses MATLAB v7.3. The per-unit files must contain the expected MATLAB structure named `s`. The [loader](compute.py) defines the fields, trial filters, session ordering, reference landmarks and cache checks.

Run from `pyDANT/DANT_Audit` with the Python environment activated. Use the same RUN as the [main procedure](../README.md). Set the environment variable before starting the local server to enable the same input for the heatmap buttons.

```sh
export SRT_DATA="$HOME/recordings/Rat01/step6"
python -B psth/plot_population.py --validate --cache "$RUN/validated"
python -B psth/plot_population.py \
  --csv "$RUN/DANT_Audit/results/curation/audited_kept.csv" \
  --reference original --cache "$RUN/validated" --out "$RUN/heatmaps"
```

The first command checks the Python reconstruction against the cache using the saved splits. The second compares the original selection with the retained rows. Use `--rat Rat01` for one animal, `--ids` for a list of UnitIDs instead of the CSV or `--reference subset` to recalculate landmarks for the selection.

Firing rates use 5-ms bins and Gaussian smoothing with a 25-ms standard deviation. Piecewise time warping aligns press, trigger, release and reward-port entry. The ranking half of 750-ms trials defines the rising-edge order and normalization. The left column displays held-out 750-ms trials and the right column uses all eligible 1,500-ms trials. The plot, row-level CSV, metadata and matching Markdown report are saved under the chosen output folder. Keep these derived files outside the source checkout.
