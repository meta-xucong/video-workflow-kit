"""Compile editorial pacing from locked captions, independent of the final encoder."""
import argparse
import json
from pathlib import Path
import sys

from .cli import asset_path, digest, exact_int, load, need, nonempty, obj, read, seq, sha
from .cut_plan import atomic_json

POLICY = "pacing.json"


def compile_pacing(manifest, project, raw=None):
    root = manifest.parent.resolve()
    data = obj(read(root / POLICY, raw), POLICY)
    need(set(data) == {"caption_style", "opening", "focus", "motion"}, "Invalid pacing contract fields")
    style = obj(data["caption_style"], "caption style")
    need(set(style) == {"path", "sha256"}, "Pacing requires a locked caption stylesheet")
    sha(style["sha256"], "caption stylesheet hash")
    path = asset_path(root, style["path"])
    need(path.is_file() and digest(path) == style["sha256"], "Approved caption style changed or is missing")
    fps = project["canvas"]["fps"]
    hold = (27 * fps + 9) // 10
    min_focus = (17 * fps + 9) // 10
    shots = {x["id"]: (i, x) for i, x in enumerate(project["shots"])}
    first = project["shots"][0]
    opening = obj(data["opening"], "opening")
    need(set(opening) == {"shot", "visible_frames"} and opening["shot"] == first["id"], "Opening must start on the first shot")
    visible = exact_int(opening["visible_frames"], "opening visible frames", 1)
    need(hold <= visible == first["end_frame"] - first["start_frame"],
         f"Opening subject needs at least {hold} consecutive visible frames")
    for s in project["shots"][1:]:
        need(s["end_frame"] - s["start_frame"] >= 2 * fps, f"{s['id']}: readable scene needs at least two seconds")
    cues = sorted((x for n in project["narration"].values() for x in n["captions"]), key=lambda x: x["start_frame"])
    focus = {}
    for key, raw_rows in obj(data["focus"], "focus tracks").items():
        need(key in shots, f"{key}: unknown focus shot")
        i, shot = shots[key]
        events, cards = [], set()
        for row in seq(raw_rows, key):
            row = obj(row, "focus event")
            need(set(row) == {"card", "caption", "phrase"}, f"{key}: invalid focus event")
            card = exact_int(row["card"], "card index", 0)
            need(card not in cards, f"{key}: a focus track may not refocus the same card")
            cards.add(card)
            j = exact_int(row["caption"], "caption index", 0)
            need(j < len(cues), f"{key}: unknown cue")
            cue = cues[j]
            phrase = nonempty(row["phrase"], "spoken focus phrase")
            need(cue["text"].startswith(phrase),
                 f"{key}: phrase is not at cue start; keep the previous focus until a reliable boundary")
            a = cue["start_frame"]
            need(shot["start_frame"] <= a < shot["end_frame"], f"{key}: focus is outside its shot")
            events.append({"card": card, "start": a})
        for j, event in enumerate(events):
            b = events[j+1]["start"] if j+1 < len(events) else shot["end_frame"]
            need(b - event["start"] >= min_focus, f"{key}: focus needs at least {min_focus} frames before changing")
            event["end"] = b
        focus[str(i)] = events
    motion = {}
    for key, raw_rows in obj(data["motion"], "motion tracks").items():
        need(key in shots, f"{key}: unknown motion shot")
        i, shot = shots[key]
        end = shot["end_frame"] - shot["start_frame"] - 1
        rows = seq(raw_rows, key)
        need(len(rows) >= 2, f"{key}: motion needs at least two samples")
        prev_frame, prev_phase = -1, -1
        for row in rows:
            row = obj(row, "motion sample")
            need(set(row) == {"frame", "phase"}, "Invalid motion sample")
            frame = exact_int(row["frame"], "motion frame", 0)
            phase = exact_int(row["phase"], "motion phase", 0)
            need(prev_frame < frame <= end and prev_phase <= phase <= end, f"{key}: motion clock reverses or leaves its shot")
            if prev_frame >= 0:
                need(phase - prev_phase <= 2 * (frame - prev_frame), f"{key}: motion clock jumps too fast")
            prev_frame, prev_phase = frame, phase
        need(rows[0]["frame"] == 0 and prev_frame == end, f"{key}: motion must cover the complete shot")
        motion[str(i)] = rows
    return {"focus": focus, "motion": motion, "opening_visible_frames": visible, "caption_style_sha256": style["sha256"]}


def verify_caption_carry(cut, project):
    """A captioned scene can only return to its authored destination untrimmed."""
    for row, shot in zip(cut["cuts"], project["shots"], strict=True):
        need(row["mode"] == "clip" and row["source_in_frame"] == 0 and
             len(shot["visuals"]) == 1 and row["asset"] == shot["visuals"][0],
             f"{shot['id']}: preserve precomposed captions on their authored scene; do not trim or substitute")
    need(len({row["asset"] for row in cut["cuts"]}) == len(cut["cuts"]),
         "Precomposed captions require distinct authored scene files")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args(argv)
    try:
        manifest = a.manifest.resolve(strict=True)
        value = compile_pacing(manifest, load(manifest))
        atomic_json(a.output, value)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
