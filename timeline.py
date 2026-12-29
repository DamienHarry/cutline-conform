"""Place subtitles on one OpenTimelineIO video track without opening any media."""
import argparse
import json
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Optional

import conform

MAX_DURATION = 35_999_999_999  # milliseconds, just below 10,000 hours
MAX_CLOCK = 10**12
MAX_RATES = 32


def _unique(items):
    data = {}
    for key, value in items:
        if key in data:
            raise ValueError("duplicate property in OTIO JSON")
        data[key] = value
    return data


def _invalid_number(_):
    raise ValueError("non-finite number in OTIO JSON")


def _integer(raw):
    if len(raw) > 32:
        raise ValueError("integer too large in OTIO JSON")
    return int(raw)


def _number(value):
    if type(value) is int:
        if abs(value) > 10**15:
            raise ValueError("timestamp too large")
    elif not isinstance(value, Decimal) or not value.is_finite() or (
        len(value.as_tuple().digits) > 28 or abs(value.as_tuple().exponent) > 24
    ):
        raise ValueError("expected a bounded numeric OTIO time")
    return Fraction(value)


def rounded(ms):
    """One rounding rule for output timestamps. Half a millisecond rounds up."""
    return (2 * ms.numerator + ms.denominator) // (2 * ms.denominator)


def _schema(item, *kinds):
    if not isinstance(item, dict) or item.get("OTIO_SCHEMA") not in kinds:
        raise ValueError("expected " + " or ".join(kinds))
    return item["OTIO_SCHEMA"]


def _enabled(item):
    enabled = item.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError("invalid enabled flag")
    return enabled


def _plain(item):
    if item.get("effects", []) != []:
        raise ValueError("export a cuts-only timeline without effects or time warps")


def _children(container):
    _plain(container)
    if not _enabled(container):
        raise ValueError("selected track or stack is disabled")
    if container.get("source_range") is not None:
        raise ValueError("trimmed track or stack is unsupported, flatten the edit first")
    children = container.get("children")
    if not isinstance(children, list) or not children or len(children) > conform.MAX_RANGES:
        raise ValueError("expected 1 to 10,000 track items")
    return children


class Clock:
    """Exact fractions in milliseconds, including the source timecode origin."""
    def __init__(self):
        self.rates = set()

    def instant(self, item):
        _schema(item, "RationalTime.1")
        value, raw = _number(item.get("value")), _number(item.get("rate"))
        if not 1 <= raw <= 1_000_000:
            raise ValueError("invalid frame rate")
        # Recover a broadcast ratio such as 24000/1001 from the typical
        # floating point serialization. Literal 23.976 remains 2997/125.
        rate = raw.limit_denominator(1_000_000)
        if abs(rate - raw) > Fraction(1, 10**9):
            raise ValueError("unsupported frame rate precision")
        self.rates.add(rate)
        if len(self.rates) > MAX_RATES:
            raise ValueError("too many distinct time bases")
        ms = value * 1000 / rate
        if abs(ms) > MAX_CLOCK:
            raise ValueError("timestamp outside supported clock range")
        return ms

    def span(self, item):
        _schema(item, "TimeRange.1")
        start, duration = self.instant(item.get("start_time")), self.instant(item.get("duration"))
        if duration <= 0:
            raise ValueError("range must have positive duration")
        return start, start + duration


@dataclass(frozen=True)
class Part:
    index: int
    kind: str
    begin: Fraction
    end: Fraction
    source: Optional[int] = None
    source_in: Optional[Fraction] = None

    @property
    def length(self):
        return self.end - self.begin


@dataclass
class Timeline:
    track: int
    video_count: int
    audio_count: int
    timecode: bool
    parts: list
    origins: dict

    def summary(self):
        sources = {}
        counts = {"gap": 0, "muted": 0, "generator": 0, "offline": 0}
        for part in self.parts:
            if part.source is None:
                counts[part.kind] += 1
                continue
            sid = part.source
            row = sources.setdefault(sid, {
                "id": sid, "first_item": part.index, "clips": 0,
                "needs_origin": self.origins[sid] is None,
            })
            row["clips"] += 1
        return {
            "format": "cutline-timeline/1", "unit": "ms", "track": self.track,
            "video_tracks": self.video_count, "ignored_audio_tracks": self.audio_count,
            "has_global_timecode": self.timecode, "items": len(self.parts),
            "duration": rounded(self.parts[-1].end), **counts, "sources": list(sources.values()),
        }


def _reference(clip):
    if clip["OTIO_SCHEMA"] == "Clip.1":
        ref = clip.get("media_reference")
    else:
        refs = clip.get("media_references")
        name = clip.get("active_media_reference_key")
        if not isinstance(refs, dict) or not isinstance(name, str) or name not in refs:
            raise ValueError("missing active media reference")
        ref = refs[name]
    _schema(ref, "ExternalReference.1", "GeneratorReference.1", "MissingReference.1")
    return ref


def read_timeline(text, track=None):
    if len(text) > conform.MAX_BYTES:
        raise ValueError("OTIO input too large")
    try:
        root = json.loads(text.lstrip("\ufeff"), parse_float=Decimal, parse_constant=_invalid_number,
                          parse_int=_integer, object_pairs_hook=_unique)
    except (json.JSONDecodeError, RecursionError, InvalidOperation) as exc:
        raise ValueError("expected an uncompressed UTF-8 .otio JSON timeline") from exc
    _schema(root, "Timeline.1")
    stack = root.get("tracks")
    _schema(stack, "Stack.1")
    videos, audio = [], 0
    for item in _children(stack):
        _schema(item, "Track.1")
        if item.get("kind") == "Video":
            videos.append(item)
        elif item.get("kind") == "Audio":
            audio += 1
        else:
            raise ValueError("unknown track kind")
    if len(videos) == 1 and track is None:
        track = 1
    if type(track) is not int or not 1 <= track <= len(videos):
        if not videos:
            raise ValueError("no video track found")
        raise ValueError(f"select one video track with --track 1 to {len(videos)} in file order")
    clock = Clock()
    media, origins, parts = {}, {}, []
    cursor = Fraction(0)
    for i, item in enumerate(_children(videos[track-1]), 1):
        if isinstance(item, dict) and item.get("OTIO_SCHEMA") == "Transition.1":
            raise ValueError(f"item {i} is a transition, export straight cuts instead")
        kind = _schema(item, "Gap.1", "Clip.1", "Clip.2")
        _plain(item)
        sid = None
        available = None
        if kind == "Gap.1":
            role = "gap"
        else:
            ref = _reference(item)
            if ref.get("available_range") is not None:
                available = clock.span(ref["available_range"])
            if not _enabled(item):
                role = "muted"
            elif ref["OTIO_SCHEMA"] == "GeneratorReference.1":
                role = "generator"
            elif ref["OTIO_SCHEMA"] == "MissingReference.1":
                role = "offline"
            else:
                role = "clip"
                # Equal opaque strings identify the same media. Do not parse,
                # open, log, normalize or follow a URL found in an edit.
                location = ref.get("target_url")
                if not isinstance(location, str) or not location.strip():
                    raise ValueError("expected a nonblank external reference")
                sid = media.setdefault(location, len(media)+1)
                origins.setdefault(sid, None)
                if available:
                    if origins[sid] not in (None, available[0]):
                        raise ValueError(f"conflicting media origins for source {sid}")
                    origins[sid] = available[0]
        if item.get("source_range") is not None:
            a, b = clock.span(item["source_range"])
        elif available:
            a, b = available
        else:
            raise ValueError(f"item {i} needs a source range or available range")
        if available and (a < available[0] or b > available[1]):
            raise ValueError(f"item {i} exceeds the available media range")
        end = cursor + b - a
        if end > MAX_DURATION:
            raise ValueError("timeline exceeds the supported duration")
        parts.append(Part(i, role, cursor, end, sid, a if sid is not None else None))
        cursor = end
    return Timeline(track, len(videos), audio, root.get("global_start_time") is not None, parts, origins)


def _selection(timeline, source, origin_ms):
    if not timeline.origins:
        raise ValueError("no active external source on this track")
    if source is None and len(timeline.origins) == 1:
        source = 1
    if type(source) is not int or source not in timeline.origins:
        raise ValueError("select a source with --source N using the summary")
    origin = timeline.origins[source]
    if origin_ms is not None:
        if type(origin_ms) is not int or abs(origin_ms) > MAX_CLOCK:
            raise ValueError("expected a source origin in integer milliseconds")
        if origin is not None and origin_ms != origin:
            raise ValueError("manual origin conflicts with the available media range")
        origin = Fraction(origin_ms)
    if origin is None:
        raise ValueError("missing available range, specify media start timecode with --origin-ms")
    selected = []
    for part in timeline.parts:
        if part.source != source:
            continue
        a = part.source_in - origin
        b = a + part.length
        if a < 0 or b > MAX_DURATION:
            raise ValueError(f"item {part.index} falls outside the supported file clock")
        selected.append((part, a, b))
    return source, selected


def keep_ranges(timeline, source=None, origin_ms=None):
    """Emit a CSV only when every integral SRT boundary maps identically."""
    _, selected = _selection(timeline, source, origin_ms)
    if len(selected) != len(timeline.parts):
        raise ValueError("keep CSV would lose gaps or other footage, use direct SRT output")
    ranges = []
    for part, a, b in selected:
        # For an integral cue time t, round(t + shift) == t + round(shift).
        # Both clipped endpoints must be representable by that same shift.
        delta = rounded(part.begin - a)
        start, stop = rounded(a), rounded(b)
        if (start >= stop or start + delta != rounded(part.begin)
                or stop + delta != rounded(part.end)):
            raise ValueError(f"item {part.index} loses precision in a keep CSV, use direct SRT output")
        ranges.append((start, stop))
    return ranges


def retime(timeline, cues, source=None, origin_ms=None):
    """Intersect in exact time, then round absolute output boundaries once."""
    if not cues:
        raise ValueError("no subtitle cues to conform")
    source, selected = _selection(timeline, source, origin_ms)
    # Match integral input cues against an enclosing interval, then use
    # the exact fractional boundaries for clipping. No frame-by-frame scan.
    intervals = [(a.__floor__(), b.__ceil__()) for _, a, b in selected]
    hits = [[] for _ in selected]
    sizes, byte_count, collapsed = {}, 0, 0
    for i, j in conform._matches(cues, intervals):
        cue = cues[i]
        part, a, b = selected[j]
        first, last = max(a, cue.start), min(b, cue.end)
        if first >= last:
            continue
        left = rounded(part.begin + first - a)
        right = rounded(part.begin + last - a)
        if left == right:
            collapsed += 1
            continue
        if i not in sizes:
            sizes[i] = len(cue.text.encode("utf-8"))
        byte_count += sizes[i]
        if byte_count > conform.MAX_TEXT:
            raise ValueError("retained caption text exceeds 32 MiB")
        # Sort on the millisecond clock the viewer gets. Sub-frame differences
        # inside equal displayed ranges must not reorder tied subtitles.
        hits[j].append((left, right, i, first != cue.start or last != cue.end))
    output, rows, used, clipped = [], [], set(), 0
    for j, (part, _, _) in enumerate(selected):
        for left, right, i, trimmed in sorted(hits[j]):
            cue = cues[i]
            used.add(i)
            clipped += int(trimmed)
            output.append(conform.Cue(left, right, cue.text))
            rows.append({
                "output_cue": len(output), "source_cue": i + 1, "item": part.index,
                "before": [cue.start, cue.end], "after": [left, right], "clipped": trimmed,
            })
    parts = [
        {"item": p.index, "kind": p.kind, "source": p.source,
         "range": [rounded(p.begin), rounded(p.end)]} for p in timeline.parts
    ]
    audit = {
        "format": "cutline-otio/1", "unit": "ms", "track": timeline.track, "source": source,
        "duration": parts[-1]["range"][1], "selected_clips": len(selected),
        "input_cues": len(cues), "output_cues": len(rows), "unseen_cues": len(cues) - len(used),
        "clipped_outputs": clipped, "submillisecond_omissions": collapsed, "parts": parts, "rows": rows,
    }
    return output, audit


def render(args):
    timeline = read_timeline(conform._input(args.timeline), args.track)
    fmt = args.format or ("srt" if args.captions else "summary")
    if fmt == "summary":
        if args.captions or args.source is not None or args.origin_ms is not None:
            raise ValueError("summary only uses the timeline and optional --track")
        return json.dumps(timeline.summary(), indent=2) + "\n"
    if fmt == "keep":
        if args.captions:
            raise ValueError("omit --captions for a keep CSV")
        spans = keep_ranges(timeline, args.source, args.origin_ms)
        return "in_ms,out_ms\n" + "".join(f"{a},{b}\n" for a, b in spans)
    if not args.captions:
        raise ValueError("choose an SRT file with --captions")
    cues = conform.parse_srt(conform._input(args.captions))
    result, audit = retime(timeline, cues, args.source, args.origin_ms)
    if fmt == "audit":
        return json.dumps(audit, indent=2) + "\n"
    if fmt == "html":
        from timeline_report import html
        return html(audit, args.zh)
    if not result:
        raise ValueError("no surviving captions, try --format audit")
    if audit["submillisecond_omissions"]:
        print("cutline: some fragments rounded to zero duration, see --format audit", file=sys.stderr)
    return conform.serialize(result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("timeline", type=Path, help="uncompressed .otio JSON edit")
    parser.add_argument("--track", type=int, help="1-based video track in file order")
    parser.add_argument("--captions", type=Path, help="SRT on the selected source's original media clock")
    parser.add_argument("--source", type=int, help="1-based source from the summary")
    parser.add_argument("--origin-ms", type=int, help="timecode of source file position zero, if missing")
    parser.add_argument("--format", choices=("summary", "srt", "audit", "html", "keep"),
                        help="defaults to summary, or to srt when --captions is given")
    parser.add_argument("--zh", action="store_true", help="write the HTML report in Chinese")
    parser.add_argument("-o", "--output", type=Path, help="create a new file, never overwrite")
    args = parser.parse_args(argv)
    try:
        if args.zh and args.format != "html":
            raise ValueError("--zh applies to HTML only")
        payload = render(args)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="") as stream:
                stream.write(payload)
        else:
            sys.stdout.buffer.write(payload.encode("utf-8"))
    except OSError:
        parser.exit(2, "cutline: check input paths and choose an unused output file\n")
    except UnicodeError:
        parser.exit(2, "cutline: inputs must be UTF-8 text\n")
    except ValueError as exc:
        parser.exit(2, f"cutline: {exc}\n")


if __name__ == "__main__":
    main()
