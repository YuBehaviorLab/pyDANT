# pyDANT: A Python toolbox for Density-based Across-day Neuron Tracking

[![View pyDANT on GitHub](https://img.shields.io/badge/GitHub-pyDANT-blue.svg)](https://github.com/jiumao2/pyDANT)
[![Documentation Status](https://app.readthedocs.org/projects/dant/badge/)](https://dant.readthedocs.io/en/latest/)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jiumao2/pyDANT/blob/master/pyDANT_colab_demo.ipynb)
![PyPI - Version](https://img.shields.io/pypi/v/pyDANT)
![GitHub License](https://img.shields.io/github/license/jiumao2/pyDANT)

<p align="center">
  <img src="./Overview.png" alt="DANT graphical abstract" width="600">
</p>

**pyDANT** is a Python toolbox that combines iterative motion correction and density-based clustering to robustly track single neurons across days of high-density recordings.

### Lab tools

Clone this repository once to get the tracking engine and all three browser apps. Each app's guide covers its own setup and input files.

| Tool | Use it to |
| --- | --- |
| [DANT_App](DANT_App/README.md) | Run pyDANT on RTarrays, inspect waveform repairs and save a replayable notebook, `spikeInfo.mat` and `Units.csv`. |
| [DANT_ChainAudit](DANT_ChainAudit/README.md) | Check whether recordings in a track belong to the same neuron. Review weak links, missed sessions and possible extensions. |
| [DANT_Audit](DANT_Audit/README.md) | Check a selected pseudopopulation for duplicates across tracks and export the retained units as a CSV. |

---

### 📄 Published article
**[Density-based longitudinal neuron tracking in high-density electrophysiological recordings](https://doi.org/10.1016/j.patter.2026.101590)**

📚 **[Read the Documentation](https://dant.readthedocs.io/en/latest/)**

🧮 **[Check out the MATLAB version (DANT)](https://github.com/jiumao2/DANT)**

---

## ⚙️ Installation

This section describes how to install pyDANT.


### Install with Anaconda

Anaconda is recommended for managing the pyDANT environment.

```bash
conda create -n pyDANT python=3.11
conda activate pyDANT
pip install pyDANT
```

### Install from Python Package Index (PyPI)

You can also install pyDANT directly from PyPI:

```bash
pip install pyDANT
```

### Install from Source

For the lab tools, clone the YuBehaviorLab fork. The last command installs the Python package. Follow the individual app guides above for the browser tools.

```bash
git clone https://github.com/YuBehaviorLab/pyDANT.git
cd pyDANT
pip install -e .
```

## 🚀 Getting Started

1. **Colab tutorials**
   - [**pyDANT demo**](https://colab.research.google.com/github/jiumao2/pyDANT/blob/master/pyDANT_colab_demo.ipynb) — Try pyDANT with a ready-to-use example dataset.
   - [**SpikeInterface + pyDANT**](https://colab.research.google.com/github/jiumao2/pyDANT/blob/master/pyDANT_spikeinterface_mouse_colab.ipynb) — Load Kilosort results in SpikeInterface and track neurons with pyDANT.
2. **Documentation Tutorial:** Download the [example dataset for pyDANT](https://figshare.com/articles/dataset/Example_Dataset_for_pyDANT/30596303), then follow the [Python tutorial](https://dant.readthedocs.io/en/latest/Tutorials_Python.html) to run pyDANT locally or process your own recordings.

If you encounter any bugs, have questions, or want to suggest a feature, please [open an issue](https://github.com/jiumao2/pyDANT/issues). We look forward to your feedback!

## Pre-tracking waveform checks in this checkout

`runDANT` and `runDANTMultiShank` screen the original unit templates in `Preprocess.py` before estimating peak channels, locations or drift. With a MATLAB source, copy `spikeInfo.mat` into a fresh working directory and call `pyDANT.spikeInfo2npy(settings)` there first. Use a fresh output directory for each comparison.

```python
from pathlib import Path
import hjson
import pyDANT

settings = hjson.loads(Path("settings.json").read_text())
settings["path_to_data"] = "/path/to/working_copy"
settings["output_folder"] = "/path/to/new_run"
settings["waveformCorrection"].update(bad_channel_mode="repair", max_lag_samples=2)
pyDANT.spikeInfo2npy(settings)  # Skip when starting with the prepared arrays.
pyDANT.runDANT(settings)       # Use runDANTMultiShank for multiple shanks.
```

| `waveformCorrection.bad_channel_mode` | Effect |
|---|---|
| `"repair"` (default) | Screen and reconstruct only supported isolated dropouts. |
| `"check"` | Log candidates and keep the original traces. |
| `"off"` | Skip the detector, for example when DANT_App already screened the run's MAT file. |

The detector works within a session and uses a unit's original peak shank. Supply the recorded site grid in micrometres. If present, `SiteChannels.csv` in the data folder provides the session's acquired sites (`session_index`, `site_1based`, `channel`) and optional `pitch_um`, `x_um`, `y_um`, `shank`. Without that map the detector assumes the array represents the acquired grid and infers spacing from the closest vertical neighbors in each column. For a subsampled probe, supply the map and native pitch so missing rows cannot be skipped.

A repair needs same-column flanks one pitch above and below, flank correlation ≥ 0.90 and at least three strong, measured donors on that shank. An all-NaN, flat or independently duplicated site must be ≤ 20% of its predicted peak-to-peak amplitude. Other eligible dips up to 40% appear for review. The zero-displacement Laplacian kriging estimate uses that unit's original samples. No filled trace supplies another estimate. Remaining nonfinite traces stop tracking. The screen never modifies the source MAT or `waveform_all.npy`.

In `output_folder/WaveformQC/`, see `run.json` for counts and thresholds, `candidates.csv` for decisions, `repairs.csv` for applied edits and `unresolved.csv` for nonfinite traces. The CSV indices are one-based. `repairs.npz` stores zero-based `units`, `sites`, `original` and `filled` for exact replay during motion fitting and shank splitting. DANT_App instead records the screen next to its working MAT and disables the second pass in the array engine.

To reproduce a legacy analysis from untreated waveforms, use `bad_channel_mode="off"` and `max_lag_samples=0` with the same source, settings and random seed. For archived data already repaired upstream, choose `"off"` to avoid a second repair pass.


## Waveform timing in this checkout

During motion estimation and final clustering, pyDANT searches temporal shifts of −2, −1, 0, +1 and +2 samples by default. It uses the same shift on all channels. For each pair, the lower input row supplies the central 60 samples of each 64-sample waveform. The higher row supplies an equally long window at each shift. The algorithm slices time on each contact first, concatenates those samples, then computes Pearson r. It retains the largest signed correlation over shifts, peak-centered neighborhoods and spatial templates. Exact ties favor the smaller absolute lag. The original Fisher transformation and cap remain in place. Chain Audit averages its two neighborhood correlations at each shift, so reported scores can differ when the neighborhoods differ.

Set `waveformCorrection.max_lag_samples` in `settings.json` or set `settings["waveformCorrection"]["max_lag_samples"] = 2` before calling `runDANT` or `runDANTMultiShank`. Use `pyDANT.waveformLagSamples(settings)` to check the active value. Both runners log it and record it in the output parameters. An omitted key defaults to 2. Set it to 0 to reproduce the previous full-length calculation. The setting is measured in samples. At 30 kHz two samples span about 67 µs. Recheck the matching outcomes on representative data when changing this setting. Searching extra shifts can improve the scores of unrelated pairs too.

In the output folder, `waveform_lag_samples.npy[i, j]` gives the shift applied to unit j relative to i. Positive is later, negative is earlier. The matrix is antisymmetric and uses zero placeholders for the diagonal, unsupported pairs, disabled waveform scoring and pairs in different independently processed shanks. The existing `waveform_similarity_matrix.npy` contains the transformed scores. This procedure leaves the recorded signals, ACG and PETH calculations unchanged. Replaying an existing DANT App snapshot uses that snapshot's original engine.

## 📝 Citation

If you use pyDANT in your research, please cite our article:

```bibtex
@article{Huang2026DANT,
    author = {Huang, Yue and Wang, Hanbo and Cao, Jiaming and Chen, Yu and Wang, Xuanning and Zhao, Yujie and Ren, Hengkun and Zheng, Qiang and Yu, Jianing},
    title = {Density-based longitudinal neuron tracking in high-density electrophysiological recordings},
    journal = {Patterns},
    year = {2026},
    doi = {10.1016/j.patter.2026.101590},
    url = {https://doi.org/10.1016/j.patter.2026.101590},
    note = {Available online 17 June 2026}
}
```  

## 📚 References & Acknowledgements

pyDANT builds upon and integrates several excellent open-source tools. We extend our gratitude to the authors of the following packages:

* **[HDBSCAN](https://scikit-learn.org/stable/modules/clustering.html#hdbscan):** Hierarchical Density-Based Spatial Clustering of Applications with Noise. (Campello et al., 2013; McInnes & Healy, 2017).
* **[Kilosort](https://github.com/MouseLand/Kilosort):** Fast spike sorting with drift correction. (Pachitariu et al., 2024).
* **[DREDge](https://github.com/evarol/DREDge):** Robust online multiband drift estimation in electrophysiology data. (Windolf et al., 2025).

## 📄 License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.








