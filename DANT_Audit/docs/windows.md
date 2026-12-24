# Review with 38 sites around each peak

This optional analysis refits the match scores for an existing screen. Run [steps 1–3](../README.md#1-install) with this version of the software first. Keep the original selection, model, candidate files and run IDs. A new checkout leaves older study copies unchanged. For a study built with an earlier release, make a new study directory from its inputs.

## 1. Check the inputs

Use the same `PY` and `RUN` variables as in the main guide. The 38-site option supports one M2 catalog per animal with `Region=M2`. Provide the original MATLAB v7.3 RTarrays including `wave_mean` and the physical channel map for every session. Include the matching `WaveformsIndex.mat` or `WaveformsIndex.csv` beside `Waveforms.bin`. The condition-specific PSTHs come from the prepared browser catalog. A cropped 14-contact template cannot supply the missing contacts.

The model exporter is included in the neighboring [DANT_ChainAudit](../../DANT_ChainAudit/README.md) folder. Run the following commands from `pyDANT/DANT_Audit` in the lab checkout.

```sh
CHAIN="$(cd ../DANT_ChainAudit && pwd)"
test -f "$CHAIN/export_window_models.py"
APP="$RUN/DANT_Audit"
git -C "$CHAIN" rev-parse HEAD
```

## 2. Prepare the waveforms and fit the model

Stop the review server before refreshing a study. In the same shell, run the following block. It reads the animal names from `rats.txt` in a single call so the training summary covers every animal.

```sh
(
  set -e
  cd "$APP"
  set --
  while IFS= read -r rat; do
    set -- "$@" "$rat"
  done < "$RUN/rats.txt"
  "$PY" -B browser/prepare_windows.py "$@"
  "$PY" -B "$CHAIN/export_window_models.py" \
    --units "$RUN/data/Ephys/Units.csv" --cache "$APP/browser/cache" \
    --audit "$APP" --selection "$RUN/Results/Fig_M2Ephys_SRTST/Data/selected.csv" "$@"
  cat browser/cache/training_38.csv
)
```

Check `browser/cache/<rat>/windows_v1/validation.csv` for the number of comparable sites and the maximum error against the original waveforms. Preparation stops if that error reaches 0.001 µV. The command refuses to overwrite a library. When reopening the same verified study, skip preparation and fitting. If the inputs change, use a fresh study directory. The expanded libraries can take several gigabytes.

Check how many positive training examples survived in `training_38.csv`. Too few qualifying examples in a training fold can leave a pair unscored. A blank probability means the model has insufficient evidence.

## 3. Review and save

Use a port different from the original study. On macOS, double-click `Start 38-site audit.command` in the study's DANT_Audit folder. It uses the Python environment that created the study and port 8776. The command-line equivalent is

```sh
"$PY" -B "$APP/server.py" --windows --port 8776 --no-browser
```

Open [the 38-site review](http://127.0.0.1:8776/?view=saved). Confirm the banner before voting. The new port keeps browser votes separate. Use the same browser profile and port when you resume. The saved LDA, q+, pilot flags and track graph still describe the original screen. The current pair probability, automatic labels and counts use the refit. Additional candidates appear in **Extra pairs**. Use the original server for a new screen.

Follow [the review steps](../README.md#4-review), then choose **Save final CSV**. The new table is `$APP/results/curation_38/audited_kept.csv`. The original table remains in `results/curation/`. From `pyDANT/DANT_Audit`, verify the new table with

```sh
"$PY" -B tools/verify_dant_audit.py --windows \
  --app "$APP" --port 8776 --report "$RUN/rule_met_both_kept_38.csv"
```

Keep the setup manifest, the pyDANT commit, model files, screen and dated snapshot with the resulting table. The optional report needs a new filename for each check.

## What the score means

Each recording supplies the 38 nearest sites around its largest peak-to-peak trace on the corrected shank. At each time lag from −2 to +2 samples, the software concatenates the paired traces in A's neighborhood to compute one Pearson correlation and repeats the computation in B's neighborhood. It chooses the lag with the largest mean of those two correlations. Both neighborhoods need at least four shared traces and at least half of the anchor's summed squared peak-to-peak amplitude. Unsupported sites outside the recorded depth range are left blank. The other site counts and the raw view change the displayed comparison only.

For each animal, the classifier uses waveform correlation, ACG correlation and corrected XY separation. Training positives must share the original track and have matched PSTH r ≥ 0.50. The filter compares correct cued conditions with at least 12 trials on each side, averaging valid press, trigger and release correlations. Nearby distinct recordings from the same session provide controls. Both original clusters in each test pair are held out. PSTH similarity filters the positive training examples and does not enter the three predictors. This filter can favor repeatable responses. Check sensitivity to the filter when interpreting response stability. Treat the score as a review aid.
