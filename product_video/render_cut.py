"""Reference assembly adapter for existing local scenes and one locked narration track."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from .cli import asset_path, duration, load, need
from .cut_plan import probe, verify
from .pacing import POLICY, compile_pacing, verify_caption_carry


def ass_time(frame, fps):
    # The subtitle must already be active at the exact start frame, not one frame later.
    value = frame * 100 // fps
    sec, hundredth = divmod(value, 100)
    mins, sec = divmod(sec, 60)
    hours, mins = divmod(mins, 60)
    return f"{hours}:{mins:02}:{sec:02}.{hundredth:02}"


def captions(project):
    c = project["canvas"]
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {c['width']}", f"PlayResY: {c['height']}",
        "WrapStyle: 0", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Caption,Microsoft YaHei,{c['height'] // 40},&H00FFFFFF,&H00FFFFFF,&H10352112,&H30352112,-1,0,0,0,100,100,0,0,3,{max(1,c['height'] // 144)},0,2,{c['width'] * 83 // 1080},{c['width'] * 137 // 1080},{c['height'] * 345 // 1920},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for row in project["narration"].values():
        for cue in row["captions"]:
            a, b = (ass_time(cue[k], c["fps"]) for k in ("start_frame", "end_frame"))
            raw = cue["text"]
            need(not any(x in raw for x in ("{", "}", "\\", "\r", "\x00")), "Unsupported ASS control character")
            value = raw.replace("\n", r"\N")
            lines.append(f"Dialogue: 0,{a},{b},Caption,,0,0,0,,{value}")
    return "\n".join(lines) + "\n"


def assemble(manifest, output, ffmpeg, ffprobe):
    project = load(manifest, check_assets=True)
    plan = verify(manifest, project, ffprobe=ffprobe)
    root = manifest.parent
    preserve_captions = (root / POLICY).is_file()
    if preserve_captions:
        compile_pacing(manifest, project)
        verify_caption_carry(plan, project)
    c = project["canvas"]
    width, height, fps = (c[k] for k in ("width", "height", "fps"))
    n = duration(project)
    rows = list(project["narration"].values())
    need(len(rows) == 1 and rows[0]["start_frame"] == 0 and rows[0]["end_frame"] == n,
         "Reference renderer requires one full-length narration track")
    voice = asset_path(root, project["assets"][rows[0]["audio"]]["path"])
    with tempfile.TemporaryDirectory(prefix=".assemble-", dir=output.parent) as directory:
        tmp = Path(directory)
        if not preserve_captions:
            (tmp / "captions.ass").write_text(captions(project), encoding="utf-8")
        ins, chain, labels = [], [], []
        for i, row in enumerate(plan["cuts"]):
            path = asset_path(root, project["assets"][row["asset"]]["path"])
            length = row["end_frame"] - row["start_frame"]
            if preserve_captions:
                need(probe(path, fps, ffprobe) == length,
                     f"{row['shot']}: captioned scene must exactly match its authored duration")
            cut = f"trim=start_frame={row.get('source_in_frame', 0)}:end_frame={row.get('source_out_frame', length)}"
            if row["mode"] == "still":
                ins += ["-loop", "1", "-framerate", str(fps)]
            ins += ["-threads", "2", "-protocol_whitelist", "file", "-i", str(path)]
            label = f"[v{i}]"
            labels.append(label)
            chain.append(f"[{i}:v]{cut},setpts=N/({fps}*TB),"
                         f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                         f"crop={width}:{height},setsar=1,format=yuv420p{label}")
        overlay = "" if preserve_captions else ",ass=captions.ass"
        chain.append("".join(labels) + f"concat=n={len(labels)}:v=1:a=0,settb=expr=1/{fps},setpts=N{overlay}[out]")
        base = [ffmpeg, "-nostdin", "-hide_banner"]
        subprocess.run([*base, "-v", "error", "-y", "-filter_complex_threads", "2", *ins,
                        "-protocol_whitelist", "file", "-i", str(voice), "-filter_complex", ";".join(chain),
                        "-map", "[out]", "-map", f"{len(labels)}:a:0", "-r", str(fps), "-frames:v", str(n),
                        "-c:v", "libx264", "-threads", "6", "-preset", "fast", "-crf", "17", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", str(output)], cwd=tmp, check=True)
        audit = subprocess.run([*base, "-v", "info", "-i", str(output), "-an", "-vf",
                                "blackdetect=d=0.4:pix_th=0.08,freezedetect=n=0:d=0.8",
                                "-f", "null", "-"], capture_output=True, text=True, errors="replace", check=True)
        events = [s.strip() for s in audit.stderr.splitlines() if "black_start:" in s or "lavfi.freezedetect.freeze_" in s]
        need(not any("black_start:" in s for s in events), "Unexpected black interval in review")
        allowed = [(x["start_frame"] / fps, x["end_frame"] / fps)
                   for x in plan["cuts"] if x["mode"] == "still"]
        pending = None
        for line in events:
            event = re.search(r"freeze_(start|end): ([\d.]+)", line)
            if not event:
                continue
            name, instant = event.group(1), float(event.group(2))
            if name == "start":
                pending = instant
            elif pending is not None:
                need(any(a - 2 / fps <= pending <= instant <= b + 2 / fps for a, b in allowed),
                     f"Unexpected static interval {pending:.3f}–{instant:.3f}s")
                pending = None
        if pending is not None:
            need(any(a - 2 / fps <= pending <= n / fps <= b + 2 / fps for a, b in allowed),
                 f"Unexpected static tail starting at {pending:.3f}s")
        print(json.dumps({"black_intervals": 0, "unexpected_freezes": 0, "detected_events": events}))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--ffprobe", default="ffprobe")
    p.add_argument("manifest", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args(argv)
    try:
        assemble(args.manifest.resolve(strict=True), args.output.resolve(), args.ffmpeg, args.ffprobe)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(f"cut render: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
