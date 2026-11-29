"""Validate and compare edit handoffs; no cloud or rendering dependencies."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path, PurePosixPath

CHECKS = ("claims", "visual_layout", "caption_readability", "sync", "pronunciation", "full_decode", "rights")
KINDS = ("product_photo", "capture", "illustration", "graphic", "voice")

class Invalid(ValueError):
    pass

def need(ok, message):
    if not ok:
        raise Invalid(message)

def obj(x, label):
    need(type(x) is dict, f"{label} must be an object")
    return x

def seq(x, label):
    need(type(x) is list, f"{label} must be an array")
    return x

def nonempty(x, label):
    need(type(x) is str and bool(x.strip()), f"{label} must be a nonempty string")
    return x

def exact_int(x, label, minimum):
    need(type(x) is int and x >= minimum, f"{label} must be an integer >= {minimum}")
    return x

def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()

def read(path, raw=None):
    def unique(pairs):
        result = {}
        for key, val in pairs:
            need(key not in result, f"Duplicate JSON key: {key}")
            result[key] = val
        return result
    return json.loads((path.read_bytes() if raw is None else raw).decode("utf-8-sig"), object_pairs_hook=unique)

def span(row, label):
    a = exact_int(row.get("start_frame"), f"{label}.start_frame", 0)
    return a, exact_int(row.get("end_frame"), f"{label}.end_frame", a + 1)

def refs(row, field, table, label):
    ids = seq(row.get(field), f"{label}.{field}")
    for key in ids:
        nonempty(key, f"{label}.{field} id")
        need(key in table, f"{label}.{field}: unknown id {key}")
    need(len(set(ids)) == len(ids), f"{label}.{field}: duplicate reference")
    return ids

def asset_path(root, value):
    name = nonempty(value, "asset path")
    p = PurePosixPath(name)
    # Resolve through the filesystem too, preventing symlink/junction escapes.
    need(not p.is_absolute() and ".." not in p.parts
         and not any(char in name for char in ("\\", ":", "\x00")), f"Unsafe path: {name}")
    full = (root / p).resolve()
    need(full.is_relative_to(root), f"Asset escapes private project: {name}")
    return full

def sha(x, label):
    need(type(x) is str and re.fullmatch(r"[0-9a-f]{64}", x), f"{label} must be a lowercase SHA-256")

def load(path, *, check_assets=False, raw=None):
    p = obj(read(path, raw), "project")
    need(set(p) == {"schema_version", "canvas", "assets", "claims", "narration", "shots"}, "Unexpected or missing top-level field in manifest")
    need(type(p.get("schema_version")) is int and p["schema_version"] == 1, "Unsupported schema_version")
    c = obj(p.get("canvas"), "canvas")
    for k in ("width", "height", "fps", "min_shot_frames"):
        exact_int(c.get(k), f"canvas.{k}", 1)
    assets = obj(p.get("assets"), "assets")
    for k, x in assets.items():
        nonempty(k, "asset ID")
        x = obj(x, k)
        need(x.get("kind") in KINDS, f"{k}: unknown asset kind")
        need(x.get("rights") in ("confirmed", "unverified"), f"{k}: invalid rights status")
        if x["rights"] == "confirmed":
            nonempty(x.get("rights_evidence"), f"{k}.rights_evidence")
        sha(x.get("sha256"), f"{k}.sha256")
        full = asset_path(path.parent.resolve(), x.get("path"))
        if check_assets:
            need(full.is_file(), f"{k}: asset file not found")
            need(digest(full) == x["sha256"], f"{k}: asset bytes differ")
    claims = obj(p.get("claims"), "claims")
    for k, x in claims.items():
        nonempty(k, "claim ID")
        x = obj(x, k)
        nonempty(x.get("text"), f"{k}.text")
        nonempty(x.get("evidence"), f"{k}.evidence")
        need(type(x.get("approved")) is bool, f"{k}.approved must be boolean")
    narration = obj(p.get("narration"), "narration")
    intervals = []
    for k, row in narration.items():
        nonempty(k, "narration ID")
        row = obj(row, k)
        start, stop = span(row, k)
        intervals.append((start, stop, k))
        nonempty(row.get("text"), f"{k}.text")
        nonempty(row.get("voice"), f"{k}.voice")
        aid = nonempty(row.get("audio"), f"{k}.audio")
        need(aid in assets and assets[aid]["kind"] == "voice", f"{k}: audio must reference a voice asset")
        if "pronunciation" in row:
            for term, syllables in obj(row["pronunciation"], f"{k}.pronunciation").items():
                nonempty(term, f"{k}.pronunciation target")
                need(term in row["text"], f"{k}: pronunciation target {term} is not in the script")
                nonempty(syllables, f"{k}.pronunciation value")
        previous_end = start
        lines = []
        for cue in seq(row.get("captions"), f"{k}.captions"):
            a, b = span(obj(cue, "caption"), "caption")
            need(previous_end <= a < b <= stop, f"{k}: caption overlaps or leaves its narration interval")
            lines.append(nonempty(cue.get("text"), f"{k}.caption text"))
            previous_end = b
        need("".join(lines) == row["text"], f"{k}: captions must preserve script text")
    intervals.sort()
    for (_, end, k), (start, _, _) in zip(intervals, intervals[1:]):
        need(end <= start, f"{k}: narration overlaps")
    shots = seq(p.get("shots"), "shots")
    need(bool(shots) and bool(narration), "Project must include shots and narration")
    seen = set()
    end = 0
    for row in shots:
        row = obj(row, "shot")
        k = nonempty(row.get("id"), "shot ID")
        need(k not in seen, f"Duplicate shot: {k}")
        seen.add(k)
        a, b = span(row, k)
        need(a == end, f"{k}: shots must form a contiguous timeline starting at 0")
        need(b - a >= c["min_shot_frames"], f"{k}: below minimum hold time")
        pictures = refs(row, "visuals", assets, k)
        need(pictures and all(assets[i]["kind"] != "voice" for i in pictures), f"{k}: missing a visual asset")
        ids = refs(row, "claims", claims, k)
        if ids:
            need(all(claims[i]["approved"] for i in ids), f"{k}: attached claim not approved")
        # An illustration can explain a claim, but cannot be declared proof of it.
        evidence = refs(row, "proof_visuals", assets, k)
        need(all(i in pictures and assets[i]["kind"] in ("product_photo", "capture") for i in evidence),
             f"{k}: proof visuals must be real product photos or captures used in the shot")
        end = b
    need(all(b <= end for _, b, _ in intervals), "Narration extends past the video")
    return p

def duration(p):
    return p["shots"][-1]["end_frame"]

def affected(old, new):
    oldshots = {x["id"]: x for x in old["shots"]}
    newshots = {x["id"]: x for x in new["shots"]}
    def diff(a, b):
        return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}
    assets = diff(old["assets"], new["assets"])
    claims = diff(old["claims"], new["claims"])
    speech = diff(old["narration"], new["narration"])
    if old["canvas"]["fps"] != new["canvas"]["fps"]:
        speech.update(old["narration"].keys() | new["narration"].keys())
    shots = diff(oldshots, newshots)
    for p in (old, new):
        for shot in p["shots"]:
            if assets.intersection(shot["visuals"]) or claims.intersection(shot["claims"]):
                shots.add(shot["id"])
        for key, row in p["narration"].items():
            if row["audio"] in assets:
                speech.add(key)
    timeline = (old["canvas"] != new["canvas"]
        or [(q["id"], span(q, q["id"])) for q in old["shots"]]
            != [(q["id"], span(q, q["id"])) for q in new["shots"]]
        or {k: span(v, k) for k, v in old["narration"].items()}
            != {k: span(v, k) for k, v in new["narration"].items()})
    captions = timeline
    for i in speech:
        a = old["narration"].get(i, {})
        b = new["narration"].get(i, {})
        if a.get("captions") != b.get("captions"):
            captions = True
            for p in (old, new):
                if i not in p["narration"]:
                    continue
                start, end = span(p["narration"][i], i)
                shots.update(s["id"] for s in p["shots"] if s["end_frame"] > start and s["start_frame"] < end)
    return {
        "timeline_changed": timeline,
        "captions_changed": captions,
        "rerender_shots": sorted(newshots if timeline else shots & newshots.keys()),
        "review_or_replace_voice_segments": sorted(speech),
        "voice_only_candidate": bool(speech) and not (captions or timeline or shots),
        "note": "A local splice still needs an audition, verified alignment and a same-duration fit."
    }

def check_video(p, video, ffprobe):
    video = video.resolve(strict=True)
    need(video.is_file(), "Expected a local video file")
    before = digest(video)
    info = json.loads(subprocess.run(
        [ffprobe, "-v", "error", "-protocol_whitelist", "file", "-show_streams", "-show_format", "-of", "json", str(video)],
        capture_output=True, check=True, text=True, encoding="utf-8", timeout=60).stdout)
    streams = info.get("streams", [])
    videos = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    voices = [s for s in streams if s.get("codec_type") == "audio"]
    need(len(videos) == len(voices) == 1, "Expected exactly one video and one audio stream")
    v, a = videos[0], voices[0]
    c = p["canvas"]
    need((v.get("width"), v.get("height")) == (c["width"], c["height"]), "Incorrect video dimensions")
    need(Fraction(v["avg_frame_rate"]) == c["fps"] and Fraction(v["r_frame_rate"]) == c["fps"], "Incorrect declared frame rate")
    need(int(v["nb_frames"]) == duration(p), "Incorrect frame count")
    target = Fraction(duration(p), c["fps"])
    tol = max(Fraction(1, c["fps"]), Fraction(1, 20))
    need(abs(Fraction(v["duration"]) - target) <= tol and abs(Fraction(a["duration"]) - target) <= tol,
         "Output stream durations do not match the timeline")
    need(abs(Fraction(v.get("start_time", "0"))) <= tol
         and abs(Fraction(a.get("start_time", "0"))) <= tol, "Output streams do not start at the timeline origin")
    need(before == digest(video), "Video changed while being checked")
    return {"file_sha256": before, "total_frames": duration(p), "technical_metadata_pass": True}

def release(p, technical, report, project_sha):
    report = obj(report, "review")
    need(report.get("file_sha256") == technical["file_sha256"], "Review does not match export bytes")
    need(report.get("project_sha256") == project_sha, "Review does not match project manifest")
    for name in CHECKS:
        item = obj(report.get(name), f"review.{name}")
        need(item.get("pass") is True, f"Review not passed: {name}")
        nonempty(item.get("evidence"), f"review.{name}.evidence")
    used = {k for s in p["shots"] for k in s["visuals"]}
    used.update(n["audio"] for n in p["narration"].values())
    need(all(p["assets"][k]["rights"] == "confirmed" for k in used), "Commercial rights are not confirmed for all used assets")
    return dict(technical, release_checklist_pass=True)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    va = sub.add_parser("validate")
    va.add_argument("manifest", type=Path)
    va.add_argument("--check-assets", action="store_true")
    im = sub.add_parser("impact")
    im.add_argument("before", type=Path)
    im.add_argument("after", type=Path)
    ex = sub.add_parser("check-export")
    ex.add_argument("manifest", type=Path)
    ex.add_argument("video", type=Path)
    ex.add_argument("--ffprobe", default="ffprobe")
    ex.add_argument("--release-review", type=Path,
                    help="Optional file- and manifest-bound human checklist; also verifies local asset hashes")
    rv = sub.add_parser("review", help="Build a review MP4 with explicit project commands")
    rv.add_argument("manifest", type=Path)
    rv.add_argument("video", type=Path)
    rv.add_argument("--ffprobe", default="ffprobe")
    rv.add_argument("--ffmpeg", default="ffmpeg")
    rv.add_argument("--prepare-json", help="Trusted prepare command as a JSON argv array")
    rv.add_argument("--timeout", type=int, default=900)
    rv.add_argument("--require-pacing", action="store_true")
    rv.add_argument("--visual-plan", type=Path)
    rv.add_argument("--generator-json", help="Trusted image adapter argv as JSON")
    rv.add_argument("--approve-visuals", help="Exact approval token from the visuals inventory")
    vi = sub.add_parser("visuals", help="Preview missing and reusable images without generating")
    vi.add_argument("plan", type=Path)
    vi.add_argument("--generator-json", help="Same trusted adapter argv that review will receive")
    # argparse REMAINDER would swallow flags after the positionals. Split only
    # for this new command so the old CLI's '--' behavior remains unchanged.
    argv = list(sys.argv[1:] if argv is None else argv)
    renderer = []
    if argv and argv[0] == "review" and "--" in argv:
        split = argv.index("--")
        argv, renderer = argv[:split], argv[split + 1:]
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            project = load(args.manifest, check_assets=args.check_assets)
            result = {"valid": True, "assets_verified": args.check_assets, "total_frames": duration(project), "shots": len(project["shots"])}
        elif args.command == "impact":
            result = affected(load(args.before, check_assets=True), load(args.after, check_assets=True))
        elif args.command == "visuals":
            from .review import read_command
            from .visuals import inventory
            generator = read_command(args.generator_json, "--generator-json")
            result, _ = inventory(args.plan, args.plan.resolve().parent, generator)
        elif args.command == "review":
            from .review import build_review, read_command
            result = build_review(args.manifest, args.video, renderer,
                                  prepare=read_command(args.prepare_json), ffprobe=args.ffprobe,
                                  ffmpeg=args.ffmpeg, timeout=args.timeout, visual_plan=args.visual_plan,
                                  generator=read_command(args.generator_json, "--generator-json"), approval=args.approve_visuals, require_pacing=args.require_pacing)
        else:
            raw = args.manifest.read_bytes()
            project = load(args.manifest, check_assets=bool(args.release_review), raw=raw)
            result = check_video(project, args.video, args.ffprobe)
            if args.release_review:
                result = release(project, result, read(args.release_review), hashlib.sha256(raw).hexdigest())
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, ZeroDivisionError, subprocess.SubprocessError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2