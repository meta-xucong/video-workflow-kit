"""Exercise a one-command review build on a two-line synthetic desk-lamp project."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import wave

REPO = Path(__file__).resolve().parents[2]
FPS = 30
RATE = 24000
FRAMES = 90
COLORS = [(34, 52, 119), (198, 119, 32)]


def prepare(manifest):
    # Stand-in for a real project's TTS. Different text yields a different
    # audible tone; no network, credentials, or real voice is needed.
    from product_video.voice_cache import voice_cache_key

    root = manifest.parent
    lines = (root / "script.txt").read_text(encoding="utf-8").splitlines()
    if len(lines) != 2 or not all(lines):
        raise ValueError("Expected exactly two nonblank lines")
    assets, shots, narration = {}, [], {}
    for i, line in enumerate(lines):
        suffix = str(i)
        image_id, audio_id = "image-" + suffix, "audio-" + suffix
        image = root / (image_id + ".ppm")
        key = voice_cache_key(provider="fixture", engine="tone-v1", voice="tone",
                              spoken_text=line, options={"sample_rate": RATE, "frames": FRAMES})
        cache = root / (key + ".wav")
        if not cache.is_file():
            frequency = 330 + int(key[:8], 16) % 864
            samples = [int(3000 * math.sin(i * 2 * math.pi * frequency / RATE))
                       for i in range(RATE * FRAMES // FPS)]
            with wave.open(str(cache), "wb") as f:
                f.setparams((1, 2, RATE, 0, "NONE", ""))
                f.writeframes(struct.pack("<" + "h" * len(samples), *samples))
        for asset, p, kind in ((image_id, image, "graphic"), (audio_id, cache, "voice")):
            assets[asset] = dict(path=p.name, kind=kind, sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
                                 rights="unverified")
        timing = dict(start_frame=i * FRAMES, end_frame=(i + 1) * FRAMES)
        shots.append(dict(id=suffix, **timing, visuals=[image_id], claims=[], proof_visuals=[]))
        narration[suffix] = dict(**timing, voice="tone", text=line, audio=audio_id,
                                  captions=[dict(**timing, text=line)])
    data = dict(schema_version=1, canvas=dict(width=108, height=192, fps=FPS, min_shot_frames=FRAMES),
                assets=assets, claims={}, narration=narration, shots=shots)
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def render(ffmpeg, manifest, output):
    data = json.loads(manifest.read_text(encoding="utf-8"))
    root = manifest.parent
    command = [ffmpeg, "-nostdin", "-v", "error"]
    for i, s in enumerate(data["shots"]):
        picture = root / data["assets"][s["visuals"][0]]["path"]
        audio = root / data["assets"][data["narration"][str(i)]["audio"]]["path"]
        command += ["-loop", "1", "-framerate", str(FPS), "-t", "3", "-i", str(picture), "-i", str(audio)]
    command += ["-filter_complex", "[0:v][1:a][2:v][3:a]concat=n=2:v=1:a=1[v][a]",
                "-map", "[v]", "-map", "[a]", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                "-c:a", "aac", "-threads", "2", str(output)]
    subprocess.run(command, check=True)


def run(ffmpeg, ffprobe, root):
    manifest, output = root / "project.json", root / "review.mp4"
    script = root / "script.txt"
    script.write_text("Set the light.\nRead comfortably.\n", encoding="utf-8")
    for i, color in enumerate(COLORS):
        (root / f"image-{i}.ppm").write_bytes(b"P6\n108 192\n255\n" + bytes(color) * (108 * 192))
    here = str(Path(__file__).resolve())
    py = sys.executable
    prepare_args = json.dumps([py, here, "prepare"])
    runner = [py, "-m", "product_video", "review", str(manifest), str(output),
              "--ffmpeg", ffmpeg, "--ffprobe", ffprobe]
    render_args = ["--", py, here, "render", ffmpeg]

    def build(*args):
        return subprocess.run([*runner, *args], cwd=REPO, capture_output=True, encoding="utf-8")

    envpath = str(REPO)
    import os
    os.environ["PYTHONPATH"] = envpath + (os.pathsep + os.environ["PYTHONPATH"] if os.environ.get("PYTHONPATH") else "")
    first = build("--prepare-json", prepare_args, *render_args)
    assert first.returncode == 0, first.stderr
    receipt = json.loads(first.stdout)
    assert receipt["full_decode"] is True and receipt["total_frames"] == 180 and receipt["review_only"]

    def cache_details():
        m = json.loads(manifest.read_text(encoding="utf-8"))
        return [(m["assets"][f"audio-{i}"]["path"], m["assets"][f"audio-{i}"]["sha256"]) for i in range(2)]

    original = cache_details()
    cached_mtime = (root / original[1][0]).stat().st_mtime_ns
    script.write_text("Switch on the lamp.\nRead comfortably.\n", encoding="utf-8")
    second = build("--prepare-json", prepare_args, *render_args)
    assert second.returncode == 0, second.stderr
    revised = json.loads(second.stdout)
    new_cache = cache_details()
    assert original[0] != new_cache[0] and original[1] == new_cache[1]
    assert (root / new_cache[1][0]).stat().st_mtime_ns == cached_mtime
    assert receipt["file_sha256"] != revised["file_sha256"]
    expected = output.read_bytes()
    missing = build("--", py, "-c", "pass")
    assert missing.returncode and "did not create" in missing.stderr and output.read_bytes() == expected
    script_runner = ("from pathlib import Path; import sys; "
                     "Path(sys.argv[-1]).write_bytes(b'not an MP4')")
    malformed = build("--", py, "-c", script_runner)
    assert malformed.returncode and output.read_bytes() == expected
    (root / "image-0.ppm").write_bytes(b"corrupt")
    blocked = build(*render_args)
    assert blocked.returncode and "asset bytes differ" in blocked.stderr and "[review] render" not in blocked.stderr
    assert output.read_bytes() == expected
    print("PASS: cold build, one-line revision with unchanged cache reuse, stale-output and corrupted-asset rejection")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]))
    elif len(sys.argv) >= 2 and sys.argv[1] == "render":
        render(sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4]))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--ffmpeg", default="ffmpeg")
        parser.add_argument("--ffprobe", default="ffprobe")
        args = parser.parse_args()
        with tempfile.TemporaryDirectory(prefix="lamp review ") as directory:
            run(args.ffmpeg, args.ffprobe, Path(directory))
