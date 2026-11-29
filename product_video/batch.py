"""Run independently resumable product-video review jobs from a trusted recipe."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from .review import build_review, read_command


def load_jobs(recipe, only):
    config = json.loads(recipe.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("jobs"), dict) or not config["jobs"]:
        raise ValueError("Expected a nonempty jobs object")
    if only and not set(only) <= config["jobs"].keys():
        raise ValueError("Unknown --only job ID")
    roots = set()
    jobs = {}
    for name, job in config["jobs"].items():
        if not name.strip() or not isinstance(job, dict):
            raise ValueError("Each job must have a nonempty ID and a settings object")
        root = (recipe.parent / job["project"]).resolve(strict=True)
        if not root.is_dir() or any(root == p or root in p.parents or p in root.parents for p in roots):
            raise ValueError("Jobs must use separate, non-nested project folders")
        roots.add(root)
        renderer = read_command(json.dumps(job["renderer"]), f"{name}.renderer")
        if not renderer:
            raise ValueError(f"{name}: renderer required")
        require_pacing = job.get("require_pacing", False)
        if type(require_pacing) is not bool:
            raise ValueError(f"{name}: require_pacing must be boolean")
        jobs[name] = (root, renderer, read_command(json.dumps(job.get("prepare")), f"{name}.prepare")
                      if "prepare" in job else None, read_command(json.dumps(job["generator"]), f"{name}.generator")
                      if "generator" in job else None, job.get("approval"), require_pacing)
    return {name: job for name, job in jobs.items() if not only or name in only}


def run_jobs(jobs, *, ffmpeg, ffprobe, timeout):
    result = {}
    for name, (root, renderer, prepare, generator, approval, require_pacing) in jobs.items():
        plan = root / "visual-plan.json"
        try:
            if not plan.is_file() and (generator is not None or approval is not None):
                raise ValueError("An image command or approval requires visual-plan.json")
            result[name] = {"ok": True, "review": build_review(
                root / "project.json", root / "review.mp4", renderer, prepare=prepare,
                generator=generator, approval=approval, visual_plan=plan if plan.exists() else None,
                ffmpeg=ffmpeg, ffprobe=ffprobe, timeout=timeout, require_pacing=require_pacing)}
        except (ValueError, OSError, RuntimeError, KeyError, TypeError, ZeroDivisionError,
                subprocess.SubprocessError) as exc:
            result[name] = {"ok": False, "error": str(exc)}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=Path, help="Local operator-authored JSON; contains executable argv")
    parser.add_argument("--only", action="append", default=[], metavar="JOB")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--timeout", type=int, default=900, help="Per-stage timeout in seconds")
    args = parser.parse_args(argv)
    try:
        jobs = load_jobs(args.recipe.resolve(strict=True), args.only)
        results = run_jobs(jobs, ffmpeg=args.ffmpeg, ffprobe=args.ffprobe, timeout=args.timeout)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({"jobs": results}, ensure_ascii=False, indent=2))
    return 0 if all(job["ok"] for job in results.values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
