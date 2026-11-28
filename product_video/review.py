"""Orchestrate a review build using only commands explicitly chosen by the caller."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def read_command(value, option="--prepare-json"):
    if value is None:
        return None
    try:
        items = json.loads(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{option} requires a JSON argv array") from exc
    if not isinstance(items, list) or not items or any(type(s) is not str or not s or "\0" in s for s in items):
        raise ValueError(f"{option} requires a nonempty argv of nonempty strings")
    return items


def step(label, argv, cwd, timeout, env=None):
    print(f"[review] {label}", file=sys.stderr, flush=True)
    try:
        subprocess.run(argv, cwd=cwd, check=True, timeout=timeout,
                       stdin=subprocess.DEVNULL, stdout=sys.stderr, shell=False, env=env)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"{label} failed (exit {exc.returncode})") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{label} timed out after {timeout} seconds") from exc


def build_review(manifest, output, renderer, *, prepare=None, ffprobe="ffprobe",
                 ffmpeg="ffmpeg", timeout=900, visual_plan=None, generator=None, approval=None):
    from .cli import asset_path, check_video, digest, load

    manifest = manifest.resolve()
    # Do not follow output symlinks; a user naming one might otherwise replace its target.
    output = output.parent.resolve() / output.name
    if output.suffix.lower() != ".mp4" or output.is_symlink() or output == manifest:
        raise ValueError("Review output must be a distinct, non-symlink .mp4")
    if not renderer or timeout < 1:
        raise ValueError("Review requires -- followed by a renderer command and a positive timeout")
    root = manifest.parent
    if not output.parent.is_dir():
        raise ValueError("Review output directory must already exist")
    visuals = None
    if visual_plan is not None:
        from .visuals import bind_manifest, encoded, resolve
        visuals = resolve(visual_plan, root, generator, approval, ffmpeg, ffprobe, timeout)
    elif generator is not None or approval is not None:
        raise ValueError("Generating visuals requires --visual-plan")
    if prepare:
        if visuals is None:
            step("prepare handoff", [*prepare, str(manifest)], root, timeout)
        else:
            with tempfile.TemporaryDirectory(prefix=".visual-handoff-", dir=root) as temp:
                handoff = Path(temp) / "visuals.json"
                handoff.write_bytes(encoded({"assets": visuals}))
                env = dict(os.environ, PRODUCT_VIDEO_VISUALS=str(handoff))
                step("prepare handoff", [*prepare, str(manifest)], root, timeout, env=env)
    raw = manifest.read_bytes()
    project = load(manifest, check_assets=True, raw=raw)
    if visuals is not None:
        bind_manifest(project, visuals)
    if any(asset_path(root, a["path"]) == output for a in project["assets"].values()):
        raise ValueError("Review output cannot overwrite a manifest asset")

    with tempfile.TemporaryDirectory(prefix=".product-review-", dir=output.parent) as staging:
        video = Path(staging) / "review.mp4"
        step("render", [*renderer, str(manifest), str(video)], root, timeout)
        if not video.is_file() or video.is_symlink():
            raise ValueError("Renderer did not create the staged MP4")
        technical = check_video(project, video, ffprobe)
        step("decode all video and audio", [
            ffmpeg, "-nostdin", "-v", "error", "-xerror", "-i", str(video),
            "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"
        ], Path.cwd(), timeout)
        if manifest.read_bytes() != raw or digest(video) != technical["file_sha256"]:
            raise ValueError("Manifest or video changed during review build")
        load(manifest, check_assets=True, raw=raw)
        os.replace(video, output)
    return dict(technical, project_sha256=hashlib.sha256(raw).hexdigest(),
                full_decode=True, assets_verified=True, output=str(output), review_only=True)
