# DANT_Audit

DANT_Audit helps a reviewer spot neurons that may have been counted twice when a chronic recording was split across DANT tracks. It compares spike waveforms, autocorrelograms (ACGs), motion-corrected locations and task responses across days. A local browser shows each pair alongside the two recording histories.

Start with **one selected recording per track**. The audit writes a separate CSV of retained recordings, an exclusion ledger and a dated review snapshot. The source recordings and original DANT tracks stay intact.

This release expects the Yu Behavior Lab Neuropixels SRT export described in [Input files](docs/inputs.md). The included task definitions use 750 and 1,500 ms foreperiods. For a different task, adapt trial selection, event alignment and representative criteria before interpreting scores. No lab recordings, cached measurements, reviewer decisions or fitted models are included.

## 1. Install

This app is included in the YuBehaviorLab fork of pyDANT. Use Python 3.11 on a system that supports symbolic links. The versions in [requirements.txt](requirements.txt) were tested on macOS. If you already cloned the lab fork, start in its `DANT_Audit` folder and skip the first two lines.

```sh
git clone https://github.com/YuBehaviorLab/pyDANT.git
cd pyDANT/DANT_Audit
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

## 2. Make a study

First [assemble the export](docs/inputs.md). Replace the example paths below and choose an unused port. Run these commands from `pyDANT/DANT_Audit`. Keep the study **outside** the pyDANT checkout. The setup helper checks IDs, indices, trial counts and probe type. It copies the software and small input tables and links the original data. Keep the source drive accessible.

```sh
PY="$PWD/.venv/bin/python"
DATA="$HOME/recordings/Rat01/input"
RUN="$HOME/recordings/Rat01/audit-01"
PORT=8771
"$PY" -B tools/new_audit.py --input "$DATA" --out "$RUN"
```

Compare the printed rat, session and selection counts with your records. After changing the inputs, choose a new RUN. To reopen an unchanged study, set the same variables and skip to section 4.

## 3. Prepare the catalog, screen all dates and fit the model

Keep the following commands in the same shell. Run one block at a time and check for errors. The numeric tags identify software-specific cache directories. Keep them as shown.

```sh
(
  set -e
  cd "$RUN/DANT_Audit"
  while IFS= read -r rat; do
    "$PY" -B features/code/s01_unit_features.py --rat "$rat" --tag 20261214
  done < "$RUN/rats.txt"
  "$PY" -B browser/dant_audit_agent.py --prepare all
  "$PY" -B browser/dant_audit_agent.py --check
)
```

Every rat should finish with zero sessions left. Resolve any waveform mapping, DANT motion or probe geometry errors first.

```sh
INV=results/population_screen_20261216
FIT=results/rat_bayes_20261216
(
  set -e
  cd "$RUN/DANT_Audit"
  while IFS= read -r rat; do
    "$PY" -B longitudinal.py "$rat"
  done < "$RUN/rats.txt"
  "$PY" -B screen_population.py --port "$PORT" --out "$INV"
  cat "$INV/by_rat.csv"
)
```

Check that `selected` equals `cataloged` in `$RUN/DANT_Audit/$INV/inputs.json`. For each rat with n sessions, expect n(n−1)/2 cross-date comparisons. Full counts refer to candidate pairs in the complete catalog. Direct counts refer to pairs of selected representatives.

```sh
(
  set -e
  cd "$RUN/DANT_Audit"
  "$PY" -B train_rat_bayes.py --runs-from "$INV/inputs.json" --out "$FIT"
  "$PY" -B population_counts.py --out "$FIT/before_votes"
  cat "$FIT/before_votes/model_validation.csv"
  cat "$FIT/before_votes/by_rat_and_threshold.csv"
)
```

Inspect held-out controls and missing measurements before choosing a threshold. The [review guide](docs/review.md) explains the evidence and validation columns. Fit each rat independently.

### Optional 38-site review

For a study with the full raw waveforms, follow [the 38-site instructions](docs/windows.md) after step 3. This uses both peak neighborhoods and fits a separate set of models with the matched-PSTH filter. It keeps the original screen available. Use the separate launch and verification commands in that guide.

## 4. Review

```sh
(
  cd "$RUN/DANT_Audit" &&
  "$PY" -B server.py --port "$PORT" --no-browser
)
```

Leave the server running and open [the rat list on port 8771](http://127.0.0.1:8771/?view=saved). Substitute your port if different. Use the same host, port and browser profile to resume.

1. Choose the rule under **Auto Same** and select **View results**. Check automatic matches with conflicting dates first.
2. Open **Decision needed** and choose **Inspect pair**. Compare the actual selected IDs and both track histories.
3. Press **S** for Same, **D** for Different or **U** for Unsure. **Next decision** includes cases you opened without voting. An automatic match requires no vote to accept it.
4. Resolve pending votes and group conflicts. Check **Rule met, both kept** in both **Pseudopopulation** and **Extra pairs**. [See how a manual group affects other exclusions](docs/review.md#when-both-recordings-survive).

The default mode runs locally without an API key. The optional `--enable-openai` flag requires a separately supplied environment key and panel confirmation. Using it can send the question and selected evidence to an external service. Leave it off for local-only analysis.

## 5. Save and verify

Click **Save final CSV** and check the displayed path and total. This saves **every rat** in this study. While decisions remain, **Save curation CSV** writes a dated draft. Browser storage alone does not update the final CSV.

Stop the server with Control-C in its Terminal. From `pyDANT/DANT_Audit`, run the verification step.

```sh
"$PY" -B tools/verify_dant_audit.py \
  --app "$RUN/DANT_Audit" --port "$PORT" \
  --report "$RUN/rule_met_both_kept.csv"
```

Use `$RUN/DANT_Audit/results/curation/audited_kept.csv` for analysis. Archive the entire dated snapshot, model, screen inventory and setup.json. The optional report is created only for qualifying pairs with both IDs retained. Choose a new filename for another check or omit `--report`. Restart the same server to use its Inspect links.

## Scope

- [Input files and example manifests](docs/inputs.md)
- [Scoring, reviewer controls, exports and recovery](docs/review.md)
- [38-site waveform comparison and refitting](docs/windows.md)
- [Optional before-and-after population heatmaps](psth/README.md) require a compatible Step 6 activity cache and per-unit spike data.
- [Upstream DANT](https://github.com/jiumao2/DANT) provides the tracking output. This audit can flag possible duplicates and cannot guarantee neuronal identity or exhaustive detection.
