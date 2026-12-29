# Cutline Conform

[简体中文](README.zh-CN.md) · [Example SRT](examples/timeline.srt) · [Timing audit](examples/timeline.json)

Move SRT subtitles with a video edit. If a shot appears twice, so do its captions. If another camera cuts in, its duration stays on the clock. Use a plain keep list or an [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) video track. **Python 3.9+**, standard library, no media access.

![A ten-second edit uses input cue two in clips two and five, with space for a second camera](docs/timeline.png)

## Follow one camera through a cut

A lecture starts with half a second of black. A 2.5-second close-up plays, a different camera cuts in for 1.5 seconds and the first speaker returns. Which captions survive? Run these from the project directory.

```sh
python timeline.py examples/two-cameras.otio
python timeline.py examples/two-cameras.otio --captions example.srt --source 1 -o camera-a.srt
python timeline.py examples/two-cameras.otio --captions example.srt --source 1 --format html -o review.html
```

The first command lists each source by **first item** and number of clips. The two sources start at items 2 and 3 respectively. The next commands write a new SRT and a standalone [review page](examples/timeline.html). Open the HTML locally. Use `--zh` for Chinese or `--format audit` for every mapping in JSON.

| Input cue | Item | Output time in seconds |
| --- | --- | --- |
| 2 | 2 | 0.500–3.000 |
| 1 | 4 | 5.000–6.500 |
| 2 | 5 | 6.500–7.500 |
| 3 | 7 | 8.000–9.500 |

The selected track runs for 10 seconds. The other camera occupies 3.000–4.500 seconds. All four captions are trimmed. The report omits file paths, clip names, URLs and dialogue. Cue numbers, timing, source grouping and the cut structure remain visible. Review these before sharing.

### Bring your own timeline

1. Export uncompressed UTF-8 `.otio` JSON with straight cuts. Run `python timeline.py edit.otio`. With multiple video tracks, add `--track N` to every command. Count video tracks from 1 in file order. Audio and other tracks are ignored.
2. Match the first item to the clip in your editor. Choose `--source N` when there are several sources. Exactly matching active external URL strings form a source. They are never resolved or opened.
3. Use the original file's SRT starting at file zero. The file start comes from `available_range.start_time`. If it is missing for that source, specify `--origin-ms N`. For a file whose timecode starts at one hour, use `3600000`. The edited track starts at zero regardless of the global timecode.
4. Use a new filename with `-o`. A gap, generator, missing reference, disabled clip or other camera consumes time. It supplies no captions on the selected source. An empty result has an audit and no SRT.

Each input interval includes its start and excludes its end. The clock accumulates fractional durations and rounds **absolute** output boundaries to the nearest millisecond, with ties up. At 24 fps, a thousand one-frame shots end at 41.667 seconds. Fragments rounded to zero duration are counted and omitted. The HTML previews 500 rows. The overview is shown for up to 250 items, 500 rows and six stacked caption lanes. JSON includes the full map.

### Reuse the existing CSV workflow

```sh
python timeline.py examples/reorder.otio --format keep -o ranges.csv
python conform.py example.srt ranges.csv -o from-list.srt
```

The example yields [keep.csv](keep.csv). Conversion is available when one active source fills the track and rounding the source boundaries preserves the output clock and translation of each cue. Otherwise export SRT directly. A gap or a second camera cannot be represented by this two-column format.

Already have two versions of the reference subtitles but no edit list? [Subtitle Offset Studio](https://damienharry.github.io/subtitle-offset-studio/#cuts) can infer possible deletions, show which translated lines change and export a reviewed keep list.

## Start with a keep list

```sh
python conform.py example.srt keep.csv -o edited.srt
python conform.py example.srt keep.csv --format audit
python -m unittest -v
```

The example places the peak-measurement passage first, moves the spring release to 2.500 s, and ends the last cue at 5.500 s. Text and line breaks survive the edit.

## Working with your own data

The keep list has integer in_ms and out_ms columns in playback order. Ranges are half-open. A cue ending at a cut contributes no zero-duration caption. Each overlap with a kept range becomes a new cue. Repeated ranges repeat the matching captions. Gaps inside kept footage are preserved. Output starts at timeline zero and cues are renumbered. Input is UTF-8 plain SubRip. Keep a separate output filename. Both paths handle straight cuts. Provide frame-based timing through the OTIO path above.

Works with subtitles from lectures, field video and interviews. The tool retimes the text track. The edit list must match the edit already applied to the video.

## Audit the edit

The example timeline lasts 6,000 ms. Its final 500 ms are silent. The first result comes from input cue 2, restricted to source milliseconds `[3000, 5000)`, and appears at `[0, 2000)`. Use `--format audit` for the same mapping on every output cue. Numbering is by position in the input and edit list, starting at 1. Repeated ranges have their own edit numbers.

The JSON report omits filenames, original identifiers and dialogue. It includes positions and timings, so check for sensitive patterns before sharing. The default remains SRT on stdout. `-o` creates a fresh UTF-8 file and refuses to overwrite an existing path. Use a separate filename for shell redirection.

To prepare a practice cut, select a role in [CueHarbor](https://github.com/DamienHarry/cueharbor), then export both SRT and the padded `in_ms,out_ms` CSV. A 500–3,000 ms cue in a 200–3,200 ms clip becomes 300–2,800 ms. Cut the actual recording using the same keep ranges.

## Make a one-second subtitle review cut

In the [Bilingual Subtitle Weaver](https://damienharry.github.io/bilingual-subtitle-weaver/) lake demo, keep the offset at `-450 ms` and turn snapping off. Download the complete SRT. Select **Under 300 ms** and 250 ms of padding per side, then download **Review clips · CSV**. The two windows are `4350–4880` and `7800–8350` ms.

```sh
python conform.py bilingual.srt review-clips.csv --format audit
python conform.py bilingual.srt review-clips.csv -o review.srt
```

The edit covers 1,080 ms and produces four cues. Cue 3 appears in both windows. The two flash intervals move to 250–280 ms and 780–830 ms. This operation changes the subtitles only. Apply the identical keep list to the recording in your editor.

在双语字幕工具的湖边示例中，保留提前 450 毫秒的设置并关掉吸附。下载完整 SRT，筛选「短于 300 ms」，两端各留 250 毫秒，下载复核片段 CSV。上面的命令会把两处闪现重排到 1.080 秒的复核时间轴中，并为同样剪辑的画面生成字幕。

## Limits

Each input is limited to 8 MiB, with up to 20,000 numbered cues and 10,000 keep ranges. Up to 100,000 output cues and 32 MiB of retained dialogue are allowed. Missing blank lines between cues, malformed CSV rows, duplicate headers and invalid ranges produce errors. The interval sweep visits overlapping cue and range pairs, with original cue order breaking exact ties. Tests compare it with a direct reference on 500 timelines.

**时间审计**　使用 `--format audit` 导出每条字幕对应的原编号位置、剪辑区间序号、保留部分和新时间码。报告不含台词。使用 `-o` 输出到新文件，可避免覆盖原件。时间单位为毫秒，区间含起点、不含终点。

The OTIO reader supports Timeline.1, Stack.1, Track.1, Gap.1, Clip.1 and Clip.2 with ExternalReference.1, MissingReference.1 or GeneratorReference.1. Use a flat, enabled, untrimmed video track. Transitions, nested edits, effects, retiming, image sequences and compressed archives are unsupported. A clip needs a source range or a finite available range. There is no compositing, audio analysis or video rendering.

The selected edit may contain up to 10,000 items. Up to 32 distinct time bases from 1 to 1,000,000 are supported. Broadcast ratios are recovered from serialized rates within 0.000000001 using denominators up to a million. Literal 23.976 remains 23.976. Timeline and file offsets must stay below 10,000 hours. The same input size, cue, intersection and dialogue budgets apply to both paths.

## Verify the timing

`python -m unittest -v` runs the standard-library tests, including the supplied edits. The three OTIO examples were written by OpenTimelineIO 0.18.1 using fictional sources. For an optional independent check on Python 3.12, install the reference libraries in a separate environment.

```sh
python -m pip install opentimelineio==0.18.1 srt==3.5.3
python verify_otio.py
```

The seeded check generates 700 edits at seven rates, including mixed clocks, gaps and disabled clips. It reads item positions from the reference library and compares all 25,089 resulting captions after a second parser reads the SRT.

## Contributing

Open an issue with a minimal input, the result you expected and the output you saw. Synthetic or openly licensed example data are welcome.

## License

[MIT](./LICENSE).

## Project history

[Original project files and history](https://github.com/DamienHarry/DamienHarry/tree/c6c83db4aa981607a092350eeecd2d77cecf84d5/projects/cutline-conform).
