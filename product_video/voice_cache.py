"""Cache identity for synthesis adapters; deliberately independent of timing and rendering."""
import hashlib
import json


def voice_cache_key(*, provider, engine, voice, spoken_text, options=None):
    """Hash the actual submitted text and all synthesis-affecting settings.

    Supply engine, service/model revision and, where relevant, namespace using
    non-secret identifiers. Include output format, prosody and overrides in
    options if not already represented by the exact submitted text.
    """
    for name, value in (("provider", provider), ("engine", engine), ("voice", voice), ("spoken_text", spoken_text)):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be nonempty text")
    if options is not None and (not isinstance(options, dict) or any(not isinstance(k, str) for k in options)):
        raise ValueError("options must be a JSON object with string keys")
    encoded = json.dumps(["voice-cache-v1", provider, engine, voice, spoken_text, options or {}],
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
