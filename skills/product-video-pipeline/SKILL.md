---
name: product-video-pipeline
description: Produce, revise, or batch-export product videos from briefs, evidence and visuals. Plan and generate images, preserve approved voices and captions, and render verified review copies.
---

# Product Video Pipeline

Locate the Video Workflow Kit checkout and read its docs/PRODUCT-VIDEO.md. Use a separate private project directory. For courseware source fidelity, use the existing courseware-pipeline skill instead.

1. Determine audience, offer, claims and their limits. Link each spoken selling point to verifiable evidence. Create a natural spoken script and a matching shot outline. If the owner supplied an accepted baseline, change only what they asked to change.
2. Prefer real product images and captures for claims. Use authorized image tools to fill gaps with labeled illustrative assets, not fake product proof. Keep images and credentials outside public source control. Optionally add a visual plan beside the manifest, preview the missing images and confirm the configured provider and usage before sending them. Add the resolved assets to the matching shot IDs; never use a generated visual as product proof.
3. Lock approved copy. Use an audition to check the chosen voice, delivery and pronunciations subject to the user's review policy. Do not treat alignment as a pronunciation test. Keep caption text unchanged when fixing a reading. Generate spoken material only with the approved provider, permission and intended-use terms.
4. Use final audio to place captions and shots. Record stable IDs and frame intervals in the project manifest. Run `python -m product_video validate project.json --check-assets` from the checkout with the appropriate manifest path.
5. Reuse the existing renderer. To build a technical review copy in one command, use the optional review entry with a trusted project adapter and renderer as documented. Key any synthesis cache on the submitted text and voice settings, not the line number. For revisions, compare manifests with `python -m product_video impact`. Reuse unaffected frames/audio where possible; if timing no longer fits, update the timeline and recheck sync instead of forcing a splice.
6. When revising an approved cut, require the paced lane in docs/PACING.md for declared pacing or look-preservation work. Keep approved subtitle rendering, basic brightness and composition; give the opening subject a sustained read, cue only on reliable spoken phrase starts, and use one non-reversing clock. A new encoder must not replace the accepted caption look.
7. Read the real phone-size export: confirm readability, panel/title placement, hold time and motion; listen to key phrases and verify sync. Check metadata with `python -m product_video check-export`. Use the human release receipt only after real review and rights checks. Do not publish without authorization.
\
## Batch and image-to-video work\
\
Read the checkout's docs/IMAGE-TO-VIDEO.md. Create a private folder per video and test one representative clip before starting the batch. If the image tool runs in chat, generate and import its images before building; for CLI generation use only an authorized configured adapter and preview its requests per project. Track original and imported asset hashes; reserve real product imagery for proof.\
\
Use the project's renderer. In Remotion keep paired cards on one whole-pixel grid, animate their inner content, and review captions and borders at phone size. Run python -m product_video.batch with a trusted local recipe. Resume only the failed jobs using --only after resolving the failure; inspect any pending image requests before resubmitting. Hand over verified review clips and list any failed or human-review-only checks separately.

For Chinese product voiceover, use the optional preset documented in docs/CHINESE-NARRATION.md when the chosen provider is authorized. Keep display captions separate from pronunciation overrides, audition the rendered result, and leave voice choice configurable.
