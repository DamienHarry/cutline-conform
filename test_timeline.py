"""Reference, fixture and failure cases for cuts-only OTIO support."""
import json
import random
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import conform
import timeline
import timeline_report
from conform import Cue


ROOT = Path(__file__).resolve().parent
EX = ROOT / "examples"


def read(name):
    return (EX / name).read_text(encoding="utf-8")


def span(a, length, rate=1000):
    def t(value):
        return {"OTIO_SCHEMA": "RationalTime.1", "rate": rate, "value": value}

    return {"OTIO_SCHEMA": "TimeRange.1", "start_time": t(a), "duration": t(length)}


def clip(a=0, length=50, *, rate=1000, location="file:///demo.mp4", origin=0):
    ref = {"OTIO_SCHEMA": "ExternalReference.1", "target_url": location}
    if origin is not None:
        ref["available_range"] = span(origin, 200000, rate)
    return {"OTIO_SCHEMA": "Clip.1", "source_range": span(a, length, rate), "media_reference": ref}


def video(parts):
    return {"OTIO_SCHEMA": "Track.1", "kind": "Video", "children": parts}


def raw(*tracks):
    return json.dumps({"OTIO_SCHEMA": "Timeline.1",
                       "tracks": {"OTIO_SCHEMA": "Stack.1", "children": tracks}})


def edit(*parts):
    return timeline.read_timeline(raw(video(parts)))


def cli(*args, status=0):
    run = subprocess.run([sys.executable, "-B", "timeline.py", *args], cwd=ROOT,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if run.returncode != status or b"Traceback" in run.stderr:
        raise AssertionError((run.returncode, run.stderr))
    if status:
        assert not run.stdout
        return run.stderr.decode("utf-8")
    return run.stdout.decode("utf-8")


class ExampleTests(unittest.TestCase):
    def test_official_two_camera_edit(self):
        timeline_data = timeline.read_timeline("\ufeff" + read("two-cameras.otio"))
        s = timeline_data.summary()
        self.assertTrue(s["has_global_timecode"])
        self.assertEqual((s["items"], s["duration"], s["gap"]), (7, 10000, 2))
        self.assertEqual(s["sources"], [
            {"id": 1, "first_item": 2, "clips": 4, "needs_origin": False},
            {"id": 2, "first_item": 3, "clips": 1, "needs_origin": False},
        ])
        cues = conform.parse_srt((ROOT / "example.srt").read_text(encoding="utf-8"))
        output, audit = timeline.retime(timeline_data, cues, 1)
        self.assertEqual([(r.start, r.end) for r in output],
                         [(500, 3000), (5000, 6500), (6500, 7500), (8000, 9500)])
        self.assertEqual([r["source_cue"] for r in audit["rows"]], [2, 1, 2, 3])
        self.assertEqual([r["item"] for r in audit["rows"]], [2, 4, 5, 7])
        self.assertEqual(conform.serialize(output), read("timeline.srt"))
        self.assertEqual(audit, json.loads(read("timeline.json")))
        for zh, name in [(False, "timeline.html"), (True, "timeline-zh.html")]:
            self.assertEqual(timeline_report.html(audit, zh), read(name))
        second, _ = timeline.retime(timeline_data, cues, 2)
        self.assertEqual(second, [Cue(3500, 4500, cues[0].text)])
        with self.assertRaisesRegex(ValueError, "--source"):
            timeline.retime(timeline_data, cues)
        with self.assertRaisesRegex(ValueError, "lose gaps"):
            timeline.keep_ranges(timeline_data, 1)

    def test_official_reorder_round_trip(self):
        result = cli("examples/reorder.otio", "--format", "keep")
        self.assertEqual(result, (ROOT / "keep.csv").read_text(encoding="utf-8"))
        normal = conform.conform(conform.parse_srt((ROOT / "example.srt").read_text(encoding="utf-8")),
                                 [(3000, 5000), (0, 2000), (7000, 9000)])
        self.assertEqual(cli("examples/reorder.otio", "--captions", "example.srt"), conform.serialize(normal))

    def test_three_fractional_frames(self):
        three = timeline.read_timeline(read("short-clips.otio"))
        self.assertEqual(three.parts[-1].end, Fraction(1001, 8))
        self.assertEqual(timeline.keep_ranges(three), [(0, 42), (42, 83), (125, 167)])
        result, _ = timeline.retime(three, [Cue(0, 500, "test")])
        self.assertEqual([(c.start, c.end) for c in result], [(0, 42), (42, 83), (83, 125)])

    def test_accumulated_clock_rounds_once(self):
        repeated = edit(*[clip(0, 1, rate=24)] * 1000)
        result, audit = timeline.retime(repeated, [Cue(0, 50, "frame")])
        self.assertEqual(audit["duration"], 41667)
        self.assertEqual(len(result), 1000)
        self.assertEqual(result[-1].end, 41667)
        self.assertTrue(all(a.end == b.start for a, b in zip(result, result[1:])))
        self.assertEqual({cue.end-cue.start for cue in result}, {41, 42})
        with self.assertRaisesRegex(ValueError, "precision"):
            timeline.keep_ranges(repeated)

    def test_zero_length_after_rounding_and_half_open_edges(self):
        line = edit(clip(0, 1, rate=4000), clip(1, 1, rate=4000), clip(5, 2))
        result, audit = timeline.retime(line, [Cue(0, 5, "early"), Cue(5, 7, "middle"), Cue(7, 9, "late")])
        self.assertEqual(result, [Cue(0, 1, "early"), Cue(1, 3, "middle")])
        self.assertEqual(audit["submillisecond_omissions"], 1)
        self.assertEqual(audit["unseen_cues"], 1)
        self.assertIn("zero duration", timeline_report.html(audit))

    def test_sorted_on_displayed_endpoints(self):
        line = edit(clip(1, 5, rate=1250))
        captions = [Cue(1, 4, "1"), Cue(0, 4, "2"), Cue(0, 6, "3"), Cue(0, 5, "4")]
        direct, _ = timeline.retime(line, captions)
        self.assertEqual([c.text for c in direct], ["1", "2", "3", "4"])
        self.assertEqual(direct, conform.conform(captions, timeline.keep_ranges(line)))

    def test_csv_exactness_against_exhaustive_input_boundaries(self):
        # For every accepted CSV, compare all positive integer intervals on a
        # small source clock, including simultaneous starts and clipped ends.
        rng = random.Random(233)
        inputs = [Cue(i, j, f"{i}/{j}") for j in range(1, 14) for i in range(j)]
        rng.shuffle(inputs)
        accepted = refused = 0
        for _ in range(200):
            parts = [clip(rng.randint(0, 8), rng.randint(1, 6), rate=rng.choice([800, 1000, 1250, 2000]))
                     for _ in range(rng.randint(1, 4))]
            track = edit(*parts)
            try:
                ranges = timeline.keep_ranges(track)
            except ValueError:
                refused += 1
                continue
            accepted += 1
            self.assertEqual(timeline.retime(track, inputs)[0], conform.conform(inputs, ranges))
        self.assertGreater(accepted, 50)
        self.assertGreater(refused, 50)


class FormatTests(unittest.TestCase):
    def test_select_video_only(self):
        audio = dict(video([]), kind="Audio")
        raw_edit = raw(audio, video([clip()]), audio, video([clip(2, 12)]))
        with self.assertRaisesRegex(ValueError, "--track"):
            timeline.read_timeline(raw_edit)
        second = timeline.read_timeline(raw_edit, 2)
        self.assertEqual((second.track, second.video_count, second.audio_count), (2, 2, 2))
        self.assertEqual(timeline.keep_ranges(second), [(2, 14)])
        with self.assertRaisesRegex(ValueError, "no video"):
            timeline.read_timeline(raw(audio))
        with self.assertRaises(ValueError):
            timeline.read_timeline(raw_edit, True)

    def test_missing_origin_is_explicit(self):
        item = clip(90000, 25, rate=25, origin=None)
        line = edit(item)
        self.assertTrue(line.summary()["sources"][0]["needs_origin"])
        with self.assertRaisesRegex(ValueError, "--origin-ms"):
            timeline.keep_ranges(line)
        self.assertEqual(timeline.keep_ranges(line, origin_ms=3600000), [(0, 1000)])
        with self.assertRaisesRegex(ValueError, "clock"):
            timeline.keep_ranges(line, origin_ms=3600001)
        explicit = clip(90025, 25, rate=25, origin=90000)
        both = edit(item, explicit)
        self.assertEqual(timeline.keep_ranges(both), [(0, 1000), (1000, 2000)])
        with self.assertRaisesRegex(ValueError, "conflicts"):
            timeline.keep_ranges(both, origin_ms=0)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            edit(explicit, clip(0))

    def test_available_range_as_full_clip(self):
        item = clip(0, 50, origin=-80)
        del item["source_range"]
        self.assertEqual(timeline.keep_ranges(edit(item)), [(0, 200000)])
        with self.assertRaisesRegex(ValueError, "exceeds"):
            edit(clip(10, 20, origin=15))
        item["media_reference"].pop("available_range")
        with self.assertRaisesRegex(ValueError, "needs a source range"):
            edit(item)

    def test_placeholders_advance_time(self):
        generator, missing = clip(0, 24), clip(0, 40)
        generator["media_reference"] = {"OTIO_SCHEMA": "GeneratorReference.1"}
        missing["media_reference"] = {"OTIO_SCHEMA": "MissingReference.1"}
        line = edit(dict(clip(0, 27), enabled=False), generator, missing, clip(0, 12))
        self.assertEqual([p.kind for p in line.parts], ["muted", "generator", "offline", "clip"])
        self.assertEqual(timeline.retime(line, [Cue(1, 10, "visible")])[0], [Cue(92, 101, "visible")])
        with self.assertRaisesRegex(ValueError, "no active"):
            timeline.keep_ranges(edit(missing))

    def test_active_reference_and_identity(self):
        first = clip(0, 5)
        ref = first.pop("media_reference")
        first.update(OTIO_SCHEMA="Clip.2", media_references={"proxy": {}, "online": ref},
                     active_media_reference_key="online")
        data = edit(first, clip(), clip(location="file:///DEMO.mp4")).summary()
        self.assertEqual([s["clips"] for s in data["sources"]], [2, 1])
        first["active_media_reference_key"] = "unknown"
        with self.assertRaisesRegex(ValueError, "active media"):
            edit(first)
        with self.assertRaisesRegex(ValueError, "nonblank"):
            edit(clip(location="  "))

    def test_reject_ambiguous_edits(self):
        for item in [
            {"OTIO_SCHEMA": "Transition.1"}, {"OTIO_SCHEMA": "Stack.1"},
            dict(clip(), effects=[{"OTIO_SCHEMA": "LinearTimeWarp.1"}]),
            dict(clip(), enabled=1), clip(2, 0), clip(0, 2, rate=0),
            clip(0, 2, rate=True), clip(0, 1.2e-35), clip(0, 1_000_000, rate=0.5),
        ]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                edit(item)
        for fields in ({"enabled": False}, {"effects": [1]}, {"source_range": span(0, 1)}):
            with self.assertRaises(ValueError):
                timeline.read_timeline(raw(dict(video([clip()]), **fields)))
        with self.assertRaisesRegex(ValueError, "time bases"):
            edit(*[clip(0, 1, rate=r) for r in range(1, 34)])

    def test_invalid_json(self):
        for raw_text in ["", "[]", "{", '{"x":1,"x":2}', "[NaN]", "[1e999999999999999999999]",
                         "[" * 2000 + "]" * 2000, "[" + "9" * 256 + "]"]:
            with self.subTest(length=len(raw_text)), self.assertRaises(ValueError):
                timeline.read_timeline(raw_text)


class ReportTests(unittest.TestCase):
    def test_text_and_location_never_appear_in_reports(self):
        private = "</script>private-home-video"
        line = edit(clip(location=private))
        _, report = timeline.retime(line, [Cue(3, 4, private)])
        self.assertNotIn(private, json.dumps([line.summary(), report]))
        for zh in [True, False]:
            page = timeline_report.html(report, zh)
            self.assertNotIn(private, page)
            self.assertNotIn("<script", page)
            self.assertIn("default-src 'none'", page)
            self.assertIn('<html lang="zh-CN">' if zh else '<html lang="en">', page)

    def test_empty_dense_and_large_reports(self):
        line = edit(clip())
        _, empty = timeline.retime(line, [Cue(80, 120, "outside")])
        self.assertIn("No surviving captions", timeline_report.html(empty))
        for n in (6, 7, 502):
            _, audit = timeline.retime(line, [Cue(0, 3, "many")] * n)
            page = timeline_report.html(audit)
            self.assertEqual("<svg" in page, n == 6)
            self.assertEqual(page.count("</tr>"), min(n, 500)+1)
            self.assertEqual("Showing 500 of" in page, n > 500)

    def test_cli_reports_and_no_overwrite(self):
        args = ("examples/two-cameras.otio", "--source", "1", "--captions", "example.srt")
        self.assertEqual(cli(*args, "--format", "html", "--zh"), read("timeline-zh.html"))
        self.assertEqual(cli(*args, "--format", "audit"), read("timeline.json"))
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "demo.srt"
            self.assertFalse(cli(*args, "-o", out))
            self.assertEqual(out.read_bytes(), read("timeline.srt").encode("utf-8"))
            self.assertIn("unused output", cli(*args, "-o", out, "--format", "html", status=2))
            self.assertEqual(out.read_bytes(), read("timeline.srt").encode("utf-8"))
            out.write_bytes(b"\xff")
            self.assertIn("UTF-8", cli(out, status=2))

    def test_cli_rejects_ignored_flags(self):
        one = "examples/reorder.otio"
        for flags in [
            ("--format", "audit"), ("--format", "html"), ("--zh",),
            ("--source", "1"), ("--origin-ms", "0"), ("--format", "keep", "--captions", "example.srt")
        ]:
            with self.subTest(flags=flags):
                self.assertIn("cutline:", cli(one, *flags, status=2))


if __name__ == "__main__":
    unittest.main()
