"""Build a synthetic product cut and verify an isolated shot replacement offline."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

from make_example import create

REPO = Path(__file__).resolve().parents[2]

def run_case(args, root):
    def cli(*items):
        return json.loads(subprocess.check_output(
            [sys.executable, "-m", "product_video", *map(str, items)], cwd=REPO, encoding="utf-8"))
    def ff(*items):
        return subprocess.check_output(
            [args.ffmpeg, "-nostdin", "-v", "error", "-y", *map(str, items)], cwd=root)
    def render(image, out):
        ff("-loop", "1", "-framerate", "30", "-i", image, "-frames:v", "150",
           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", out)
    def picture_hash(file, start):
        return ff("-ss", start, "-i", file, "-t", "5", "-map", "0:v", "-f", "hash", "-hash", "sha256", "-")
    def audio_hash(file):
        return ff("-i", file, "-map", "0:a", "-c", "copy", "-f", "hash", "-hash", "sha256", "-")

    create(root)
    first, second = root / "shot-a.mp4", root / "shot-b.mp4"
    render(root / "image-a.ppm", first)
    render(root / "image-b.ppm", second)
    listing = root / "parts.txt"
    listing.write_text("file 'shot-a.mp4'\nfile 'shot-b.mp4'\n", encoding="ascii")
    master = root / "master.wav"
    with wave.open(str(master), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(bytes(24000 * 2 * 10))
    before = root / "before.mp4"
    ff("-f", "concat", "-safe", "0", "-i", listing.name, "-i", master,
       "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", before)
    manifest = root / "project.json"
    cli("validate", manifest, "--check-assets")
    cli("check-export", manifest, before, "--ffprobe", args.ffprobe)

    data = copy.deepcopy(json.loads(manifest.read_text(encoding="utf-8")))
    replacement = root / "replacement.ppm"
    replacement.write_bytes(b"P6\n108 192\n255\n" + bytes((141, 104, 30)) * (108 * 192))
    data["assets"]["image-a"].update(path=replacement.name, sha256=hashlib.sha256(replacement.read_bytes()).hexdigest())
    updated = root / "updated.json"
    updated.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    plan = cli("impact", manifest, updated)
    if plan["rerender_shots"] != ["a"] or plan["captions_changed"] or plan["review_or_replace_voice_segments"]:
        raise RuntimeError(f"Unexpected impact: {plan}")
    render(replacement, root / "shot-a-replacement.mp4")
    listing.write_text("file 'shot-a-replacement.mp4'\nfile 'shot-b.mp4'\n", encoding="ascii")
    after = root / "after.mp4"
    ff("-f", "concat", "-safe", "0", "-i", listing.name, "-i", before, "-map", "0:v", "-map", "1:a", "-c", "copy", after)
    cli("check-export", updated, after, "--ffprobe", args.ffprobe)
    for f in (before, after):
        ff("-xerror", "-i", f, "-f", "null", "-")
    if (picture_hash(before, 0) == picture_hash(after, 0)
            or picture_hash(before, 5) != picture_hash(after, 5) or audio_hash(before) != audio_hash(after)):
        raise RuntimeError("Local edit did not preserve the second shot and audio")
    print("PASS: synthetic export, targeted image replacement, unchanged second shot and audio")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ffmpeg", default="ffmpeg")
    ap.add_argument("--ffprobe", default="ffprobe")
    with tempfile.TemporaryDirectory() as d:
        run_case(ap.parse_args(), Path(d))