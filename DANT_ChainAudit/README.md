# DANT Chain Audit

Inspect the recordings assigned to a DANT cluster, identify weak links and look for missing members across sessions. Chain Audit starts with the complete `Units.csv`. It has no dependency on a pseudopopulation selection or its votes. The source catalog, MAT files and binary files are read-only. A confirmed edit changes a separate set of assignments on disk.

## Start

Use Python 3.11 and the dependencies in [requirements.txt](requirements.txt). Follow the [command-line setup](#command-line) once. On macOS, double-click **Start Chain Audit.command** to reopen the app. With no catalog selected, open **Data sources** and point to your `Units.csv`. [Reopen the browser](http://127.0.0.1:8770/) while the server is running. Use one server per output directory.

Check the scoring label when comparing results. **38 sites** uses two peak-centered windows and filters training positives by matched PSTH. **Peak channel** and **Shared corrected sites** use the original training rules. The [38-site setup](#using-the-38-site-model) requires additional inputs.

1. Select a rat and region and click **View chains**. Use **Data sources** first if you prefer raw arrays, saved SDFs or common-frame templates. Each choice takes effect with **Load recording sets**. The library lists how many sessions with units have a raw array.
2. Start with **Date conflicts** and **Weak links**, or enter a ClusterID or UnitName. **Whole chain** displays all peak traces and autocorrelograms in session order. The timeline aligns **Chain** status with **Behavior** for every session, including empty dates. Hover over a square or focus it with the keyboard to see the date, protocol and cues. Split colors mark mixed sessions.
3. Click the questionable member. It becomes **B** in orange. **A** in blue is a comparison recording. Use **Session A** in **Compare B with** to pick any other recording date in this chain, including dates before or after B. The quick buttons return to the adjacent members. A distant comparison changes only the display. The same picker is available for a gap or endpoint candidate. Compare both links, the neighbors without B, the probe layout, the ACG and the available task responses. A single weak link cannot establish which recording is incorrect.
4. To approve a consecutive link, press **A** or click **✓ Approve A–B** beside **Detach B**. The check and local audit date appear immediately. If B clearly belongs elsewhere, choose **Detach B** and confirm. It remains in the export with an empty audited cluster. If the evidence is ambiguous, leave the assignment intact and write a review note.
5. Open **Gaps**, **Before** or **After**. The default search covers every interior vacancy and three sessions at each end. **Search each end** also offers one, seven or all sessions. A singleton can be extended in either direction. **Find misses** ranks the strongest scored candidate per vacancy across the recording set. Its default filter is above 90%. The individual tabs also show unscored candidates.
6. Examine **Donor history** before moving a candidate from another cluster. Overlap means the two clusters have members on some of the same dates. **Move B here** transfers only B after confirmation. The app blocks duplicate sessions in the destination and transfers across known, different shanks. Recheck both clusters after a move.
7. Use **Mark reviewed**, **Hide reviewed** and **Next** to track progress. Left and right arrows step through clusters in the filtered list. Up and down select recordings. **History** shows saved changes. **Undo** reverses the latest action in this recording set, which may belong to another cluster.
8. Click **Export CSV** to save a dated snapshot. The dialog shows its location and offers **Copy folder path**.

### Whole-chain comparison

**Members → Whole chain** opens all dated members. **Overview** shows peak waveforms, ACGs and positions. **Waveforms** shows every member’s available sites in probe geometry, with a shared amplitude scale. The panel uses the same local contacts as the pair viewer. Peak-only data are labeled. **PSTH** shows the event-aligned mean spike density functions with a shared rate scale. **Rasters** shows the contributing spikes, earliest event first. Choose an event to compare that same alignment across the chain. A missing event is labeled and silent trials remain visible. Select any date to make it B in the pair view. These views leave the membership and approvals unchanged.

#### Which recording changed?

1. Choose **Whole chain → Waveforms → Overlay**. Each recording retains its own waveform at its original sample times. Orange highlights one recording. Hover over a date or an enlarged trace, then click to pin it. **Inspect as B** opens that recording for comparison.
2. Uncheck dates to hide them, or choose **A + B only** for the pair you selected on the map. **Separate** gives each visible recording its own card. Use **All dates** to restore hidden recordings. The visibility settings last until the dialog closes. These controls never average traces, merge tracks or save review actions.
3. The large plot starts with each recording's peak channel, which can change across sessions. Select a probe site to compare the same X and Y across days. Missing sites contribute no trace. Use **Peak channels** to return. The site maps share a voltage scale. Each enlarged comparison keeps fixed axes while you hide dates. **Raw** and **Drift corrected** switch spatial coordinates when both sets are available. The peak traces retain their original timing in either spatial view. For an aligned comparison, open A and B in the main viewer.
4. When the shank, geometry or spatial frame cannot be matched, compare the peak traces and use **Separate** for the individual maps. Interpret the score alongside task changes, probe motion and the ACG.

The **A** shortcut only approves an unapproved link. It does nothing in text fields, menus, dialogs and distant comparisons. Only **Remove check** or **Undo** can reverse an approval directly.

### Screening for false matches

Select **P(same) map** beside **Whole chain**, or open the same tab inside **Whole chain**. The grid compares every current member with every other member of this cluster, including distant sessions. It shows each unordered pair twice, once in each orientation. Each row is B and each column is A. The dark diagonal marks self-comparisons. Stripes mean the model could not score that pair. Hover for the dates and score, choose **Show percentages** for numerical labels or click a cell to inspect that pair. The outline marks the current A and B. Same-session conflicts can be inspected but cannot be approved as links. The matrix uses the audit model's screening scores and refreshes after membership changes.

From the map, choose **Overlay waveforms** to examine the traces. The left column shows each member’s median score against the other scored members. Hiding traces does not change this statistic.

**Export CSV** writes AllPairs.csv (each unordered comparison once) and MemberSupport.csv (per recording, including its median and the median among the remaining members). The cluster filters **Weak across chain**, **Possible outliers** and **Conflicting groups** use the current assignments and refresh after edits.

A DANT cluster can be connected through intermediate recordings even with weak direct comparisons. DANT uses its own similarity and clustering. The independent audit model scores each cross-session pair and excludes unavailable comparisons and same-day conflicts. Every threshold below is a provisional screening choice.

* Low support requires at least three scores with at least 80% coverage, at least 80% below 20%, and none above 90%. A possible outlier also requires the other members to have at least three comparisons, at least 80% coverage and median above 90%, with no group conflict.
* Complete linkage forms candidate groups with every score at least 50% and at least one above 90%. Missing comparisons cannot join groups. Two groups conflict if cross-group coverage reaches 80% and at least 80% of the scored cross-group pairs fall below 20%. These groups may be small, overlap in time or reflect slow drift. The number of contrasts does not estimate a cell count.
* Inspect the waveform footprint, position, ACG, duration and task context across groups. Look for competing units on the same date. One low score or a task transition is insufficient for detachment. Use **Detach B** only after review. The audit never auto-splits or edits original assignments.

### What the check means

**✓ Approve A–B** records that you accept the displayed pair of consecutive members as a match. The link survives a reload or a reversal of A and B. In **Current members**, the check is on the later recording because that row compares it with its predecessor. The cluster heading counts approved links. The Bayes score and its color stay visible. To reverse a decision, select that pair and click **Remove check**.

In a three-member chain, approving the first link leaves the second link open. A candidate in a gap or outside the chain must first become a member before its links can be approved. Detaching an endpoint or inserting a member between the two recordings clears that link’s check. Unaffected links keep their dates.

**Mark reviewed** dates a review of the entire cluster and allows an optional note. It controls **Hide reviewed** and **Next** independently of the link checks. Changing membership clears the whole-chain review for each affected cluster. The app records your local audit date separately from the acquisition dates. Older reviews use the local date calculated from the stored time.

### Position across sessions

The two panels show the estimated neuron center before and after drift correction. **Probe XY** keeps both spatial axes in µm with identical limits for the two frames. Y increases upward. Gray squares mark probe contacts when a verified site map is available. The positions describe recordings assigned to the cluster. An apparent displacement does not establish movement of a neuron or a tracking error.

- Hover over a point or its date bar to highlight that recording in both panels. The readout shows the raw and corrected XY coordinates and the change in Y (corrected minus raw). Select a member to inspect its waveforms.
- Use **By session** to separate overlapping points. Each session has one slot, regardless of elapsed calendar time. Color runs from early purple to late teal. Gray gaps represent sessions with no chain member. Lines connect consecutive, unambiguous observations on the same shank. Gaps have no interpolated positions.
- The blue circle identifies A. The orange diamond identifies B. A hollow diamond marks a candidate outside the chain. **Whole chain** also lists the raw and corrected coordinates next to each date, peak trace and ACG.

### Reading spike waveforms

**Aligned** displays the best shift by default. **Unshifted** restores the original timing. The model uses the maximum in both views. The ACG, event responses, original samples and assignments are unaffected.

In the historical template mode the site panel displays up to 14 contacts per recording at their measured X and Y coordinates, including staggered columns. Each trace runs left to right in time and negative voltage points down. A and B use the same amplitude scale on the site maps. **Overlay** superposes only matching sites. A single trace means only one side supplies that contact. Select a site to enlarge its traces on their own scale. **Separate** shows two footprints. Independent reference offsets, different shanks and nonoverlapping footprints keep the maps separate. **Raw** and **Drift corrected** switch spatial frames when both are available. The temporal shift is shared by all channels and comes from the scoring mode named above the peak plot.

## Open another experiment

Point **Data sources** at the new `Units.csv` or its containing folder. Supply matching raw and optional folders for that study. Paths are on the server's computer. A restart uses the launch arguments again. The same catalog, assignments and output directory reopen the same review history even if the signal source changes.

| Input | Expected contents |
|---|---|
| `Units.csv` | One row per recording. Required fields are `RatName`, `SessionName`, `ClusterID` and a globally unique `UnitName` (or `UnitID`). Use sortable session names such as YYYYMMDD. Preserve all session suffixes. |
| Recording sets | `Region` and `ProbeID`, if supplied, separate datasets within a rat. Give each independently implanted probe a distinct identifier. A one-to-one `DANT_ID` can provide a local alias. |
| Geometry | Supply numeric `ShankID` and `Depth` in µm. If both `XCorrected_um` and `YCorrected_um` are present they define the distance instead. Missing geometry limits candidate search and disables affected scores. |
| Unit information | `Channel`, `NumInChannel`, optional one-based `Unit` and `MeanFiringRate`. Channel and within-channel number are needed for raw matching unless the name ends in `_Ch<number>_Unit<number>`. |
| `Sessions.csv` | Optional schedule beside the catalog. Include `RatName`, `SessionName` and matching region and probe columns where appropriate. Include sessions with no sorted units if those dates should appear. The timeline uses natural session order. The behavior row reads `TaskFamily`, then `SessionType` or `Task` where available. It also shows `CueTypes` in the session details. Multiple rows or semicolon-separated values can describe a mixed session. Explicit passive listening alongside another protocol adds the Passive color. Matching fields in `Units.csv` supply a fallback. Missing labels appear as Unknown. These labels do not enter the score. |
| `Behavior.csv` | Optional event times beside the catalog. Use `RatName`, `SessionName` and available `PressTime`, `TriggerTime`, `ReleaseTime` and `RewardTime` fields in ms on the spike clock. If `Performance` is present only `Correct` rows are used. |

### Supplying position data

For a new study, place an optional `positions.csv` beside `Units.csv`. Include one row per available recording, with a unique `UnitName` and columns `XRaw_um,YRaw_um,XCorrected_um,YCorrected_um` in a common probe coordinate system. The reader checks any supplied identity columns against the catalog. If `MotionShift_um` is present, the reader checks `YCorrected_um = YRaw_um − MotionShift_um` to 0.002 µm. Rows with missing or inconsistent coordinates have no plotted point. A sidecar changes the display only. Including corrected XY in the main catalog also selects XY distance for scoring, as described above.

The app prioritizes complete coordinate columns in the configured reference or catalog, then a sidecar. Otherwise the M2 installation can use its prepared per-rat DANT table in `docs/8_dant_qc/DANT_Audit/browser/cache`. The automatic lookup requires measured DANT motion, matching unit identities, original clusters, shanks and depths, and checks that corrected Y equals −Depth. It reads no selection or review files. The binary view can use the matching raw and corrected waveform frames for display after checking the template IDs and contact geometry. The scoring source stays as configured. Without paired estimates, the app shows catalog depth by session when available. No site coordinate is substituted for a neuron position.

### Choose one source of spikes and waveforms

**Binary files beside Units.csv** reads times from `SpikeTimes.bin` (also accepts `Spiketimes.bin`) and peak-channel traces separately from `Waveforms.bin`. Both are little-endian float64. Spike times are in ms and the lab's peak traces are 64 samples in µV. All nonempty traces in a set must have the same length, greater than eight samples. Use zero-based byte offsets and counts of values. The app joins by UnitName, so file order can differ.

| Index | CSV fields |
|---|---|
| `SpikeTimesIndex.csv` | `UnitName,OffsetBytes,NumSpikes` |
| `WaveformsIndex.csv` | `UnitName,OffsetBytes,NumSamples` |

The lab's v7.3 `SpikeTimesIndex.mat` and `WaveformsIndex.mat` also work. A CSV takes precedence. If present, `CorrectedWaveforms.bin`, `CorrectedWaveformsIndex.mat` and `ChannelLocations.bin` supply multichannel plots. Their reference offsets may vary between clusters. By default the score uses the peak waveform.

**Raw r arrays** reads one `RTarray_<RatName>_<SessionName>.mat` for every session with units in that set. The default location is `data/r_arrays` next to `data/Ephys`. It supports the lab's v7.3 reference layout and ordinary MATLAB structs. The reader checks the first two columns of `r.Units.SpikeNotes` against channel and within-channel number, verifies `Unit` when supplied and reads `r.Units.SpikeTimes(i).timings` in ms and `wave_mean` as channels × samples. It takes the finite channel with the largest peak-to-peak amplitude. The optional `ChanMap` provides geometry. Raw waveforms retain their source units. If some files are missing, switch to binary mode or supply a complete raw folder.

### Event-aligned spike rasters and spike density functions

In a comparison, click **Rasters & SDF ↓**. The default **Raster + SDF** view shows a separate raster for each recording above the mean firing rates. A is blue and B is orange. Use **All events** to enlarge a single alignment or **SDF only** for the compact view. These controls change only the display.

- Each row is one occurrence of that event, earliest first within the recording. Rows with no spikes remain blank. Row numbers are local to each event and recording. Equal row numbers across panels do not imply matched trials.
- The dashed line marks time zero. Each tick is an original spike in the interval from −300 ms inclusive to +500 ms exclusive. Hover to see the row number, spike count and time of the nearest spike in that row. A spike can appear in multiple windows if events overlap.
- The panel shows only events available in A or B. A missing event is labeled separately from a recorded event with no spikes. The labels give counts for each alignment and the data source below the plots.

**Computed curves.** Leave **Saved SDF folder** empty. The app uses 10 ms bins and Gaussian smoothing with a 25 ms standard deviation. Each curve and its raster use the same events.

- In binary mode, spike times come from the selected unit in `SpikeTimes.bin`. Event times come from `Behavior.csv` for that rat and session. When `Performance` is present, the app keeps only `Correct` rows. A missing time omits that event alone.
- In raw mode the app uses `r.Units.SpikeTimes(i).timings` and `r.Behavior`. With lever presses and `CorrectIndex`, it takes the first release and first valve opening before the next press, and the first trigger before release or the next press. Otherwise it uses all named events. Reward uses `ValveOnset` when defined or the `Reward` marker. In sessions without lever presses, counts may include extra valve openings that are absent from the trial table. If raw event markers are unavailable, the app looks for `Behavior.csv`.

**Saved curves.** Set a folder or click **Use project SDFs**. Each classic MAT file must be named `<UnitName>.mat` with matching `s.unit_id`. For each event (`press`, `trigger`, `release`, `reward` or `poke`), a row comes from a `Correct` entry in `s.sdfs_trials` with a valid `event_time`, `t_sdf` and `data_sdf`. Poke and Reward are separate alignments. Rasters use original binary or raw spikes relative to those same event times in ms. The mean curve keeps the saved time grid and smoothing and is drawn only where samples exist in the display window. Missing or incompatible files trigger a labeled fallback for that unit. Task responses do not enter the matching score.

### Optional common-frame templates

**Use prepared templates** points to the matching template cache when available. You can also supply an independent folder containing `<RatName>/units.csv` and `<RatName>/waves.npz`, or a single rat folder. These two files support the legacy view. Expanded data use the matching windows_v1 library and catalog PSTHs. The app checks unit identity, rat, session, cluster and available geometry. The NPZ must follow the prepared DANT layout with `unit`, `sites` (x, y, shank), `contacts` and `waves` indexed by unit and frame. Frame 0 is the corrected frame. The historical cache used 14 contacts × 64 samples. Scores require at least four shared contacts covering at least half the sum of squared peak-to-peak amplitudes on each side. The multichannel panel then uses these sites. The peak panel still shows the signal from the chosen raw or binary source. Use **Clear optional folders** to return to the standard inputs.

## Interpreting the scores

### Waveform and label checks

On the drift-corrected grid, locate the largest peak-to-peak trace for each unit. Take the nearest 38 supported sites on its shank. First concatenate the samples from **both** recordings at A's sites and compute Pearson r. Repeat at B's sites. Pick one lag from −2 through +2 samples that maximizes the arithmetic mean of the two correlations. Equal scores favor the smallest absolute lag. All sites use that same lag. The audit uses this mean for both training and prediction.

Each window needs at least four paired traces and at least 50% of its anchor's summed squared peak-to-peak amplitude. Blank sites beyond the recorded depth range contribute no samples. One incomplete direction leaves the mean and P(same) unavailable. Use **Both windows** for the union or **Full shank** for context. The 14 nearest, 14 strongest of the local 38, 40 nearest and raw views recalculate the displayed r only. The prediction always uses the corrected 38-site mean.

Fit a separate model for each rat. For same-track training examples, require matched PSTH r ≥ 0.50. Use correct cued trials, with at least 12 per condition per recording, matched by task, family, cue type, foreperiod and extra-tone settings. For each common condition compute the finite press, trigger and release correlations separately (−300 to +500 ms, 10 ms bins, Gaussian SD 25 ms), then average those correlations. Flat curves have no correlation. Exclude pooled curves. An absent or low matched correlation removes the positive label and leaves the pair available for scoring.

Nearby distinct units in the same session remain controls. Estimate the prior before filtering positives, within the training folds. Hold out both test clusters. The predictors remain waveform r, ACG r and corrected XY distance. The scores inherit uncertainty in DANT labels. A PSTH cutoff favors repeatable task responses in the training set. Keep a sensitivity analysis without the cutoff when studying response stability.


For each pair the model computes normalized cross-correlation at the five integer lags from −2 through +2 samples. It compares a fixed central window of the first waveform in catalog order with equal-length windows of the other waveform (60 samples for a 64-sample input). Each window is centered and normalized by its Euclidean norm. Shared-site scoring pools the supported contacts and applies one lag to all of them. For the 38-site model the largest mean r enters training and scoring. Exact ties favor the smallest absolute shift. Positive shifts move the displayed B to the right and reversing A and B reverses the reported sign. The display clips shifted samples at the plot edges without wrapping or filling.

The model ranks comparisons within each rat, region and probe. Its three inputs are the maximum waveform Pearson correlation over shifts of up to two samples, positive-lag ACG correlation and spatial separation. For ACGs the reader bins spike differences below 300 ms in 1 ms steps and smooths with a 5 ms Gaussian, using up to 200,000 spikes and 4,999 subsequent spikes per spike. The position label distinguishes corrected XY from absolute depth difference. Scoring requires the same shank and a distance strictly below 100 µm. With unknown geometry the app can still offer same-channel visual comparisons. No task response is a predictor. The 38-site model uses PSTHs to filter positive training labels.

Original within-cluster pairs provide provisional positive examples. Nearby distinct units in the same session provide controls. Clusters with a repeated session are omitted from training. Five deterministic folds hold out both original clusters involved in a comparison. Fits require at least 20 positives, 20 controls, 20 background pairs and varying features. The prior uses nearby cross-session opportunities. The model combines empirical likelihood ratios with half-count smoothing and monotonic pooling. See `model.py` and `rat_bayes.py` for the exact calculation.

Scores prioritize visual review. They inherit uncertainty from DANT assignments, feature dependence and probe alignment. They have no independent calibration as identity probabilities. A dash means there is insufficient information to score a pair. A weak link is below 20%. Two weak links around B plus a score above 90% across B trigger **Check both sides**. The lower flank score ranks a gap candidate. An extension uses the nearest endpoint. Several vacancies may suggest the same unit. The app never makes an assignment based on a threshold.

## Files written by Chain Audit

- `runs/cache/` stores derived peak waveforms, ACGs and spike counts keyed by source paths, file sizes, modification times and unit membership.
- `runs/reviews/<id>/decisions.json` saves each confirmed action atomically. The key uses the absolute catalog path, recording set and original unit assignments. Changing these can start a separate history. The exact path is visible below the review.
- `runs/reviews/<id>/exports/<timestamp-id>/Assignments.csv` retains every row for the set with the original `ClusterID`, separate `AuditedClusterID`, `AssignmentStatus`, `ClusterReviewed` and `ClusterReviewDate`. A detached unit has a blank audited ID.
- The same export contains `Actions.csv` for the active actions and notes, `Links.csv` for consecutive member comparisons, and `Audit.json` for the configuration, review and fitted models. In `Links.csv`, `Approved`, `ApprovalDate` (local calendar date) and `ApprovedAtUTC` identify accepted links. `Actions.csv` records both unit names in `unit` and `other` for approvals and withdrawals, with `audit_date` and the UTC timestamp `at`. In `Links.csv`, `WaveRZeroLag` is the unshifted correlation, `WaveR` is the best correlation and `ShiftB_samples` is the corresponding signed shift. Undo removes the most recent action from the current state. Earlier dated snapshots remain intact.

## Command line

From the `DANT_ChainAudit` directory in a clone of the lab fork, run

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest -v
.venv/bin/python app.py --units "/study/data/Ephys/Units.csv" --source binary
```

For raw arrays with a saved SDF folder, run

```sh
.venv/bin/python app.py --units "/study/data/Ephys/Units.csv" \
  --source r --r-dir "/study/data/r_arrays" --sdf-dir "/study/sdfs" \
  --out "/study/chain_reviews" --port 8770
```

Omit `--sdf-dir` for on-demand computation. Use `--reference "/study/templates"` for verified common-frame templates. Use `--no-browser` to start only the localhost server. Press Control-C in its terminal to stop it.



## Using the 38-site model

Start from a prepared lab catalog. Under `/study/templates/<RatName>/` supply the matching `units.csv`, `waves.npz`, expanded `windows_v1/` and `data/` with the condition-specific `catalog.js` and `session_*.js`. Expanded templates must be prepared from full waveforms and the original DANT motion estimates. Cropped templates alone cannot recover missing sites. These study files are not distributed here.

```sh
.venv/bin/python app.py --units /study/data/Ephys/Units.csv \
  --source binary --reference /study/templates --out /study/chain_reviews
```

Choose a recording set and check for **38 sites**. The app fits the model when the set opens. Missing matched conditions can leave a fold without enough positive examples. Use the coverage information and individual windows to investigate unscored pairs. For the separate lab duplicate review, `export_window_models.py` exports the held-out fits and screen scores. Use it only with a compatible prepared M2 study.

## Review three selected sessions

This optional view requires an M2 project with existing Step 12a manifests. Skip it for ordinary whole-chain review. The three-session viewer reads the complete binary catalog from `data/Ephys/Units.csv`, the prepared templates from `docs/8_dant_qc/DANT_Audit/browser/cache` and the manifests below from `Results/Fig_M2Ephys_SRTST/Data/Stability` under the same project root.

- `Step12a_sessions.csv` specifies three chronological dates A, B and C per rat.
- `Step12a_same_neurons_38.csv` lists the eligible triples, unit identifiers, pair measurements and scores. For older projects the viewer also understands `Step12a_same_neurons.csv`. The study-specific manifest generator is separate.

```sh
.venv/bin/python app.py --units /study/data/Ephys/Units.csv --three-sessions --port 8772
```

On a Mac with the app inside the project, **Start Three Sessions.command** also opens the [three-session viewer](http://127.0.0.1:8772/). It checks the identities, dates, correlations and positions against the catalog and keeps the original within-rat scores. It never fits a model on the selected triples.

1. Choose a rat. **All three** displays the measured footprints and ACGs. Use **Separate** and **Overlay** or select any pair. **Positions** shows the three dates before and after drift correction.
2. Choose **Keep** (K) for a convincing match, **Hold** (H) if uncertain or **Reject** (R) for a mismatch. Clear returns a track to pending. Keys 1–3 choose pairs, 0 returns to all three and P shows positions.
3. Each choice updates `Step12a_decisions.csv` beside the manifests. The footer shows the path. This keeps the separate full-chain review history intact.
