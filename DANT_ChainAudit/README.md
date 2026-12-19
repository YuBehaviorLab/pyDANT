# DANT Chain Audit

Inspect the recordings assigned to a DANT cluster, identify weak links and look for missing members across sessions. Chain Audit starts with the complete `Units.csv`. It has no dependency on a pseudopopulation selection or its votes. The source catalog, MAT files and binary files are read-only. A confirmed edit changes a separate set of assignments on disk.

## Start on this Mac

Double-click **Start Chain Audit.command**. Open [Chain Audit](http://127.0.0.1:8770/) if the tab is closed. The launcher finds the paper's `data/Ephys/Units.csv` and opens the binary recording library. Leave the Terminal window open while reviewing. Use one review server per output directory.

1. Select a rat and region and click **View chains**. Use **Data sources** first if you prefer raw arrays, saved SDFs or common-frame templates. Each choice takes effect with **Load recording sets**. The library lists how many sessions with units have a raw array.
2. Start with **Date conflicts** and **Weak links**, or enter a ClusterID or UnitName. **Whole chain** displays all peak traces and autocorrelograms in session order. The timeline aligns **Chain** status with **Behavior** for every session, including empty dates. Hover over a square or focus it with the keyboard to see the date, protocol and cues. Split colors mark mixed sessions.
3. Click the questionable member. It becomes **B** in orange. **A** in blue is a comparison recording. Use **Compare B with** to switch neighbors. Compare both links, the neighbors without B, the probe layout, the ACG and the available task responses. A single weak link cannot establish which recording is incorrect.
4. To approve the current link, click **✓ Approve A–B** beside **Detach B**. The check and local audit date appear immediately. If B clearly belongs elsewhere, choose **Detach B** and confirm. It remains in the export with an empty audited cluster. If the evidence is ambiguous, leave the assignment intact and write a review note.
5. Open **Gaps**, **Before** or **After**. The default search covers every interior vacancy and three sessions at each end. **Search each end** also offers one, seven or all sessions. A singleton can be extended in either direction. **Find misses** ranks the strongest scored candidate per vacancy across the recording set. Its default filter is above 90%. The individual tabs also show unscored candidates.
6. Examine **Donor history** before moving a candidate from another cluster. Overlap means the two clusters have members on some of the same dates. **Move B here** transfers only B after confirmation. The app blocks duplicate sessions in the destination and transfers across known, different shanks. Recheck both clusters after a move.
7. Use **Mark reviewed**, **Hide reviewed** and **Next** to track progress. Left and right arrows step through clusters in the filtered list. Up and down select recordings. **History** shows saved changes. **Undo** reverses the latest action in this recording set, which may belong to another cluster.
8. Click **Export CSV** to save a dated snapshot. The dialog shows its location and offers **Copy folder path**.

### What the check means

**✓ Approve A–B** records that you accept the displayed pair of consecutive members as a match. The link survives a reload or a reversal of A and B. In **Current members**, the check is on the later recording because that row compares it with its predecessor. The cluster heading counts approved links. The Bayes score and its color stay visible. To reverse a decision, select that pair and click **Remove check**.

For example, in [Gavi cluster 7354](http://127.0.0.1:8770/?set=Gavi%20%C2%B7%20M2&cluster=7354&unit=Gavi_20251028_Ch88_Unit1), selecting October 28, 2025 gives two comparisons. Approving October 27–28 leaves the October 28–30 link open. A candidate in a gap or outside the chain must first become a member before its links can be approved. Detaching an endpoint or inserting a member between the two recordings clears that link’s check. Unaffected links keep their dates.

**Mark reviewed** dates a review of the entire cluster and allows an optional note. It controls **Hide reviewed** and **Next** independently of the link checks. Changing membership clears the whole-chain review for each affected cluster. The app records your local audit date separately from the acquisition dates. Older reviews use the local date calculated from the stored time.

### Position across sessions

[Open Robust cluster 1062](http://127.0.0.1:8770/?set=Robust%20%C2%B7%20M2&cluster=1062&unit=Robust_20260824_Ch156_Unit1#positions) for an example. The two panels show the estimated neuron center before and after drift correction. **Probe XY** keeps both spatial axes in µm with identical limits for the two frames. Y increases upward. Gray squares mark probe contacts when a verified site map is available. The positions describe recordings assigned to the cluster. An apparent displacement does not establish movement of a neuron or a tracking error.

- Hover over a point or its date bar to highlight that recording in both panels. The readout shows the raw and corrected XY coordinates and the change in Y (corrected minus raw). Select a member to inspect its waveforms.
- Use **By session** to separate overlapping points. Each session has one slot, regardless of elapsed calendar time. Color runs from early purple to late teal. Gray gaps represent sessions with no chain member. Lines connect consecutive, unambiguous observations on the same shank. Gaps have no interpolated positions.
- The blue circle identifies A. The orange diamond identifies B. A hollow diamond marks a candidate outside the chain. **Whole chain** also lists the raw and corrected coordinates next to each date, peak trace and ACG.

### Reading spike waveforms

[Open the Robust cluster 1036 example](http://127.0.0.1:8770/?set=Robust%20%C2%B7%20M2&cluster=1036&unit=Robust_20260906_Ch81_Unit1#waves). In binary peak-channel mode, B on 6 September leads A on 2 September by two samples. With the original recordings, shifting B right two samples raises r from 0.719 to 0.977. **Aligned** displays the best shift by default. **Unshifted** restores the original timing. The model uses the maximum in both views. The ACG, event responses, original samples and assignments are unaffected.

The site panel displays up to 14 contacts per recording at their measured X and Y coordinates, including staggered columns. Each trace runs left to right in time and negative voltage points down. A and B use the same amplitude scale on the site maps. **Overlay** superposes only matching sites. A single trace means only one side supplies that contact. Select a site to enlarge its traces on their own scale. **Separate** shows two footprints. Independent reference offsets, different shanks and nonoverlapping footprints keep the maps separate. **Raw** and **Drift corrected** switch spatial frames when both are available. The temporal shift is shared by all channels and comes from the scoring mode named above the peak plot.

### Example from Gavi

Choose **Data sources → Use prepared templates → Load recording sets** and open **Gavi · M2**. Search for **7418** (local DANT 99). Select `Gavi_20251111_Ch193_Unit3`. With the current prepared templates, the links to 10 and 12 November 2025 score about 15.4% and 8.8%. The two surrounding recordings score about 98.3% together. Inspect the middle recording and the neighboring sessions before deciding. No edit was applied to this example. Peak-only scoring can give different results.

## Open another experiment

Point **Data sources** at the new `Units.csv` or its containing folder. Supply matching raw and optional folders for that study. Paths are on the server's computer. A restart uses the launch arguments again. The same catalog, assignments and output directory reopen the same review history even if the signal source changes.

| Input | Expected contents |
|---|---|
| `Units.csv` | One row per recording. Required fields are `RatName`, `SessionName`, `ClusterID` and a globally unique `UnitName` (or `UnitID`). Use sortable session names such as YYYYMMDD. Preserve all session suffixes. |
| Recording sets | `Region` and `ProbeID`, if supplied, separate datasets within a rat. Give each independently implanted probe a distinct identifier. A one-to-one `DANT_ID` can provide a local alias. |
| Geometry | Supply numeric `ShankID` and `Depth` in µm. If both `XCorrected_um` and `YCorrected_um` are present they define the distance instead. Missing geometry limits candidate search and disables affected scores. |
| Unit information | `Channel`, `NumInChannel`, optional one-based `Unit` and `MeanFiringRate`. Channel and within-channel number are needed for raw matching unless the name ends in `_Ch<number>_Unit<number>`. |
| `Sessions.csv` | Optional schedule beside the catalog. Include `RatName`, `SessionName` and matching region and probe columns where appropriate. Include sessions with no sorted units if those dates should appear. The timeline uses natural session order. The behavior row reads `TaskFamily`, then `SessionType` or `Task` where available. It also shows `CueTypes` in the session details. Multiple rows or semicolon-separated values can describe a mixed session. Explicit passive listening alongside another protocol adds the Passive color. Matching fields in `Units.csv` supply a fallback. Missing labels appear as Unknown. These labels do not enter the score. |
| `Behavior.csv` | Optional event times beside the catalog. Use `RatName`, `SessionName` and available `PressTime`, `TriggerTime`, `ReleaseTime` fields in ms on the spike clock. If `Performance` is present only `Correct` rows are used. |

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

### Event-aligned spike density functions

Leave **Saved SDF folder** empty to compute responses as you review. Raw mode reads `r.Behavior` labels, label markers, event markers and timings. With `CorrectIndex`, each correct press is paired with its first release before the next press and its first trigger before release or the next press. Otherwise it uses the available named events. Binary mode and raw recordings without usable event markers use `Behavior.csv`. Display rates use 10 ms bins from −300 to +500 ms and Gaussian smoothing with a 25 ms standard deviation.

For precomputed responses, set a folder or click **Use project SDFs**. The reader expects a classic MAT file named `<UnitName>.mat`, matching `s.unit_id`, and `s.sdfs_trials` entries with `outcome` equal to `Correct`. The per-event structs `press`, `trigger` and `release` contain `event_time`, `t_sdf` and `data_sdf`. Saved curves retain their own grid and smoothing. Missing or incompatible files trigger a labeled per-unit fallback. The plot reports the actual source and trial counts. Tasks without these events can still use waveforms, ACGs and the chain editor. To add other task events, adapt the event readers in `sources.py` and the plot labels in `app.js`.

### Optional common-frame templates

**Use prepared templates** points to the matching template cache when available. You can also supply an independent folder containing `<RatName>/units.csv` and `<RatName>/waves.npz`, or a single rat folder. Only these two files are used. The app checks unit identity, rat, session, cluster and available geometry. The NPZ must follow the prepared DANT layout with `unit`, `sites` (x, y, shank), `contacts` and `waves` indexed by unit and frame. Frame 0 is the corrected frame. The lab uses 14 contacts × 64 samples. Scores require at least four shared contacts covering at least half the sum of squared peak-to-peak amplitudes on each side. The multichannel panel then uses these sites. The peak panel still shows the signal from the chosen raw or binary source. Use **Clear optional folders** to return to the standard inputs.

## Interpreting the scores

For each pair the model computes normalized cross-correlation at the five integer lags from −2 through +2 samples. It compares a fixed central window of the first waveform in catalog order with equal-length windows of the other waveform (60 samples for a 64-sample input). Each window is centered and normalized by its Euclidean norm. Shared-site scoring pools the supported contacts and applies one lag to all of them. The largest signed Pearson r enters training and scoring. Exact ties favor the smallest absolute shift. Positive shifts move the displayed B to the right and reversing A and B reverses the reported sign. The display clips shifted samples at the plot edges without wrapping or filling.

The model ranks comparisons within each rat, region and probe. Its three inputs are the maximum waveform Pearson correlation over shifts of up to two samples, positive-lag ACG correlation and spatial separation. For ACGs the reader bins spike differences below 300 ms in 1 ms steps and smooths with a 5 ms Gaussian, using up to 200,000 spikes and 4,999 subsequent spikes per spike. The position label distinguishes corrected XY from absolute depth difference. Scoring requires the same shank and a distance strictly below 100 µm. With unknown geometry the app can still offer same-channel visual comparisons. SDFs never enter the classifier.

Original within-cluster pairs provide provisional positive examples. Nearby distinct units in the same session provide controls. Clusters with a repeated session are omitted from training. Five deterministic folds hold out both original clusters involved in a comparison. Fits require at least 20 positives, 20 controls, 20 background pairs and varying features. The prior uses nearby cross-session opportunities. The model combines empirical likelihood ratios with half-count smoothing and monotonic pooling. See `model.py` and `rat_bayes.py` for the exact calculation.

Scores prioritize visual review. They inherit uncertainty from DANT assignments, feature dependence and probe alignment. They have no independent calibration as identity probabilities. A dash means there is insufficient information to score a pair. A weak link is below 20%. Two weak links around B plus a score above 90% across B trigger **Check both sides**. The lower flank score ranks a gap candidate. An extension uses the nearest endpoint. Several vacancies may suggest the same unit. The app never makes an assignment based on a threshold.

## Files written by Chain Audit

- `runs/cache/` stores derived peak waveforms, ACGs and spike counts keyed by source paths, file sizes, modification times and unit membership.
- `runs/reviews/<id>/decisions.json` saves each confirmed action atomically. The key uses the absolute catalog path, recording set and original unit assignments. Changing these can start a separate history. The exact path is visible below the review.
- `runs/reviews/<id>/exports/<timestamp-id>/Assignments.csv` retains every row for the set with the original `ClusterID`, separate `AuditedClusterID`, `AssignmentStatus`, `ClusterReviewed` and `ClusterReviewDate`. A detached unit has a blank audited ID.
- The same export contains `Actions.csv` for the active actions and notes, `Links.csv` for consecutive member comparisons, and `Audit.json` for the configuration, review and fitted models. In `Links.csv`, `Approved`, `ApprovalDate` (local calendar date) and `ApprovedAtUTC` identify accepted links. `Actions.csv` records both unit names in `unit` and `other` for approvals and withdrawals, with `audit_date` and the UTC timestamp `at`. In `Links.csv`, `WaveRZeroLag` is the unshifted correlation, `WaveR` is the best correlation and `ShiftB_samples` is the corresponding signed shift. Undo removes the most recent action from the current state. Earlier dated snapshots remain intact.

## Command line

Use Python 3.10 or newer with the listed dependencies. From the application directory, on a new machine, run

```sh
python3 -m venv .venv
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
