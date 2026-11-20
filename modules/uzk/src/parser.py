"""Универсальный парсер данных УЗК (.nde Olympus HDF5, .h5, .npz, .npy) в единый UTDataCube."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np


@dataclass
class UTProbeSetup:
    """Параметры преобразователя, призмы и оцифровки."""

    probe_model: str = "5L64-A2"
    wedge_model: str = "SA2-N55S"
    sound_velocity_mps: float = 3242.5
    wedge_delay_us: float = 14.74
    sample_rate_hz: float = 100e6
    compression_factor: int = 4
    scan_step_mm: float = 1.0
    angles_deg: list[float] = field(default_factory=lambda: [60.0])

    @property
    def effective_sample_rate_hz(self) -> float:
        return self.sample_rate_hz / max(1, self.compression_factor)


@dataclass
class UTDataCube:
    """Стандартизованный 3D-тензор УЗК: (n_index, n_beams, n_samples)."""

    data: np.ndarray
    setup: UTProbeSetup
    is_rf_signed: bool = True
    group_name: str = "GR-2"
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.data.ndim == 2:
            self.data = self.data[:, np.newaxis, :]
        if self.data.ndim != 3:
            raise ValueError(f"Expected 2D or 3D UT array, got shape {self.data.shape}")
        self.data = self.data.astype(np.float32, copy=False)


def _decode_setup_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8", errors="replace")
    elif isinstance(raw, np.ndarray):
        raw = raw.tobytes().decode("utf-8", errors="replace")
    return json.loads(raw) if isinstance(raw, str) else {}


def load_ut_cube(path: str | Path, group_key: str | None = None) -> UTDataCube:
    """Загружает .nde/.h5/.npz/.npy массив УЗК в единый UTDataCube."""
    p = Path(path)
    suffix = p.suffix.lower()

    if suffix == ".npy":
        arr = np.load(p)
        return UTDataCube(data=arr, setup=UTProbeSetup(), is_rf_signed=bool(np.any(arr < 0)))

    if suffix == ".npz":
        with np.load(p, allow_pickle=False) as archive:
            key = group_key if group_key and group_key in archive else archive.files[0]
            arr = archive[key]
            meta = json.loads(str(archive["metadata"])) if "metadata" in archive else {}
            setup = UTProbeSetup(
                sound_velocity_mps=float(meta.get("sound_velocity_mps", 3242.5)),
                wedge_delay_us=float(meta.get("wedge_delay_us", 14.74)),
                sample_rate_hz=float(meta.get("sample_rate_hz", 100e6)),
                compression_factor=int(meta.get("compression_factor", 4)),
                scan_step_mm=float(meta.get("scan_step_mm", 1.0)),
                angles_deg=list(meta.get("angles_deg", [60.0])),
            )
            return UTDataCube(data=arr, setup=setup, is_rf_signed=bool(np.any(arr < 0)), raw_metadata=meta)

    if suffix in {".nde", ".h5", ".hdf5"}:
        import h5py  # type: ignore

        with h5py.File(p, "r") as hf:
            setup_json: dict[str, Any] = {}
            if "Domain/Setup" in hf:
                setup_json = _decode_setup_json(hf["Domain/Setup"][()])
            dataset_path = group_key
            if not dataset_path:
                candidates: list[str] = []
                hf.visititems(lambda name, obj: candidates.append(name) if isinstance(obj, h5py.Dataset) and obj.ndim >= 2 else None)
                if not candidates:
                    raise KeyError(f"No 2D/3D acoustic dataset found in {p}")
                dataset_path = next((c for c in candidates if "GR-2" in c or "Group1" in c or "AScan" in c), candidates[0])
            arr = np.asarray(hf[dataset_path][()])
            setup = UTProbeSetup(
                sound_velocity_mps=float(setup_json.get("sound_velocity_mps", 3242.5)),
                wedge_delay_us=float(setup_json.get("wedge_delay_us", 14.74)),
                sample_rate_hz=float(setup_json.get("sample_rate_hz", 100e6)),
                compression_factor=int(setup_json.get("compression_factor", 4)),
                scan_step_mm=float(setup_json.get("scan_step_mm", 1.0)),
                angles_deg=list(setup_json.get("angles_deg", list(range(47, 69)) if arr.ndim == 3 and arr.shape[1] == 22 else [60.0])),
            )
            return UTDataCube(
                data=arr,
                setup=setup,
                is_rf_signed=bool(np.any(arr < 0)),
                group_name=str(dataset_path),
                raw_metadata=setup_json,
            )

    raise ValueError(f"Unsupported UT format: {suffix}")
