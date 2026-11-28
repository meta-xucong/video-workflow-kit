"""Split a generated image into ordered cells and record original/derived SHA-256."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def split_sheet(source, destination, rows, columns, inset, ids):
    from PIL import Image, ImageOps

    if rows < 1 or columns < 1 or inset < 0 or len(ids) != rows * columns:
        raise ValueError("Supply one unique asset ID per cell in row-major order")
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", x) for x in ids):
        raise ValueError("Asset IDs must be unique ASCII lowercase slugs")
    outputs = [destination / f"{key}.png" for key in ids]
    receipt = destination / "sheet-receipt.json"
    if any(file.exists() for file in [*outputs, receipt]):
        raise FileExistsError("Use a new output folder or check the previous import")
    raw = source.read_bytes()
    from io import BytesIO
    with Image.open(BytesIO(raw)) as opened:
        if getattr(opened, "is_animated", False):
            raise ValueError("Expected a single still image")
        sheet = ImageOps.exif_transpose(opened).convert("RGB")
    width, height = sheet.size
    if width // columns <= inset * 2 or height // rows <= inset * 2:
        raise ValueError("Grid or inset leaves an empty cell")
    destination.mkdir(parents=True, exist_ok=True)
    assets = {}
    for i, (key, out) in enumerate(zip(ids, outputs)):
        row, col = divmod(i, columns)
        box = (
            col * width // columns + inset, row * height // rows + inset,
            (col + 1) * width // columns - inset, (row + 1) * height // rows - inset,
        )
        cell = sheet.crop(box)
        with out.open("xb") as f:
            cell.save(f, format="PNG")
        assets[key] = {"path": out.name, "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
                       "kind": "illustration", "cell": [row + 1, col + 1],
                       "pixel_box": list(box), "size": list(cell.size)}
    data = {"schema_version": 1, "source": source.name,
            "source_sha256": hashlib.sha256(raw).hexdigest(), "assets": assets}
    with receipt.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--rows", type=int, required=True)
    p.add_argument("--columns", type=int, required=True)
    p.add_argument("--inset", type=int, default=0)
    p.add_argument("--ids", nargs="+", required=True)
    a = p.parse_args()
    split_sheet(a.source, a.destination, a.rows, a.columns, a.inset, a.ids)


if __name__ == "__main__":
    main()
