"""Provider-neutral, opt-in visual inventory and image preparation."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

CACHE = ".product-visuals"


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def exact(obj, required, optional=()):
    if not isinstance(obj, dict) or set(required) - obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError(f"Expected fields {', '.join(required)}; optional: {', '.join(optional)}")


def image_location(root, rel):
    from .cli import asset_path, digest
    p = asset_path(root, rel)
    if not p.is_file():
        raise ValueError(f"Missing visual input: {rel}")
    return {"path": p.relative_to(root).as_posix(), "sha256": digest(p)}


def cache_location(root, key):
    from .cli import asset_path
    p = root / CACHE / key
    if p.resolve() != p or asset_path(root, f"{CACHE}/{key}") != p:
        raise ValueError("Visual cache must not traverse a symlink or junction")
    return p


def cached_image(root, key):
    from .cli import digest, read
    c = cache_location(root, key)
    pic, receipt = c / "image.png", c / "receipt.json"
    if not receipt.exists():
        return None
    if pic.is_symlink() or receipt.is_symlink() or not pic.is_file():
        raise ValueError(f"Broken visual cache entry {key}; inspect it before retrying")
    stamp = read(receipt)
    if stamp != {"key": key, "sha256": digest(pic)}:
        raise ValueError(f"Visual cache hash mismatch for {key}; inspect it before retrying")
    return dict(path=pic.relative_to(root).as_posix(), sha256=stamp["sha256"])


def inventory(plan, root, generator):
    from .cli import read, nonempty, exact_int
    plan = plan.resolve()
    if plan.parent != root:
        raise ValueError("Visual plan must be beside the manifest")
    spec = read(plan)
    exact(spec, ("schema_version", "assets"))
    if type(spec["schema_version"]) is not int or spec["schema_version"] != 1:
        raise ValueError("Unsupported visual plan schema")
    if not isinstance(spec["assets"], dict) or not spec["assets"]:
        raise ValueError("Visual plan must declare at least one asset")
    rows, missing = {}, {}
    for k, slot in spec["assets"].items():
        nonempty(k, "visual slot ID")
        exact(slot, ("shots",), ("existing", "generate"))
        shots = slot["shots"]
        if not isinstance(shots, list) or not shots:
            raise ValueError(f"{k}: provide shot IDs")
        for s in shots:
            nonempty(s, "shot ID")
        if len(set(shots)) != len(shots) or ("existing" in slot) == ("generate" in slot):
            raise ValueError(f"{k}: require unique shot IDs and exactly one of existing or generate")
        if "existing" in slot:
            existing = slot["existing"]
            exact(existing, ("path", "kind"))
            if existing["kind"] not in ("product_photo", "capture", "illustration", "graphic"):
                raise ValueError(f"{k}: unsupported visual kind")
            rows[k] = dict(image_location(root, existing["path"]), kind=existing["kind"],
                           source="existing", shots=shots)
            continue
        g = slot["generate"]
        exact(g, ("provider", "model", "prompt", "width", "height"), ("references", "options"))
        for f in ("provider", "model", "prompt"):
            nonempty(g[f], f"{k}.{f}")
        for f in ("width", "height"):
            if exact_int(g[f], f"{k}.{f}", 1) > 8192:
                raise ValueError(f"{k}: image dimension exceeds 8192")
        refs, options = g.get("references", []), g.get("options", {})
        if not isinstance(refs, list) or not isinstance(options, dict):
            raise ValueError(f"{k}: references must be an array and options an object")
        request = dict(g, options=options, references=[image_location(root, ref) for ref in refs])
        # Bind adapter identity and require the operator to specify real provider/model revision.
        key = fingerprint(["product-image-v1", generator, request])
        row = dict(kind="illustration", source="generated", cache_key=key, shots=shots)
        previously = cached_image(root, key)
        if previously:
            row.update(previously)
        else:
            pending = (cache_location(root, key) / "pending").exists()
            missing.setdefault(key, dict(request=request, slots=[], pending=pending))["slots"].append(k)
        rows[k] = row
    approval = fingerprint(["product-visual-approval-v1", str(root), spec, generator, rows, missing])
    return dict(assets=rows, missing=missing, approval=approval, generator_configured=bool(generator),
                count_missing=len(missing)), plan


def verify_png(image, request, ffmpeg, ffprobe, root, timeout):
    if not image.is_file() or image.is_symlink():
        raise ValueError("Image adapter did not create the staged PNG")
    if image.stat().st_size > 100 * 1024 * 1024:
        raise ValueError("Generated PNG exceeds 100 MiB")
    with image.open("rb") as f:
        if f.read(8) != b"\x89PNG\r\n\x1a\n":
            raise ValueError("Image adapter output is not PNG")
    probe = json.loads(subprocess.check_output([
        ffprobe, "-v", "error", "-f", "png_pipe", "-show_entries",
        "stream=codec_name,width,height", "-of", "json", str(image)
    ], cwd=root, timeout=timeout, encoding="utf-8"))
    streams = probe.get("streams", [])
    if len(streams) != 1 or (streams[0].get("codec_name"), streams[0].get("width"), streams[0].get("height")) != (
            "png", request["width"], request["height"]):
        raise ValueError("Generated PNG dimensions do not match requested dimensions")
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-f", "png_pipe", "-i", str(image),
                    "-frames:v", "1", "-f", "null", "-"], cwd=root, timeout=timeout, check=True)


def resolve(plan, root, generator, approval, ffmpeg, ffprobe, timeout):
    from .cli import digest
    from .review import step
    snapshot, plan = inventory(plan, root, generator)
    if snapshot["missing"] and not generator:
        raise ValueError("Visuals are missing; run visuals to inspect and supply --generator-json or existing assets")
    if snapshot["missing"] and approval != snapshot["approval"]:
        raise ValueError("Visual generation is not approved for this exact inventory; run visuals and pass --approve-visuals")
    for key, item in snapshot["missing"].items():
        if item["pending"]:
            raise ValueError(f"Unresolved generation {key}; inspect the adapter or provider before retrying")
    for key, item in snapshot["missing"].items():
        cached = cache_location(root, key)
        cached.mkdir(exist_ok=True, parents=True)
        if cached_image(root, key):
            continue
        pending = cached / "pending"
        try:
            with pending.open("x", encoding="ascii") as f:
                f.write(key)
        except FileExistsError as exc:
            raise ValueError(f"Unresolved generation {key}; inspect the adapter or provider before retrying") from exc
        # A failed/unknown submission is deliberately left pending. No automatic retry.
        if cached_image(root, key):
            pending.unlink()
            continue
        request = item["request"]
        for ref in request["references"]:
            if image_location(root, ref["path"]) != ref:
                raise ValueError("Visual reference changed after approval")
        with tempfile.TemporaryDirectory(prefix=".generate-", dir=cached) as tmp:
            request_path = Path(tmp) / "request.json"
            image = Path(tmp) / "staged.png"
            request_path.write_bytes(encoded(dict(request, idempotency_key=key)))
            step(f"generate visual {key[:12]}", [*generator, str(request_path), str(image)], root, timeout)
            verify_png(image, request, ffmpeg, ffprobe, root, timeout)
            receipt = Path(tmp) / "receipt.json"
            receipt.write_bytes(encoded({"key": key, "sha256": digest(image)}))
            os.replace(image, cached / "image.png")
            os.replace(receipt, cached / "receipt.json")
        pending.unlink()
    final, _ = inventory(plan, root, generator)
    if final["missing"]:
        raise ValueError("Visual inputs changed during generation; refresh the visual inventory")
    # Compare the original plan bindings; only the missing-to-resolved transition may change.
    for key, row in snapshot["assets"].items():
        if any(final["assets"].get(key, {}).get(f) != v for f, v in row.items()):
            raise ValueError("Visual inputs changed during generation")
    if final["assets"].keys() != snapshot["assets"].keys():
        raise ValueError("Visual slots changed during generation")
    return final["assets"]


def bind_manifest(project, visuals):
    shots = project["shots"]
    generated_digests = {a["sha256"] for a in visuals.values() if a["source"] == "generated"}
    for key, row in visuals.items():
        asset = project["assets"].get(key, {})
        if any(asset.get(f) != row[f] for f in ("path", "sha256", "kind")):
            raise ValueError(f"Manifest did not consume planned visual {key}")
        if {s["id"] for s in shots if key in s["visuals"]} != set(row["shots"]):
            raise ValueError(f"Planned shots did not consume visual {key} as declared")
    for s in shots:
        if any(project["assets"][k]["sha256"] in generated_digests for k in s["proof_visuals"]):
            raise ValueError("Generated illustrations cannot be used as product proof")
