# DANT App

Track neurons across recording sessions from a local browser. Select one animal and implant, inspect the available dates, and run the included [pyDANT engine](../README.md) on the RTarrays. Each run saves a MATLAB v7.3 `spikeInfo.mat`, a `Units.csv` catalog and a replayable Jupyter notebook. Source files stay unchanged. The optional reference catalog is used only after tracking.

![Six synthetic sessions selected in DANT App with the completed run summary](docs/screenshots/run.png)

## Install and start

Use Python 3.11 or newer. The lab repository includes the engine and the app. If you already have the lab checkout, open its `DANT_App` folder and skip the clone step.

```sh
git clone https://github.com/YuBehaviorLab/pyDANT.git
cd pyDANT/DANT_App
```

The app finds `pyDANT/Runner.py` and `settings.json` in the parent checkout. To choose another compatible engine, set `PYDANT_HOME` to its root before launching. The engine must expose `spikeInfo2npy`, `runDANT` and `runDANTMultiShank`.

On macOS double-click **Start DANT App.command**. It builds a local virtual environment on first use. Leave its window open. [Reopen the app](http://127.0.0.1:8771/) if you close the tab. On another system run these commands from the app folder.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest -q
.venv/bin/python app.py
```

On Windows the interpreter is `.venv\Scripts\python.exe`. File paths can be typed when a system file picker is unavailable. The server listens only on loopback. Never share this port or run an unknown engine or notebook.

## Try the synthetic example

From the app folder, run the following command once after installing the dependencies.

```sh
.venv/bin/python examples/make_demo.py
```

Scan the new `demo/` folder, select all six dates for **Demo**, keep the default repair and behavior settings, and click **Run pyDANT**. The generator creates 244 simulated recordings on 96 sites and intentionally blanks 16 interior traces. It refuses to overwrite an existing demo directory. Use **Review waveforms** to compare the measured neighbors, the flat original trace and the kriging estimate. Both screenshots use these simulated inputs. The example illustrates the workflow and cannot establish tracking accuracy.

![Probe layout and donor weights for a blank simulated channel between two measured contacts](docs/screenshots/waveforms.png)

## Run one rat

1. **Browse** to an RTarray folder or paste a path and click **Scan**. Subfolders are searched for `RTarray_<rat>_YYYYMMDD.mat`. Select the animal and two or more dates. Resolve duplicate files for the same rat and date first. Every selected day must contribute a usable unit. Start with representative sessions before processing an entire implant.
2. **Region** adds a label. Use physical Y bounds in µm and shank selection to restrict a run. Only connected sites with the same shank, X and Y in every selected session are retained and reordered by coordinates. Peak sites outside this intersection are recorded in `Excluded.csv`. Check bank changes carefully. The shipped engine asks for 38 shared sites per shank. Very sparse data or short runs can fail to yield an estimable motion or cluster solution.
3. **Check and repair supported gaps with kriging** is the default. Use **Check only** on identical dates as the control. Check the resulting waveform browser and compare co-memberships with and without repair. The app passes only finite templates to pyDANT.
4. Use the RTarray event stream, supply a trial CSV or skip behavioral features. An optional previous `Units.csv` with RatName, UnitName and numeric ClusterID enables comparison by pairs of unit names. Each engine uses its own cluster numbering.
5. Select the destination or keep the default `runs/`. Choose **Run pyDANT**. Inspect **Run log**, **Review waveforms** and **Open folder**. Each launch gets a timestamped directory. Large jobs can require substantial memory for templates and pairwise matrices. Running the app on a full rat requires more resources than a small test.
6. In [DANT_ChainAudit](../DANT_ChainAudit/README.md) choose **Data sources**, the run's `Units.csv`, and either its binary files or the original r folder. The raw source shows original unfilled templates. Use the waveform QC browser to identify estimated sites. Preserve the run folder, its settings and the later audit export separately. The tables here contain all tracked input units, including unpaired recordings.

After selecting one representative recording per track, use [DANT_Audit](../DANT_Audit/README.md) to check for duplicates across tracks. Its [input guide](../DANT_Audit/docs/inputs.md) lists the additional study files required for that step.

## Waveform correlation

In **Tracking settings**, choose **Best lag · ±2 samples**, **Best lag · ±1 sample** or **Zero lag · full waveform**. The initial choice comes from `waveformCorrection.max_lag_samples` in the connected pyDANT checkout. Older engines without this option show a disabled selector. With the current lab checkout, ±2 uses the central 60 of 64 samples at each site. The same signed time shift applies to every site in the pair during motion fitting and final clustering. Zero lag uses the full traces.

The run records the choice in `config.json`, `settings.json` and `run.ipynb`. In `DANT_Output/waveform_lag_samples.npy`, element `[i, j]` shifts recording j relative to i, in input order. Positive means later. Cross-shank placeholders are zero.

**Pre-DANT waveform check** is independent of lag selection. The app calls the native pyDANT detector when available and otherwise uses its bundled detector. It applies the selected policy once to the run's copy of `spikeInfo.mat` before conversion, updates the peak-site exports and saves the ledger in `WaveformQC/`. The subsequent array-level screen has `bad_channel_mode = "off"` to avoid double filling. In a direct pyDANT run, leave `bad_channel_mode = "repair"` to screen the input arrays.

## Input conventions

Classic MATLAB structs and v7.3 RTarrays must contain `r.Units.SpikeNotes` with channel, unit on channel and quality. Only quality 1 enters tracking. `r.Units.SpikeTimes(j).timings` is in milliseconds. `wave_mean` has site rows and sample columns. Use one consistent sample count and sampling rate throughout. Supply `r.Units.ChanMap`, `r.ChanMap` or a sibling `catgt_Exp_g0/chanMap.mat`. The map uses xcoords, ycoords, kcoords, connected and chanMap. Missing kcoords defaults to one shank and missing connected assumes all sites. Without channel IDs the reported one-based map rows are explicitly marked. Inputs must have the same physical coordinate convention across dates.

Behavior uses correct press and release pairs indexed by one-based CorrectIndex and all valve onsets. Labels and LabelMarkers identify the events, with marker codes 3, 5 and 6 when labels are absent. A CSV may contain several rats. Include RatName, SessionName, Performance, PressTime, ReleaseTime and RewardTime on the spike clock in ms. The app selects correct pairs and all finite rewards. Check whether rewards mean valve opening in your task. `Events.csv` records events used for features, with no fabricated trial rows.

The lab Step8 convention rounds to 1 ms, collapses repeated spikes within that millisecond and discards events at or before 500 ms. Each ±500 ms window has 1,001 samples aggregated into 1,000 bins. MATLAB's 250-point Gaussian window has SD 50 ms and edge normalization. Three blocks, press, release and reward, form the PETH. Missing blocks remain NaN. When any PETH is incomplete or flat, the app disables the behavioral feature throughout that run. The effective settings and status record this. Motion confidence intervals are opt-in. The run uses one worker and seed 0. The selected pyDANT settings supply the other parameters.

## How the waveform check works

The self-contained `waveform_qc/` module adapts the lab's DANT_touchup 0.2.0. Screening occurs after shared-site extraction and before any location, motion or clustering step. The target must have both vertical neighbors at the native spacing in its column, on its original shank. Both must reach 20% of the unit peak, the smaller must reach 35% of the larger and their correlation must reach 0.90. Require at least three measured, sufficiently strong, matching donors within 45 µm horizontally and three pitches vertically. Exclude suspected replicated contacts from the donor set. The estimate uses the zero-shift Laplacian kernel in `Spikes.krigWaveform`, with scales 20 and 30 µm and diagonal ridge 0.01. No prediction serves as a donor.

A replacement needs an all-NaN or flat trace, or independent evidence of a distant, nearly identical contact across at least eight units of this session and shank. The observed peak-to-peak amplitude must be at most 20% of the prediction. Ambiguous weak signals up to 40% are logged for review. Ends, absent contacts, missing flanks and unsupported holes are never extrapolated. Unresolved nonfinite samples stop tracking and appear in `WaveformQC/unresolved.csv`. A suppression score ranks evidence and has no probability interpretation. Repaired values are estimates. An apparent improvement in pair similarity alone cannot verify identity.

## Saved files and replay

- `Units.csv` and `Unit.csv` are identical. Join on UnitName. The original sorter label remains fixed. Channel in the MAT is the one-based peak on the retained grid. ChannelR is the original channel label. ClusterID is unique per unpaired unit even when the native IdxCluster is −1. Motion-corrected Y equals raw Y minus the motion estimate. Depth is minus corrected Y.
- `spikeInfo.mat` contains the actual input. When repairs were made, `spikeInfo_original.mat` holds the input before repair. `WaveformQC/index.html`, `png/`, `repairs.csv`, `candidates.csv`, `traces.npz` and `run.json` document predictions, donor IDs, weights and parameters.
- `SessionsUsed.csv`, `Sites.csv`, `SiteChannels.csv`, `Excluded.csv`, `Events.csv`, binary spike and peak waveform files with indexes, and the optional filtered behavior table describe the run. The full native output is in `DANT_Output/`. With a reference, use `ReferencePairs.csv` and `ReferenceUnits.csv` to inspect disagreements on shared units.
- Open `run.ipynb` in VS Code from that run folder. Select a kernel with the packages listed in the run's `requirements.txt` and run all cells. Alternatively use `python run.py` in the run folder. Both replay the same snapshotted engine and extraction code in a new sibling directory. Original input paths, file hashes, versions and settings are in `config.json`, `environment.json` and `settings.json`. Keep the original inputs accessible. Replay checks input and code hashes. Exact results on another platform depend on the numerical libraries.
- Keep data, logs, exported notebooks and run folders private. The source tree ignores its local environment and default outputs. Only copy the application code into a software repository.
