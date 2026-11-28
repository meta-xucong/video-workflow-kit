# Product video: from product facts to a reviewed export

Use this route when the source is a product brief, not a lesson that must be faithfully remade. The [courseware route](PIPELINE.md) and the existing offline Voice Director commands stay unchanged. The product route is an agent workflow with an offline handoff checker, not a standalone generator, new renderer, or publishing client.

## Workflow

1. Establish the audience, offer, first-use conditions and claim evidence. Draft a spoken script and map each selling point to a shot. Distinguish real product photos or verified captures from illustration. Do not present generated UIs or packaging as proof. Use the product owner's supplied or authorized evidence.
2. Plan visuals before generating assets. Reuse reliable source imagery first; fill gaps with the configured image tool, subject to transfer/cost permissions. Keep source assets, references, review material and license evidence in the private project. Avoid fake brand text; use separately rendered overlays.
3. Try a short audition, especially names, English terms and Mandarin polyphones. Keep spoken direction separate from exact script and captions. Reuse the existing offline Voice Director for optional backend preparation. Generate narration with the chosen external provider only as authorized. Edge outputs with unconfirmed commercial-use rights are suitable for a review cut only; commercial eligibility must come from evidence for the actual provider/tier/output. Do not silently switch voices or providers.
4. Time captions to the produced audio, not an estimated word count. Give each shot a stable ID; set a minimum hold in the target canvas, then manually check reading time against content density. On phones, keep titles and captions away from overlays; polish hierarchy, text edges and motion as the brief requests. Use the existing project renderer, e.g. HyperFrames. Do not add a renderer to this repository.
5. Inspect the actual export for readable layouts, motion stability, audio/video sync and pronunciation. Independently verify product claims. A metadata PASS does not decode all frames, validate phonetics, or prove ownership. Use a reference export and a prior manifest for local revision. With unchanged timings, change only the affected shot or narration segment where the renderer supports it; retain the video stream for a voice-only splice. Verify the new export again. Never publish from this workflow.

## Offline commands

Run from the checkout root with Python 3.12 (same runtime as the old CLI; no additional pip dependencies).

```powershell
python -m product_video --help
python -m product_video validate PATH/project.json --check-assets
python -m product_video impact PATH/before.json PATH/project.json
python -m product_video check-export PATH/project.json PATH/final.mp4 --ffprobe PATH/ffprobe.exe
```

Place the before/after manifests beside their private asset directories; each manifest resolves relative to its own directory. The impact command verifies both asset snapshots, so keep changed bytes at distinct asset paths across revisions. Use POSIX separators even on Windows. The impact report identifies shots, caption changes and narration segments for review; it neither modifies files nor guarantees a provider splice fits. After changes to timing or canvas geometry, recheck the scene/subtitle timeline and rerender. For other changes, follow the affected IDs.

| Field | Contract |
| --- | --- |
| canvas | Dimensions, integer fps and minimum shot length in frames |
| claims | Stable ID, wording, recorded evidence and approval |
| assets | Stable ID, relative file path, kind, SHA-256 and rights status; confirmed rights require an evidence reference |
| narration | Stable ID, exact text, voice identifier, audio asset ID, half-open frame interval, exact captions with half-open intervals (include any boundary spaces present in the locked text), optional synthesis-only pronunciation overrides |
| shots | Stable ID, contiguous half-open frame interval, visual and claim IDs, and proof-visual IDs when applicable. Proof visuals must be real product photos/captures. Put renderer-specific layout (e.g. preset, typography or locked camera) under each shot as `presentation`; the impact checker treats a changed shot record as a visual edit. |

The manifest is a handoff, not a claims verifier. An illustration may be used in a shot but cannot be listed as visual proof. The checker does not assess the evidence records themselves. Use the optional human release receipt only after the actual commercial release checks are done:

```powershell
python -m product_video check-export PATH/project.json PATH/final.mp4 --ffprobe PATH/ffprobe.exe --release-review PATH/review.json
```

The receipt contains `file_sha256` (from the metadata check), `project_sha256` (hash of the exact current manifest bytes), and `claims`, `visual_layout`, `caption_readability`, `sync`, `pronunciation` `full_decode`, and `rights` objects, each with `pass: true` and a nonempty `evidence` note. For full-decode evidence, run `ffmpeg -v error -xerror -i PATH/final.mp4 -f null -` and record the result. The release check will also verify private asset hashes and require recorded commercial-use rights for every used visual and narration file. For `rights`, review anything the external renderer adds or mixes in, including music, sound effects, fonts and other materials outside the v1 manifest. A passed receipt is not an automated rights determination or authorization to publish. After any adjustment, renew the relevant evidence and bind the receipt to the new export and manifest.

## Small reproducible example

```powershell
python examples/product-video/make_example.py ../private-product-demo
python -m product_video validate ../private-product-demo/project.json --check-assets
```

The example generates two synthetic graphics and two silent WAV placeholders, not actual TTS. To test the complete offline handoff with an existing installed FFmpeg and FFprobe, run `python examples/product-video/smoke.py --ffmpeg PATH/ffmpeg.exe --ffprobe PATH/ffprobe.exe`. This renders a small fixture, replaces only its first shot and confirms the second decoded shot and the encoded audio were preserved. It uses a temporary directory and no private source material. To automate your own project, follow [the product-video skill](../skills/product-video-pipeline/SKILL.md). To register it in Codex, copy only the `skills/product-video-pipeline` folder into your configured Codex skills directory, provided that destination does not already contain a different skill. This is optional; the existing installation procedure and four installed skills are unchanged.

## One-command review build

Run a trusted project adapter and renderer from the checkout root:

```powershell
python -m product_video review PATH/project.json PATH/review.mp4 --ffmpeg ffmpeg --ffprobe ffprobe -- python PATH/render.py
```

Use an absolute adapter path (or paths relative to the manifest directory). The renderer receives two appended arguments: the manifest path and a fresh staging MP4 path. An optional `--prepare-json` takes a command as a JSON argv array, e.g. `'["python","prepare.py"]'` (shell quoting varies). The prepare adapter receives the manifest path as its last argument and may generate narration, timed captions and the manifest. Both adapters run with the manifest directory as their working directory; use absolute executable paths when needed. Set `--timeout` (seconds) to adjust the default 900-second per-step limit.

Only execute adapters you trust. Commands are explicit CLI arguments, never read from a manifest, and no shell is used. The command checks asset hashes before rendering, checks export geometry and timing, decodes both streams, and rechecks hashes before atomically replacing the requested MP4. A failed render preserves an existing output. The prepare adapter owns its intermediate files. The result is a technical **review copy**, not a release receipt: review the spoken words, layout and rights separately. This neither supplies a renderer/TTS service nor publishes.

For a synthesis adapter, use `from product_video.voice_cache import voice_cache_key`. Pass the provider, engine/model revision, voice and exact submitted text, plus all parameters that affect audio (such as rate, pitch, output format and any pronunciation overrides). Use non-secret IDs and never put credentials in the key inputs. Store audio and any timing sidecar under that key; publish cache entries only once all required files are complete. An unchanged line can reuse its cache after another line changes.

Run the independent desk-lamp fixture with "python examples/product-video/review_smoke.py --ffmpeg PATH/ffmpeg.exe --ffprobe PATH/ffprobe.exe". It exercises a cold build, a one-line change and unchanged cache reuse, and verifies that missing/corrupt output or a mismatched asset hash cannot replace the last good file.
