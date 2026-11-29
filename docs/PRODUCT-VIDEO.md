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

## Materials stage: approved copy to a review export

Keep the approved script, shot list and assets in a private directory. The workflow does not write or change the copy. For each shot ID, decide what must be factually accurate, what can be illustrative, and where the title/subtitles will sit. Resolve existing photos, verified screenshots and approved illustrations first; give the generator only the gaps. Product photos and actual screen captures may support claims; generated scenes cannot. After generation, check product fidelity, readability at phone size, and rights separately.

Place `visual-plan.json` beside `project.json`. Use stable manifest asset and shot IDs. One asset may cover multiple shots; declare all of them. Each entry selects exactly one source:

```json
{
  "schema_version": 1,
  "assets": {
    "product": {
      "shots": ["opening"],
      "existing": {"path": "media/product-photo.jpg", "kind": "product_photo"}
    },
    "reading-desk": {
      "shots": ["example"],
      "generate": {
        "provider": "configured-service",
        "model": "selected-model-revision",
        "prompt": "A softly lit reading desk, vertical composition, keep bottom fifth clear; no text or logos.",
        "width": 1080,
        "height": 1920,
        "references": [],
        "options": {}
      }
    }
  }
}
```

Paths are private-project-relative with forward slashes. To use an existing image instead of generating it, switch that slot to `existing`. Pick a width and height your adapter actually supports. Put framing and any visual safe zones in the prompt. `options` is provider-specific and must contain no credentials. Use non-secret provider/model identifiers and bump them when the actual service or model changes. The workflow does not invent new shot prompts, pick a paid service, or estimate provider prices.

1. Run `python -m product_video visuals PRIVATE/visual-plan.json --generator-json '<JSON argv>'` to preview reused assets, unique missing requests, and the exact approval token. No provider is called. `--generator-json` is explicit trusted command argv, not a command accepted from the plan. Use the same argv for the preview and build (prefer absolute executable and adapter paths). For all-existing plans, omit it.
2. Review the requests, provider, potential cost and references before passing that token to `product_video review` with `--visual-plan PRIVATE/visual-plan.json --generator-json '<same JSON argv>' --approve-visuals TOKEN` and the normal prepare/renderer arguments. No approval is needed for a fully cached or all-existing plan. If bytes, model, options, adapter argv, or the missing set change, preview and approve the updated inventory. A trusted operator must not use the token to skip an app's own confirmation or billing requirements.
3. The image adapter runs once per unique missing request. It receives two appended arguments: the JSON request path and a new staged PNG path. The request contains provider, model, exact prompt, dimensions, ordered reference paths with SHA-256 hashes, options and an `idempotency_key`. Resolve reference paths relative to the project working directory, use only the configured provider, validate inputs and provider response, and use the idempotency key where supported. Credentials belong in that adapter's secret store or environment, not in the plan or command line. Exit nonzero on failure. The runner checks PNG format, dimensions and decode, then caches the file and its hash under `.product-visuals/`.
4. The prepare adapter reads the resolved JSON map via `PRODUCT_VIDEO_VISUALS` while it runs. Copy each planned entry's `path`, `sha256`, and `kind` into the corresponding final manifest asset, with `rights: "unverified"` unless separately evidenced. List it in the declared shots. The runner checks these bindings and prevents generated images from being used as product proof. Then normal narration, caption timing, rendering, and technical review checks apply. Without a prepare adapter, the existing manifest must already bind the resolved visuals.
5. On revision keep the prior export and manifest, update only affected slots, preview again and let unaffected visuals reuse their cache. Generation errors stop before rendering and preserve the prior MP4. Completed images remain cached; a failed or interrupted request leaves a `pending` marker to avoid duplicate submission. Inspect the adapter/provider job and recover the result if possible; only clear that exact marker after confirming it is safe to resubmit, then preview and approve again. Do not delete the entire cache for one failed image. Nothing is published by this workflow.

Offline end-to-end check: `python examples/product-video/visual_smoke.py --ffmpeg PATH/ffmpeg --ffprobe PATH/ffprobe`. The sample adapter writes deterministic fixture images, not AI imagery; it demonstrates how to connect a real adapter without publishing private inputs.

For generated image sheets, aligned Remotion layouts and multiple independent review exports, use [Image to Video](IMAGE-TO-VIDEO.md).

For an opt-in Chinese voice profile, pronunciation overrides and word-timed subtitles, see [Chinese narration](CHINESE-NARRATION.md).

## Optional automatic editing of pre-composed shots

See [Automatic cut planning](AUTOMATIC-CUT.md) for local source trims, mandatory narration cue alignment and non-interactive batch review. This lane preserves the normal renderer for every project without the cut sidecars.
