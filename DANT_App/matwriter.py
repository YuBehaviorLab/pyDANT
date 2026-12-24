"""Small v7.3 writer for the lab's numeric and char spikeInfo structure."""

from contextlib import contextmanager
from datetime import datetime
import h5py
import numpy as np


@contextmanager
def spike_info(path):
    # MATLAB uses column-major axes and a reference per field per struct element.
    with h5py.File(path, "w", userblock_size=512) as f:
        refs = f.create_group("#refs#")
        group = f.create_group("spikeInfo")
        group.attrs["MATLAB_class"] = np.bytes_("struct")
        fields = {}
        count = 0

        def append(info):
            nonlocal count
            if not fields:
                field_names = np.empty(len(info), dtype=h5py.special_dtype(vlen=np.dtype("S1")))
                for i, name in enumerate(info):
                    field_names[i] = np.frombuffer(name.encode("ascii"), dtype="S1")
                    fields[name] = group.create_dataset(
                        name, (0, 1), dtype=h5py.ref_dtype, maxshape=(None, 1), chunks=(256, 1)
                    )
                group.attrs["MATLAB_fields"] = field_names
            if fields.keys() != info.keys():
                raise ValueError("Inconsistent spikeInfo fields")
            for i, (name, value) in enumerate(info.items()):
                text = isinstance(value, str)
                if text:
                    data = np.frombuffer(value.encode("utf-16-le"), dtype="<u2").reshape(-1, 1)
                else:
                    data = np.atleast_2d(np.asarray(value, dtype="<f8")).T
                d = refs.create_dataset(f"u{count}_{i}", data=data)
                d.attrs["MATLAB_class"] = np.bytes_("char" if text else "double")
                d.attrs["H5PATH"] = np.bytes_("/#refs#")
                if text:
                    d.attrs["MATLAB_int_decode"] = np.int32(2)
                fields[name].resize((count + 1, 1))
                fields[name][count, 0] = d.ref
            count += 1

        yield append
        if count < 1:
            raise ValueError("No usable spikeInfo entries")
    header = f"MATLAB 7.3 MAT-file, Platform: Python, Created on: {datetime.now():%Y-%m-%d %H:%M:%S} HDF5 schema 1.00 ."
    with path.open("r+b") as file:
        file.write(header.encode("ascii").ljust(116) + bytes(8) + b"\x00\x02IM")
