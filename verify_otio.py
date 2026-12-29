"""Optional interoperability check with OpenTimelineIO and the srt package.

Run with Python 3.12, opentimelineio==0.18.1 and srt==3.5.3. Only the
reference check needs these packages. No media is opened or downloaded.
"""
from math import floor
from random import Random

import opentimelineio as otio
import srt

import conform
import timeline

RATES = (24, 25, 30, 60, 24_000/1001, 30_000/1001, 60_000/1001)


def ms(seconds):
    # The reference runtime reports binary floating-point seconds. Allow
    # 0.1 ns at exact half-ms ties after subtracting one hour of timecode.
    return floor(seconds * 1000 + 0.5 + 1e-7)


def span(start, duration, rate):
    return otio.opentime.TimeRange(otio.opentime.RationalTime(start, rate),
                                   otio.opentime.RationalTime(duration, rate))


def create_edit(rng, rate, multi):
    start = otio.opentime.RationalTime(90125, rate)
    root = otio.schema.Timeline(name="Corpus", global_start_time=start)
    video = otio.schema.Track(kind=otio.schema.TrackKind.Video)
    for j in range(rng.randint(1, 19)):
        source = 0 if j == 0 or not multi else rng.choice([0, 0, 0, 0, 1, 1, 2, 3])
        fps = rate if source == 0 else rng.choice(RATES)
        offset, duration = rng.randrange(0, 185), rng.randrange(1, 86)
        if source == 2:
            video.append(otio.schema.Gap(source_range=span(0, duration, fps)))
            continue
        origin = round(3600 * rate) if source == 0 else 0
        ref = otio.schema.ExternalReference(target_url=f"file:///synthetic/source-{source}.mp4",
                                            available_range=span(origin, 1000, fps))
        clip = otio.schema.Clip(name="Interview", media_reference=ref,
                                source_range=span(offset + origin, duration, fps))
        if source == 3:
            clip.enabled = False
        video.append(clip)
    root.tracks.append(video)
    return root


def expected_cues(video, cues):
    expected = []
    for item in video:
        if isinstance(item, otio.schema.Gap) or not item.enabled:
            continue
        if not item.media_reference.target_url.endswith("source-0.mp4"):
            continue
        origin = item.media_reference.available_range.start_time.to_seconds()
        start = item.source_range.start_time.to_seconds() - origin
        stop = start + item.source_range.duration.to_seconds()
        target = item.range_in_parent().start_time.to_seconds()
        batch = []
        for index, cue in enumerate(cues):
            first = ms(target + max(start, cue.start/1000) - start)
            last = ms(target + min(stop, cue.end/1000) - start)
            if last > first:
                batch.append((first, last, index))
        expected.extend((a, b, cues[index].text) for a, b, index in sorted(batch))
    return expected


def main():
    if not __debug__:
        raise RuntimeError("run the check without Python optimization flags")
    rng = Random(679453)
    edits = items = inputs = outputs = kept = refused = 0
    for ix in range(700):
        multi = ix % 3 != 1
        root = create_edit(rng, RATES[ix % len(RATES)], multi)
        video = root.tracks[0]
        items += len(video)
        payload = otio.adapters.write_to_string(root, adapter_name="otio_json")
        track = timeline.read_timeline(payload)
        assert track.summary()["duration"] == ms(root.duration().to_seconds()), ix
        cues = []
        for k in range(rng.randint(2, 41)):
            a = rng.randint(0, 10100)
            cues.append(conform.Cue(a, a + rng.randint(1, 2940), f"源 {k}\nA second line"))
        inputs += len(cues)
        expected = expected_cues(video, cues)
        actual, _ = timeline.retime(track, cues, 1)
        assert expected == [(r.start, r.end, r.text) for r in actual], ix
        outputs += len(actual)
        if actual:
            loaded = srt.parse(conform.serialize(actual))
            assert [(ms(c.start.total_seconds()), ms(c.end.total_seconds()), c.content)
                    for c in loaded] == expected, ix
        if not multi:
            try:
                keep = timeline.keep_ranges(track, 1)
            except ValueError as exc:
                assert "precision" in str(exc), (ix, exc)
                refused += 1
            else:
                assert conform.conform(cues, keep) == actual, ix
                kept += 1
        edits += 1
    print(f"OpenTimelineIO {otio.__version__} · {edits} edits · {items} items · {len(RATES)} rates · "
          f"{inputs} input cues · {outputs} outputs")
    print(f"OK · all absolute edit positions and timestamps agree with OTIO and srt · "
          f"{kept} exact keep CSVs · {refused} lossy conversions blocked")


if __name__ == "__main__":
    main()
