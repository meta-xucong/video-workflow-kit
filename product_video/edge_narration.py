"""Opt-in Edge TTS delivery preset with separate spoken and caption text."""
import argparse
import asyncio
import base64
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata
import wave

from .voice_cache import voice_cache_key

PRESET = "zh-product-narration"
DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
SAMPLE_RATE = 24000
TICKS = 10_000_000


def compact(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def integer(obj, key, default, low, high):
    val = obj.get(key, default)
    if type(val) is not int or not low <= val <= high:
        raise ValueError(f"{key} must be an integer in [{low}, {high}]")
    return val


def read_plan(path):
    plan = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("preset") != PRESET:
        raise ValueError(f"Set preset to {PRESET}")
    voice = plan.get("voice", DEFAULT_VOICE)
    if not isinstance(voice, str) or not voice.strip():
        raise ValueError("voice must be nonempty text")
    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise ValueError("segments must be a nonempty array")
    result = []
    for segment in segments:
        if not isinstance(segment, dict) or not isinstance(segment.get("cues"), list) or not segment["cues"]:
            raise ValueError("Each segment requires a nonempty cues array")
        cues = []
        for cue in segment["cues"]:
            if not isinstance(cue, dict):
                raise ValueError("Expected a caption cue object")
            caption = cue.get("text")
            spoken = cue.get("spoken_text", caption)
            if any(not isinstance(s, str) or not compact(s) for s in (caption, spoken)):
                raise ValueError("Each cue needs nonempty text and spoken text")
            cues.append((caption, spoken))
        result.append((cues, integer(segment, "rate_percent", 10, -50, 50),
                       integer(segment, "pitch_hz", 2, -50, 50),
                       integer(segment, "pause_ms", 180, 0, 3000)))
    return voice, result


def cue_bounds(cues, words, duration):
    """Map cue boundaries to actual provider word boundaries, not estimated times."""
    word_map = {}
    observed = ""
    previous = -1
    for word in words:
        token, offset, length = word["text"], word["offset"], word["duration"]
        if type(offset) is not int or type(length) is not int or offset < max(0, previous) or length <= 0:
            raise ValueError("Invalid provider word timing")
        previous = offset
        normalized = compact(token)
        if normalized:
            word_map[len(observed)] = (offset / TICKS, (offset + length) / TICKS)
            observed += normalized
    expected = "".join(compact(spoken) for _, spoken in cues)
    if not word_map or observed != expected:
        raise ValueError("Provider words do not match spoken text; adjust spoken_text or use verified alignment")
    cursor = 0
    starts = []
    for _, spoken in cues:
        if cursor not in word_map:
            raise ValueError("A cue splits a provider word; move the cue break")
        starts.append(word_map[cursor][0])
        cursor += len(compact(spoken))
    end = next(reversed(word_map.values()))[1]
    if end > duration + .08:
        raise ValueError("Provider word timing extends beyond decoded audio")
    bounds = list(zip(starts, [*starts[1:], min(end, duration)]))
    if any(not 0 <= a < b <= duration for a, b in bounds):
        raise ValueError("Invalid caption intervals")
    return bounds


async def synthesize(spoken, voice, rate, pitch):
    import edge_tts

    audio = bytearray()
    words = []
    async with asyncio.timeout(60):
        stream = edge_tts.Communicate(spoken, voice, rate=f"{rate:+d}%", pitch=f"{pitch:+d}Hz",
                                      boundary="WordBoundary")
        async for part in stream.stream():
            if part["type"] == "audio":
                audio.extend(part["data"])
            elif part["type"] == "WordBoundary":
                words.append({k: part[k] for k in ("text", "offset", "duration")})
    if not audio or not words:
        raise ValueError("Edge TTS did not return audio and word boundaries")
    return bytes(audio), words


def decode(ffmpeg, mp3):
    pcm = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-xerror", "-f", "mp3", "-i", "pipe:0",
                          "-ar", str(SAMPLE_RATE), "-ac", "1", "-f", "s16le", "pipe:1"],
                         input=mp3, stdout=subprocess.PIPE, check=True, timeout=60).stdout
    if len(pcm) == 0 or len(pcm) % 2:
        raise ValueError("Edge TTS returned empty or invalid audio")
    return pcm


def render(plan_path, output, cache, ffmpeg, allow_online, *, synth=synthesize, provider_version=None):
    voice, segments = read_plan(plan_path)
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new output folder: {output}")
    if output.resolve() == cache.resolve() or output.resolve() in cache.resolve().parents:
        raise ValueError("Cache must not be inside the output folder")
    rev = provider_version or version("edge-tts")
    requests = []
    for cues, rate, pitch, pause in segments:
        spoken = "".join(s for _, s in cues)
        key = voice_cache_key(provider="edge-tts", engine=rev, voice=voice, spoken_text=spoken,
                              options={"rate_percent": rate, "pitch_hz": pitch, "boundary": "WordBoundary",
                                       "format": "mp3"})
        requests.append((key, spoken, cues, rate, pitch, pause))
    if not allow_online and any(not (cache / f"{key}.json").is_file() for key, *_ in requests):
        raise ValueError("Uncached lines require explicit --allow-online (sends spoken text to Edge TTS)")
    output.parent.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    timeline, directions = [], []
    cursor = round(.25 * SAMPLE_RATE)
    with tempfile.TemporaryDirectory(prefix=".narration-", dir=output.parent) as stage:
        work = Path(stage) / "output"
        work.mkdir()
        with wave.open(str(work / "narration.wav"), "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
            wav.writeframesraw(b"\0\0" * cursor)
            for key, spoken, cues, rate, pitch, pause in requests:
                entry = cache / f"{key}.json"
                hit = entry.is_file()
                if hit:
                    cached = json.loads(entry.read_text(encoding="utf-8"))
                    mp3, words = base64.b64decode(cached["mp3"], validate=True), cached["words"]
                else:
                    if not allow_online:
                        raise ValueError("A required cache entry disappeared; no online request was made")
                    try:
                        mp3, words = asyncio.run(synth(spoken, voice, rate, pitch))
                    except Exception as exc:
                        raise ValueError(f"Edge TTS request failed ({type(exc).__name__})") from None
                pcm = decode(ffmpeg, mp3)
                bounds = cue_bounds(cues, words, len(pcm) / (2 * SAMPLE_RATE))
                if not hit:
                    with tempfile.NamedTemporaryFile(mode="w", dir=cache, delete=False, encoding="utf-8") as f:
                        pending = Path(f.name)
                        json.dump({"mp3": base64.b64encode(mp3).decode("ascii"), "words": words}, f)
                    pending.replace(entry)
                for (text, _), (a, b) in zip(cues, bounds):
                    timeline.append(dict(id=len(timeline)+1, text=text,
                                         t0=round(cursor / SAMPLE_RATE + a, 4),
                                         t1=round(cursor / SAMPLE_RATE + b, 4)))
                gap = pause * SAMPLE_RATE // 1000
                wav.writeframesraw(pcm)
                wav.writeframesraw(b"\0\0" * gap)
                cursor += len(pcm) // 2 + gap
                directions.append(dict(rate_percent=rate, pitch_hz=pitch, pause_ms=pause, cache_hit=hit))
            wav.writeframesraw(b"\0\0" * (SAMPLE_RATE // 2))
        (work / "timings.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        (work / "voice-report.json").write_text(json.dumps(
            dict(preset=PRESET, provider="edge-tts", library_version=rev, voice=voice,
                 cues=len(timeline), segments=directions, review_required=True), indent=2)+"\n", encoding="utf-8")
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Output appeared during synthesis: {output}")
        work.rename(output)
    return len(timeline)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan", type=Path)
    p.add_argument("output", type=Path, help="New private output folder")
    p.add_argument("--cache", type=Path, required=True, help="Private reusable cache folder")
    p.add_argument("--ffmpeg", default="ffmpeg")
    p.add_argument("--allow-online", action="store_true", help="Send uncached spoken text to Edge TTS")
    a = p.parse_args(argv)
    try:
        count = render(a.plan, a.output, a.cache, a.ffmpeg, a.allow_online)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as e:
        print(f"Narration not written: {e}", file=sys.stderr)
        return 2
    print(f"Wrote review narration and {count} caption cues; audition before publishing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
