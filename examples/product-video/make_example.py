"""Generate a synthetic, private off-line product manifest and assets for tests."""
import argparse
import hashlib
import json
import wave
from pathlib import Path

def create(root):
    root.mkdir(parents=True, exist_ok=True)
    # Refuse to overwrite an existing project.
    if any(root.iterdir()):
        raise ValueError(f"Use an empty example directory: {root}")
    files = {}
    for key, color in (("image-a", (24, 54, 100)), ("image-b", (90, 62, 44))):
        path = root / f"{key}.ppm"
        path.write_bytes(b"P6\n108 192\n255\n" + bytes(color) * (108 * 192))
        files[key] = ("illustration", path)
    for key in ("voice-a", "voice-b"):
        path = root / f"{key}.wav"
        with wave.open(str(path), "wb") as f:
            f.setparams((1, 2, 24000, 0, "NONE", ""))
            f.writeframes(b"\0" * 24000 * 2 * 5)
        files[key] = ("voice", path)
    a = {k: {"kind": kind, "path": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
             "rights": "unverified"} for k, (kind, p) in files.items()}
    claims = {"demo": {"text": "示例卖点", "evidence": "Synthetic fixture only", "approved": True}}
    def timing(start, end):
        return {"start_frame": start, "end_frame": end}
    narration = {}
    shots = []
    for ix, x in enumerate(("a", "b")):
        t = timing(ix * 150, (ix + 1) * 150)
        line = ("一行一行看。", "示例结束。")[ix]
        shots.append({"id": x, **t, "visuals": [f"image-{x}"], "proof_visuals": [], "claims": ["demo"]})
        narration[x] = {**t, "text": line, "audio": f"voice-{x}", "voice": "placeholder",
                        "captions": [{**t, "text": line}]}
    project = dict(schema_version=1, canvas=dict(width=108, height=192, fps=30, min_shot_frames=144),
                   assets=a, claims=claims, narration=narration, shots=shots)
    (root / "project.json").write_text(json.dumps(project, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path)
    create(ap.parse_args().directory)