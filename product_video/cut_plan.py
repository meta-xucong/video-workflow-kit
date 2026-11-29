"""Resolve and validate a frame-accurate cut plan against an independent brief."""
import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .cli import asset_path, exact_int, load, need, obj, read, seq

BRIEF = "cut-brief.json"
PLAN = "cut-plan.json"


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write((json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def probe(path, fps, ffprobe):
    info = json.loads(subprocess.check_output([
        ffprobe, "-v", "error", "-protocol_whitelist", "file", "-select_streams", "v",
        "-show_entries", "stream=avg_frame_rate,r_frame_rate,nb_frames",
        "-of", "json", str(path)
    ], timeout=60))
    streams = info.get("streams", [])
    need(len(streams) == 1, f"{path.name}: expected one video stream")
    row = streams[0]
    try:
        valid = Fraction(row["avg_frame_rate"]) == Fraction(row["r_frame_rate"]) == fps
        count = int(row["nb_frames"])
    except (KeyError, ValueError, ZeroDivisionError):
        raise ValueError(f"{path.name}: normalize source to project fps and record its frame count") from None
    need(valid and count > 0, f"{path.name}: normalize source to project fps with a positive frame count")
    return count


def verify(manifest, project, *, ffprobe="ffprobe", brief_raw=None, plan_raw=None, make=False):
    root = manifest.parent.resolve()
    brief = obj(read(root / BRIEF, brief_raw), BRIEF)
    need(set(brief) == {"shots"}, f"{BRIEF}: expected shots")
    constraints = obj(brief["shots"], "shot constraints")
    shots = project["shots"]
    need(set(constraints) == {s["id"] for s in shots}, "Cut brief must cover every project shot")
    fps = project["canvas"]["fps"]
    counts = {}
    selected = []
    if not make:
        plan = obj(read(root / PLAN, plan_raw), PLAN)
        need(set(plan) == {"fps", "cuts"} and exact_int(plan["fps"], "plan fps", 1) == fps,
             "Cut plan clock does not match project")
        seq(plan["cuts"], "cuts")
        need(len(plan["cuts"]) == len(shots), "Cut plan must cover every shot")
    for i, shot in enumerate(shots):
        key, a, b = shot["id"], shot["start_frame"], shot["end_frame"]
        spec = obj(constraints[key], key)
        need(set(spec) <= {"candidates", "required_cue"} and "candidates" in spec, f"{key}: invalid cut brief")
        if "required_cue" in spec:
            rule = obj(spec["required_cue"], "required cue")
            need(set(rule) == {"narration", "caption_index", "max_offset_frames"}, f"{key}: invalid cue rule")
            narrator = rule["narration"]
            need(type(narrator) is str and narrator in project["narration"], f"{key}: unknown narrator")
            cues = project["narration"][narrator]["captions"]
            index = exact_int(rule["caption_index"], "caption index (zero-based)", 0)
            need(index < len(cues), f"{key}: unknown caption cue")
            target = cues[index]["start_frame"]
            tolerance = exact_int(rule["max_offset_frames"], "cue tolerance", 0)
            need(abs(a - target) <= tolerance, f"{key}: picture at frame {a} misses required cue {target} (±{tolerance})")
        options = seq(spec["candidates"], f"{key}.candidates")
        need(options, f"{key}: empty candidate list")
        choices = []
        for item in options:
            item = obj(item, "candidate")
            asset = item.get("asset")
            mode = item.get("mode")
            need(type(asset) is str and asset in shot["visuals"], f"{key}: unknown visual asset")
            need(mode in ("clip", "still"), f"{key}: expected clip or explicit still")
            expected = {"asset", "mode", "source_in_frame"} if mode == "clip" else {"asset", "mode"}
            need(set(item) == expected, f"{key}: unexpected candidate fields")
            row = {"shot": key, "asset": asset, "mode": mode, "start_frame": a, "end_frame": b}
            path = asset_path(root, project["assets"][asset]["path"])
            if mode == "clip":
                start = exact_int(item["source_in_frame"], f"{key}.source_in_frame", 0)
                row.update(source_in_frame=start, source_out_frame=start + b - a)
            else:
                need(path.suffix.lower() in (".png", ".jpg", ".jpeg"), f"{key}: still requires a local JPEG or PNG")
            choices.append((row, path))
        if not make:
            candidate = obj(plan["cuts"][i], key)
            # Avoid Python's bool == int ambiguity and require a normalized exact match.
            for name in ("start_frame", "end_frame", "source_in_frame", "source_out_frame"):
                if name in candidate:
                    exact_int(candidate[name], f"{key}.{name}", 0)
            choices = [(row, path) for row, path in choices if row == candidate]
            need(choices, f"{key}: plan differs from allowed assets, trims, or destination frames")
        for row, path in choices:
            if row["mode"] == "clip":
                if path not in counts:
                    counts[path] = probe(path, fps, ffprobe)
                if row["source_out_frame"] > counts[path]:
                    continue
            selected.append(row)
            break
        else:
            raise ValueError(f"{key}: source range exceeds available frames; no allowed clip fits")
    return {"fps": fps, "cuts": selected}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args(argv)
    try:
        manifest = args.manifest.resolve(strict=True)
        project = load(manifest, check_assets=True)
        plan = verify(manifest, project, ffprobe=args.ffprobe, make=True)
        atomic_json(manifest.parent / PLAN, plan)
        print(json.dumps(plan, ensure_ascii=False))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
