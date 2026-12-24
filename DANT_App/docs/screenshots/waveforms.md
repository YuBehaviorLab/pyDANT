# Reviewing the first repair

The probe view shows the blank Ch39, its kriged trace and measured donors. The right panel lists donor weights for the first repaired recording. The output is [waveforms.png](waveforms.png). This screenshot uses simulated data only.

After [installing the app](../../README.md#install-and-start), run these commands from `pyDANT/DANT_App`. Skip the first command if the demo already exists.

```sh
.venv/bin/python examples/make_demo.py
.venv/bin/python app.py
```

Scan `demo`, set the region label to `Synthetic`, select all six dates and choose **Run pyDANT** with the default settings. Capture the completed run or choose **Review waveforms** and capture the first target in **Overlay** mode. The generator supplies the RTarrays. `arrays.py` and `pipeline.py` extract the recordings and call the engine. `waveform_qc/` screens and repairs supported gaps. `index.html` and `ui.js` display the run summary. `waveform_qc/viewer.html` displays the repair details.
