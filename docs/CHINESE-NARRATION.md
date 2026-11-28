# Optional Chinese product narration

Use this preset to prepare a private review voice track and time-aligned captions. It is not selected automatically by `review` or `batch`. It uses the community [edge-tts client](https://github.com/rany2/edge-tts) with Microsoft Edge's online service, not the Azure Speech SDK. It requires the client and FFmpeg. Use a provider whose terms and voice rights allow your intended release; this example does not establish commercial-use rights or guarantee the service.

From the checkout (Python 3.11 or newer; 7.3.1 is the tested edge-tts client):

```sh
python -m pip install edge-tts==7.3.1
python -m product_video.edge_narration PRIVATE/voice-plan.json PRIVATE/voice-pass-1 --cache PRIVATE/voice-cache --allow-online
```

Start from [the generic sample](../examples/product-video/zh-narration.json). The default is `zh-CN-XiaoxiaoNeural` (晓晓); optionally set `voice` in the plan. The baseline is `rate_percent: 10`, `pitch_hz: 2` and `pause_ms: 180`. Override each on the segment for a lighter opening, a clearer emphasis or a slower closing. Keep one short sentence or a natural phrase group per segment. Subtitles use each cue's `text` verbatim. If a word is pronounced poorly, optionally supply natural `spoken_text` in that cue; it affects speech only, not display text. Do not guess that a particular spelling always fixes a polyphone or English name: audition the actual audio before accepting it.

WordBoundary timings come from the synthesizer, not an independent check of what was actually spoken. A mismatch with the submitted words, or a cue that splits a reported word, stops the build rather than inventing times. Adjust the cue break or spoken text, or use your project's verified alignment workflow. Change sentence grouping only when it helps phrasing and review the resulting cadence.

The output is a new folder with `narration.wav` (24 kHz mono PCM), `timings.json` (cue IDs, display text and start/end seconds) and `voice-report.json`. Use the WAV as the narration asset and map the cue times into your renderer's frame timeline; update affected shots if speech duration changes. The command does not publish, mix music, or write to the input plan. Uncached lines require `--allow-online`, which sends their spoken text to Edge TTS. For cache-only reruns omit it. The cache is private: it holds speech audio and word metadata, and keys use the actual transmitted text, voice, client version and synthesis settings. Do not commit plans, caches, or generated audio.
