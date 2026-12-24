# Input files for a new study

The audit starts after spike sorting, motion correction, DANT tracking and the selection of one recording per original track. Put the complete recording catalog in `Ephys` and only the chosen representatives in `selected.csv`. A DANT assignment table by itself does not contain the waveforms, motion and spike data needed to reproduce the screen.

## Folder layout

```text
input/
  rats.csv
  selected.csv
  Behavior_reviewed.csv
  Ephys/
    Units.csv
    Sessions.csv
    Behavior.csv
    SpikeTimes.bin
    SpikeTimesIndex.csv
    Waveforms.bin
    WaveformsIndex.mat          # 38-site option, or WaveformsIndex.csv
    CorrectedWaveforms.bin
    CorrectedWaveformsIndex.mat
    ChannelLocations.bin
  ANMs/
    Rat01/
      DANT_Output.csv
      DANT_Output/
        Output.mat
        spikeInfo.mat
        Waveforms.mat
  r_arrays/
    RTarray_Rat01_20250101.mat
```

The `r_arrays` folder is optional for the original numerical screen. The [38-site mode](windows.md) requires full waveforms in `r_arrays` and a matching peak-waveform index for `Waveforms.bin`. Add one compatible MATLAB v7.3 file per session for waveform histories and multiunit gap checks. The [session reader](../support/m2py/spikes/r_session.py) documents the expected structure.

## Two small CSVs

The following names and numbers are illustrative. Use UTF-8, preserve the case of field names and keep dates as eight digits.

**rats.csv**

```csv
RatName,ElectrodeType
Rat01,Neuropixels 2.0
```

Use Neuropixels 1.0 or 2.0. A rat name starts with a letter and may contain letters, digits and hyphens. Include at least two recorded sessions and at least one selected recording per rat. The model needs enough within-track examples and controls for threefold validation. Two sessions alone may be insufficient.

**selected.csv**

```csv
UnitID,ClusterID
Rat01_20250101_Ch17_Unit1,401
Rat01_20250103_Ch19_Unit2,509
```

Copy UnitName and ClusterID from the same row of Units.csv. Keep one row per (RatName, ClusterID). A local DANT track number can differ from the exported ClusterID. The first column is the full recording identifier. The final CSV preserves source columns and row order.

## Export checks

| File | Required fields or checks |
|---|---|
| Units.csv | RatName, SessionName, UnitName, ClusterID, ShankID, Channel, NumInChannel, Unit, Depth, MeanFiringRate. Keep the export in its original order. |
| Sessions.csv | RatName, SessionName, Task, TaskFamily. Include one row per rat and date. |
| SpikeTimesIndex.csv | UnitName, OffsetBytes, NumSpikes. The index and Units.csv must agree row for row. |
| Binary files | Use the lab’s little-endian float64 export. Spikes and events share a session clock in ms. The waveform export assumes 30 kHz, 64 samples and 14 corrected contacts per unit. |
| Ephys/Behavior.csv | RatName, SessionName, TrialID, Task, TaskFamily, Performance, FP, PressTime, TriggerTime, ReleaseTime, Cue, CueTypes, ExtraToneTimes, ExtraToneVolume. |
| Behavior_reviewed.csv | RatName, SessionName, TrialID, Performance, FP. Each trial ID is unique within a rat and session. Each selected session needs at least one Correct trial at FP 750 or 1500 ms. Optional Correct750, Correct1500 and CorrectTotal in selected.csv must agree. |
| DANT outputs | One folder per animal, either ANMs/Rat01 or the legacy ANMs/Rat01M2. A neighboring DANT_Output_Curated.csv takes precedence. Check track mapping, template geometry and saved motion. |

Do not filter Units.csv independently of the binary files. Keep incompatible implants or probe layouts in separate studies. When another rat arrives, start a fresh RUN with its own input manifest. For a combined study, supply a consistent catalog and manifest containing every intended animal.

[Return to setup](../README.md#2-make-a-study)
