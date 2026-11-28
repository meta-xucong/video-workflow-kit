"""Offline image-adapter integration: visual plan to review MP4."""
import argparse
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

from review_smoke import REPO, prepare, render


def make_png(request_path, target):
    request = json.loads(request_path.read_text(encoding="utf-8"))
    with Path("adapter-calls.txt").open("a", encoding="ascii") as log:
        log.write(request["idempotency_key"] + "\n")
    if request["prompt"] == "adapter failure":
        raise SystemExit(7)
    w, h = request["width"], request["height"]
    rgb = bytes.fromhex(request["idempotency_key"][:6])
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    target.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                       + chunk(b"IDAT", zlib.compress((b"\0" + rgb * w) * h)) + chunk(b"IEND", b""))


def prepare_with_visuals(manifest):
    # Existing test adapter supplies timing and placeholder voices. Bind the
    # resolved visual map, not the fixture's original images, into the handoff.
    prepare(manifest)
    project = json.loads(manifest.read_text(encoding="utf-8"))
    picked = json.loads(Path(os.environ["PRODUCT_VIDEO_VISUALS"]).read_text(encoding="utf-8"))["assets"]
    for k, row in picked.items():
        project["assets"][k] = {f: row[f] for f in ("path", "sha256", "kind")}
        project["assets"][k]["rights"] = "unverified"
    manifest.write_text(json.dumps(project), encoding="utf-8")


def run(root, ffmpeg, ffprobe):
    manifest, target = root / "project.json", root / "review.mp4"
    plan = root / "visual-plan.json"
    (root / "script.txt").write_text("Light the desk.\nRead here.\n", encoding="utf-8")
    for i in range(2):
        (root / f"image-{i}.ppm").write_bytes(b"P6\n108 192\n255\n" + bytes((10, 24, 51 + i)) * (108 * 192))
    here = str(Path(__file__).resolve())
    py = sys.executable
    gen = json.dumps([py, here, "image"])
    prep = json.dumps([py, here, "prepare"])
    env = dict(os.environ, PYTHONPATH=str(REPO))
    def cli(*args):
        return subprocess.run([py, "-m", "product_video", *map(str, args)], cwd=REPO, env=env,
                              capture_output=True, encoding="utf-8")
    base = ["review", manifest, target, "--visual-plan", plan, "--generator-json", gen,
            "--prepare-json", prep, "--ffmpeg", ffmpeg, "--ffprobe", ffprobe]
    tail = ["--", py, here, "render", ffmpeg]
    specs = dict(schema_version=1, assets={
        "image-0": {"shots": ["0"], "existing": {"path": "image-0.ppm", "kind": "graphic"}},
        "image-1": {"shots": ["1"], "generate": {"provider": "fixture", "model": "png-v1",
                    "prompt": "Warm light on a reading desk", "width": 108, "height": 192,
                    "references": ["image-0.ppm"]}}
    })
    def save():
        plan.write_text(json.dumps(specs), encoding="utf-8")
    def preview():
        p = cli("visuals", plan, "--generator-json", gen)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)
    def build(token=None):
        return cli(*base, *(["--approve-visuals", token] if token else []), *tail)
    log = root / "adapter-calls.txt"
    save()
    first = preview()
    assert first["count_missing"] == 1 and first["assets"]["image-0"]["source"] == "existing"
    denied = build()
    assert denied.returncode and "not approved" in denied.stderr and not log.exists()
    # Binding approval to referenced bytes prevents use of an edited reference.
    ref = root / "image-0.ppm"
    ref.write_bytes(ref.read_bytes()[:-1] + b"\x76")
    assert build(first["approval"]).returncode and not log.exists()
    first = preview()
    ok = build(first["approval"])
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["full_decode"]
    assert preview()["count_missing"] == 0
    assert len(log.read_text().splitlines()) == 1
    warm = build()
    assert warm.returncode == 0 and len(log.read_text().splitlines()) == 1, warm.stderr
    specs["assets"]["image-1"]["generate"]["prompt"] = "Cool light, same reading desk"
    save()
    second = preview()
    assert second["count_missing"] == 1 and second["assets"]["image-0"] == first["assets"]["image-0"]
    ok = build(second["approval"])
    assert ok.returncode == 0 and len(log.read_text().splitlines()) == 2, ok.stderr
    good = target.read_bytes()
    specs["assets"]["image-1"]["generate"]["prompt"] = "adapter failure"
    save()
    token = preview()["approval"]
    fail = build(token)
    assert fail.returncode and "failed (exit 7)" in fail.stderr and "[review] render" not in fail.stderr
    retry_preview = preview()
    assert next(iter(retry_preview["missing"].values()))["pending"] is True
    blocked = build(retry_preview["approval"])
    assert blocked.returncode and "Unresolved generation" in blocked.stderr
    assert len(log.read_text().splitlines()) == 3 and target.read_bytes() == good
    print("PASS: reuse, approved image generation, warm cache, one-shot change, no duplicate retry or broken export")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else None
    if mode == "image":
        make_png(Path(sys.argv[2]), Path(sys.argv[3]))
    elif mode == "prepare":
        prepare_with_visuals(Path(sys.argv[2]))
    elif mode == "render":
        render(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--ffmpeg", default="ffmpeg")
        parser.add_argument("--ffprobe", default="ffprobe")
        args = parser.parse_args()
        with tempfile.TemporaryDirectory(prefix="product visuals ") as root:
            run(Path(root), args.ffmpeg, args.ffprobe)
