"""Exercise paced batch review with unrelated synthetic footage and fail-closed cases."""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(repo))

from product_video.cli import digest, load
from product_video.cut_plan import verify, atomic_json
from product_video.review import build_review


def run(*cmd, **kw):
    return subprocess.run([str(x) for x in cmd], check=True, **kw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    a = parser.parse_args()
    os.environ["PYTHONPATH"] = str(repo)
    with tempfile.TemporaryDirectory(prefix="paced-video-smoke-") as tmp:
        root = Path(tmp).resolve()
        project, policy_path, output = (root / f for f in ("project.json","pacing.json","review.mp4"))
        files = root / "open.mp4", root / "instructions.mp4", root / "voice.wav"
        style = root / "approved.css"
        style.write_bytes(b".caption{color:white;background:#123}")
        for file, length in zip(files, (90, 150)):
            # White mark stands in for approved source-rendered captions. A pixel check proves
            # the baked caption layer survived and no default ASS text was added underneath.
            run(a.ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                "testsrc2=size=192x320:rate=30","-vf","drawbox=x=48:y=240:w=96:h=20:color=white:t=fill",
                "-frames:v",length,"-an","-threads","2","-c:v","libx264",file)
        run(a.ffmpeg,"-nostdin","-v","error","-f","lavfi","-i","sine=frequency=500:sample_rate=48000:duration=8",files[2])
        cues = [{"start_frame":90,"end_frame":158,"text":"Open the list, then read its settings."},
                {"start_frame":162,"end_frame":225,"text":"Now inspect the report."}]
        shots = [{"id":s,"start_frame":i,"end_frame":j,"visuals":[s],"claims":[],"proof_visuals":[]}
                 for s,i,j in (("open",0,90),("instructions",90,240))]
        m = {"schema_version":1,"canvas":{"width":192,"height":320,"fps":30,"min_shot_frames":60},
             "assets":{f.stem:{"path":f.name,"kind":"voice" if f.suffix==".wav" else "graphic",
                      "sha256":digest(f),"rights":"unverified"} for f in files},
             "claims":{},"shots":shots,"narration":{"a":{"start_frame":0,"end_frame":240,"voice":"test",
                          "audio":"voice","text":"".join(c["text"] for c in cues),"captions":cues}}}
        policy = {"caption_style":{"path":style.name,"sha256":digest(style)},
                  "opening":{"shot":"open","visible_frames":90},
                  "focus":{"instructions":[{"card":0,"caption":0,"phrase":"Open the list"},
                                           {"card":1,"caption":1,"phrase":"Now inspect"}]},
                  "motion":{"open":[{"frame":0,"phase":0},{"frame":89,"phase":89}]}}
        brief = {"shots":{s["id"]:{"candidates":[{"asset":s["id"],"mode":"clip","source_in_frame":0}]}
                           for s in shots}}
        atomic_json(project,m)
        atomic_json(root/"cut-brief.json",brief)
        atomic_json(root/"cut-plan.json",verify(project,load(project),ffprobe=a.ffprobe,make=True))
        atomic_json(policy_path,policy)
        r = build_review(project,output,[sys.executable,"-m","product_video.render_cut",
            "--ffmpeg",a.ffmpeg,"--ffprobe",a.ffprobe],ffmpeg=a.ffmpeg,ffprobe=a.ffprobe,require_pacing=True)
        assert r["pacing_plan_verified"] and r["total_frames"] == 240 and r["full_decode"]

        def frame(p):
            return run(a.ffmpeg,"-nostdin","-v","error","-i",p,"-vf","select=eq(n\\,104),format=gray",
                       "-frames:v",1,"-f","rawvideo","-",capture_output=True).stdout
        actual = frame(output)
        # This point is inside the original subtitle box at the body cue.
        assert len(actual) == 192*320 and actual[249*192+96] > 240
        locked = digest(output)
        for case, diagnostic in (("flash","Opening subject"),("phrase","phrase is not at cue start"),
                                 ("rewind","motion clock reverses"),("style","Approved caption style changed")):
            bad = copy.deepcopy(policy)
            if case=="flash":
                bad["opening"]["visible_frames"]=38
            elif case=="phrase":
                bad["focus"]["instructions"][0]["phrase"]="then read its settings"
            elif case=="rewind":
                bad["motion"]["open"][0]["phase"]=91
            elif case=="style":
                bad["caption_style"]["sha256"]="0"*64
            atomic_json(policy_path,bad)
            try:
                build_review(project,output,["unreachable-renderer"],ffmpeg=a.ffmpeg,ffprobe=a.ffprobe,require_pacing=True)
            except ValueError as exc:
                assert diagnostic in str(exc), exc
            else:
                raise AssertionError(f"Unexpected valid case: {case}")
            assert digest(output)==locked
        policy_path.unlink()
        try:
            build_review(project,output,["unreachable-renderer"],ffmpeg=a.ffmpeg,ffprobe=a.ffprobe,require_pacing=True)
        except ValueError as exc:
            assert "Required pacing.json is missing" in str(exc)
        else:
            raise AssertionError("Approved revision accepted a missing pacing contract")
        assert digest(output)==locked
        print(json.dumps({"valid_export":True,"precomposed_layer_preserved":True,"bad_jobs_rejected":5,
                          "previous_good_export_unchanged":True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
