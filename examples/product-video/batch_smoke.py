"""Run two review jobs, then retry only the failed one (no network or AI)."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from review_smoke import COLORS, REPO


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    fixture = str(Path(__file__).with_name("review_smoke.py").resolve())
    py = sys.executable
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        recipe = root / "batch.json"
        jobs = {}
        for name in ("ready", "needs-fix"):
            project = root / name
            project.mkdir()
            for i, color in enumerate(COLORS):
                (project / f"image-{i}.ppm").write_bytes(b"P6\n108 192\n255\n" + bytes(color) * (108 * 192))
            jobs[name] = {"project": name, "prepare": [py, fixture, "prepare"],
                          "renderer": [py, fixture, "render", args.ffmpeg]}
        recipe.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
        script = "Set the light.\nRead comfortably.\n"
        (root / "ready" / "script.txt").write_text(script, encoding="utf-8")

        def run(*flags):
            return subprocess.run([py, "-m", "product_video.batch", str(recipe),
                                   "--ffmpeg", args.ffmpeg, "--ffprobe", args.ffprobe, *flags],
                                  cwd=REPO, env=dict(os.environ, PYTHONPATH=str(REPO)),
                                  capture_output=True, encoding="utf-8")

        bad = run()
        assert bad.returncode == 2, (bad.stdout, bad.stderr)
        first = json.loads(bad.stdout)["jobs"]
        assert first["ready"]["ok"] and first["ready"]["review"]["full_decode"] and not first["needs-fix"]["ok"], first
        assert not (root / "needs-fix" / "review.mp4").exists()
        prior = (root / "ready" / "review.mp4").stat().st_mtime_ns
        (root / "needs-fix" / "script.txt").write_text(script, encoding="utf-8")
        ok = run("--only", "needs-fix")
        assert ok.returncode == 0, (ok.stdout, ok.stderr)
        resumed = json.loads(ok.stdout)["jobs"]
        assert set(resumed) == {"needs-fix"} and resumed["needs-fix"]["review"]["full_decode"]
        assert (root / "ready" / "review.mp4").stat().st_mtime_ns == prior
        assert run("--only", "absent").returncode == 2
        jobs["needs-fix"]["project"] = "ready"
        recipe.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
        assert run().returncode == 2 and (root / "ready" / "review.mp4").stat().st_mtime_ns == prior
    print("Batch smoke passed: independent failure, isolated retry, and duplicate project rejection")


if __name__ == "__main__":
    main()
