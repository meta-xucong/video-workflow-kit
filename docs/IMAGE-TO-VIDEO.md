# From new images to a batch of review videos

Keep approved copy, footage, voices, source images, rights records, recipes and outputs in private project folders. The kit does not publish them.

1. Create one folder per video. Freeze its copy, claim evidence, shot IDs, delivery format and whether voice or captions must be preserved.
2. Plan images per shot: approved real photo/capture for product evidence, generated illustration or backdrop for atmosphere. Prefer a real packshot over generated lettering. If an authorized image tool is available only inside Codex/ChatGPT, generate there, save the returned image as a private file, and import it. For a genuinely unattended generation stage, configure a trusted command adapter and use the cost and missing-image preview in [Product Video](PRODUCT-VIDEO.md). The kit does not call the chat image tool from the CLI.
3. For a generated sheet, specify exact rows/columns and a gutter in the prompt. Check visually that dividers and scene boundaries landed where expected. With Pillow available, a two-cell example:

   ```sh
   python examples/product-video/intake_sheet.py PRIVATE/generated/desk.png PRIVATE/media/desk --rows 1 --columns 2 --inset 6 --ids setup result
   ```

   Hold on to the untouched original and sheet receipt. Add the extracted PNGs to the visual plan as `existing` with kind `illustration`, not proof; see the [visual-plan contract](PRODUCT-VIDEO.md). Record the image tool/model and prompt separately when available. Check every crop at the size it will actually occupy, including face/object framing and any unwanted lettering. Generate full-frame heroes separately.
4. Hook up one renderer per job. In Remotion, [PairedCards.jsx](../examples/product-video/remotion/PairedCards.jsx) is a drop-in component for a matched pair of comparison cards. Use one grid, whole-pixel geometry at the target resolution, and identical borders, radii and height. Animate the contents rather than scaling or rotating the borders. Keep captions off the animated layers. For sensitive edges, preview at native size and at phone size; render PNG intermediates if using an intermediate frame sequence, then encode once for delivery.
5. After one representative clip looks and sounds right, run the batch using an operator-authored JSON recipe. It contains executable argv: never fetch and execute one from an untrusted source. Use absolute executable paths because project commands run in project-specific directories.

   ```json
   {
     "jobs": {
       "desk": {"project": "desk-private", "prepare": ["/path/to/python", "/path/to/prepare.py"], "renderer": ["/path/to/python", "/path/to/render.py"]},
       "travel": {"project": "travel-private", "renderer": ["/path/to/python", "/path/to/render.py"]}
     }
   }
   ```

   Project paths are relative to the recipe (or absolute). Each project uses `project.json`, an optional `visual-plan.json` and `review.mp4`. The prepare command is optional if the manifest already exists. For generation inside the CLI, each applicable job also holds `generator` (same argv used during the preview) and `approval` (its exact token when required). Do not copy a token from a different job. Use one project per job, with no nested project roots.

   ```sh
   python -m product_video.batch PRIVATE/batch.json
   python -m product_video.batch PRIVATE/batch.json --only travel
   ```

   The runner builds serially and reports each job, continues after a job fails, and returns nonzero if any selected job fails. A successful rerun replaces that job's review file only after verification; use `--only` to retry failed jobs without rebuilding the rest. Image caching and duplicate-submission protection are inherited from the single-video runner. This batch wrapper does not generate prompts, footage, voices, or approvals on its own.
6. Verify each MP4: shot holds, no jitter, captions clear of platform UI, panel balance and edge quality, product-faithful images, sync and tricky pronunciations. For a visual-only revision compare old/new against the same voice and timing. Technical export/decode success is not permission to publish.

Offline two-project exercise: `python examples/product-video/batch_smoke.py --ffmpeg PATH/ffmpeg --ffprobe PATH/ffprobe`. The smoke uses fixture visuals/audio, not an external service.
