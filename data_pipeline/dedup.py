"""Дедупликация изображений: точный SHA-256 пикселей + перцептивные dHash/pHash + группировка без утечек."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image


@dataclass(frozen=True)
class ImageFingerprint:
    """Точный и перцептивные отпечатки изображения для поиска копий и производных кропов."""

    record_id: str
    pixel_sha256: str
    dhash_int: int
    phash_int: int
    width: int
    height: int
    source_stem: str


def _dct_matrix(n: int) -> np.ndarray:
    """Ортонормированная 1D матрица косинусного преобразования типа II (чистый NumPy)."""
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    mat = np.cos(np.pi * (2.0 * i + 1.0) * k / (2.0 * n))
    mat[0, :] *= np.sqrt(1.0 / n)
    mat[1:, :] *= np.sqrt(2.0 / n)
    return mat


_DCT_32 = _dct_matrix(32)


def compute_pixel_sha256(img: Image.Image) -> str:
    """Считает SHA-256 декодированных пикселей вместе с режимом и размерами (как в EDA_PRIORITY_1.md)."""
    norm = img if img.mode in {"L", "I;16"} else img.convert("RGB")
    h = hashlib.sha256()
    h.update(f"{norm.mode}:{norm.size[0]}x{norm.size[1]}:".encode("ascii"))
    h.update(norm.tobytes())
    return h.hexdigest()


def compute_dhash(img: Image.Image, hash_size: int = 8) -> int:
    """Вычисляет 64-битный градиентный dHash (устойчив к ресайзу и смене яркости)."""
    resized = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = diff.flatten()
    val = 0
    for bit in bits:
        val = (val << 1) | int(bool(bit))
    return val


def compute_phash(img: Image.Image) -> int:
    """Вычисляет 64-битный DCT pHash на матрице 32x32 (чистый NumPy)."""
    resized = img.convert("L").resize((32, 32), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float64)
    dct = _DCT_32 @ arr @ _DCT_32.T
    low_freq = dct[:8, :8]
    # Исключаем DC-компоненту [0, 0] из медианы
    ac_vals = low_freq.flatten()[1:]
    med = float(np.median(ac_vals))
    bits = (low_freq > med).flatten()
    val = 0
    for bit in bits:
        val = (val << 1) | int(bool(bit))
    return val


def normalize_source_stem(filename: str) -> str:
    """Извлекает базовое имя стыка/снимка, очищая типичные суффиксы аугментаций Roboflow."""
    stem = Path(filename).stem
    stem = re.sub(r"\.rf\.[0-9a-fA-F]+$", "", stem)
    stem = re.sub(r"(_aug\d+|_flip|_rot\d+|_crop\d+|_copy\d+)$", "", stem, flags=re.IGNORECASE)
    return stem


def fingerprint_image(record_id: str, image_path: str | Path) -> ImageFingerprint:
    """Строит полный набор отпечатков изображения."""
    p = Path(image_path)
    with Image.open(p) as img:
        return ImageFingerprint(
            record_id=record_id,
            pixel_sha256=compute_pixel_sha256(img),
            dhash_int=compute_dhash(img),
            phash_int=compute_phash(img),
            width=img.size[0],
            height=img.size[1],
            source_stem=normalize_source_stem(p.name),
        )


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def cluster_duplicates(
    fingerprints: list[ImageFingerprint],
    max_hamming_dhash: int = 5,
    max_hamming_phash: int = 6,
    group_by_stem: bool = True,
) -> dict[str, str]:
    """Группирует точные копии, перцептивные дубликаты и аугментации одного исходника в leakage_group_id."""
    n = len(fingerprints)
    uf = _UnionFind(n)

    sha_index: dict[str, int] = {}
    stem_index: dict[str, int] = {}
    for idx, fp in enumerate(fingerprints):
        if fp.pixel_sha256 in sha_index:
            uf.union(idx, sha_index[fp.pixel_sha256])
        else:
            sha_index[fp.pixel_sha256] = idx

        if group_by_stem and fp.source_stem:
            if fp.source_stem in stem_index:
                uf.union(idx, stem_index[fp.source_stem])
            else:
                stem_index[fp.source_stem] = idx

    # Сравнение перцептивных хешей (для крупных коллекций с >10k файлов при необходимости заменяется LSH/BK-деревом)
    for i in range(n):
        fi = fingerprints[i]
        for j in range(i + 1, n):
            if uf.find(i) == uf.find(j):
                continue
            fj = fingerprints[j]
            if (
                hamming_distance(fi.dhash_int, fj.dhash_int) <= max_hamming_dhash
                or hamming_distance(fi.phash_int, fj.phash_int) <= max_hamming_phash
            ):
                uf.union(i, j)

    root_to_gid: dict[int, str] = {}
    mapping: dict[str, str] = {}
    counter = 1
    for idx, fp in enumerate(fingerprints):
        root = uf.find(idx)
        if root not in root_to_gid:
            root_to_gid[root] = f"grp_{counter:06d}"
            counter += 1
        mapping[fp.record_id] = root_to_gid[root]
    return mapping
