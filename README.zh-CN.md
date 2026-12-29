# Cutline Conform

[English](README.md) · [成片字幕](examples/timeline.srt) · [时间审计](examples/timeline.json)

剪掉片头、换机位、重播一段实验，原字幕怎样跟着画面走？给出素材的 SRT 和剪辑顺序，工具会保留与镜头重叠的台词，并在切点处裁短。**Python 3.9 及以上**即可运行，无需安装依赖或打开视频。

![10 秒双机位示例，同一句字幕随第 2、5 段镜头出现两次](docs/timeline-zh.png)

## 用双机位示例试一遍

在项目目录中执行下列命令。第一条查看素材编号，第二条生成字幕，第三条生成可以离线打开的[时间报告](examples/timeline-zh.html)。

```sh
python timeline.py examples/two-cameras.otio
python timeline.py examples/two-cameras.otio --source 1 --captions example.srt -o camera-a.srt
python timeline.py examples/two-cameras.otio --source 1 --captions example.srt --format html --zh -o review.html
```

成片共 10 秒。开头留黑 0.5 秒，第 3 段切到另一台摄像机，占用 3.000–4.500 秒。主机位的第 2 句被采用两次。表中编号按输入文件出现顺序从 1 开始计算。

| 成片序号 | 原句 | 剪辑条目 | 成片时间（秒） |
| --- | --- | --- | --- |
| 1 | 2 | 2 | 0.500–3.000 |
| 2 | 1 | 4 | 5.000–6.500 |
| 3 | 2 | 5 | 6.500–7.500 |
| 4 | 3 | 7 | 8.000–9.500 |

## 换成自己的工程

1. 从剪辑软件导出未压缩的 UTF-8 [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) JSON 文件。先执行 `python timeline.py edit.otio`。多条视频轨时，在每条命令中加 `--track N`。按文件里的视频轨顺序从 1 编号，忽略音轨和其他视频轨。
2. 查看 `sources` 内的 `first_item`，在编辑器中核对对应条目。空白和占位也占一个条目。多个素材时加 `--source N`。只有活动媒体的地址字符串完全相同才归为同一素材。程序不会解析或访问地址。
3. 提供以**素材文件起点为零**的 SRT。媒体时码从 `available_range.start_time` 读取。整份素材缺少这一信息时，用 `--origin-ms` 明确给出。起始时码为 1 小时就填 `3600000`。成片独立从零计时，忽略全局起始时码。
4. 用 `-o` 指定新文件。该参数拒绝覆盖。省略它时结果写入标准输出。空白、其他机位、停用片段、生成器和离线素材保留时长。没有留下任何字幕时，可用 `--format audit` 查看原因。

报告只包含序号、时间、素材分组和剪辑关系，省略路径、素材名称、链接和台词。分享前仍应确认节奏和剪辑结构是否敏感。HTML 最多预览 500 行。时间图支持 250 个片段、500 行和同时重叠的 6 条字幕。JSON 保留完整记录。

## 只有保留区间时

[keep.csv](keep.csv) 用两列整数 `in_ms,out_ms` 表示素材中要保留的部分，逐行按成片顺序排列。也可以从单素材、无空白的剪辑工程导出。以下首条命令输出与示例 CSV 相同的内容。

```sh
python timeline.py examples/reorder.otio --format keep -o ranges.csv
python conform.py example.srt ranges.csv -o edited.srt
python conform.py example.srt ranges.csv --format audit
```

这组示例把原第 2 句调到开头，第 1 句移到 2.500 秒，最后一句在 5.500 秒结束，总时长 6 秒。区间含起点、不含终点。跨界的字幕裁短，重复的区间重复输出，台词和换行保留。

- 只有剪辑前后两版同语种字幕时，可用 [Subtitle Offset Studio](https://damienharry.github.io/subtitle-offset-studio/#cuts) 推断可能的删减区间，比较译文差异，确认后再导出保留清单。
- 只复核某个角色时，可从 [CueHarbor](https://github.com/DamienHarry/cueharbor) 导出 SRT 和前后留白的 CSV。
- 要排查双语字幕中的闪现，可在 [双语字幕工具](https://damienharry.github.io/bilingual-subtitle-weaver/) 的湖边示例保留提前 450 毫秒并关闭吸附，下载完整 SRT。筛选短于 300 毫秒的字幕，两侧各留 250 毫秒，下载复核片段 CSV。用 `conform.py` 处理这两个文件会得到 1.080 秒的时间线，共 4 条字幕。视频需要在编辑器里另行应用同一份清单。

## 精度与限制

OTIO 路径用分数累计镜头时长，只在成片绝对时间上四舍五入到毫秒。每秒 24 帧时，1,000 个单帧镜头合计 41.667 秒。四舍五入后时长为零的交集会被计数并省略。若按毫秒取整的素材切点无法保持每条字幕的位移与成片时钟一致，或清单无法表达空白和其他素材，请直接输出 SRT。

支持 Timeline.1、Stack.1、Track.1、Gap.1、Clip.1、Clip.2 及 ExternalReference.1、MissingReference.1、GeneratorReference.1。请使用启用、未裁边、无嵌套的单条视频轨。每段需要剪辑范围或有限的素材范围。暂不支持转场、特效、变速、图片序列、多轨合成或压缩包。

每份输入上限 8 MiB，最多 20,000 条字幕、10,000 个片段、100,000 处交集和 32 MiB 保留台词。时间基种类不超过 32，速率介于 1 与 1,000,000 之间。恢复常用广播帧率时，分母上限为一百万，容差为十亿分之一。精确写作 23.976 的速率保留原值。成片和文件内偏移不得达到 10,000 小时。

## 验证

执行 `python -m unittest -v` 即可运行标准库测试。附带的三个 OTIO 示例由 OpenTimelineIO 0.18.1 写出，素材地址都是虚构的。可在独立的 Python 3.12 环境中用官方库和另一个 SRT 解析器复核。

```sh
python -m pip install opentimelineio==0.18.1 srt==3.5.3
python verify_otio.py
```

固定随机种子生成 700 条时间线，覆盖 7 种帧率、空白、停用片段和混合时间基。按官方库给出的镜头位置逐句比对 25,089 条输出。

[MIT 许可证](LICENSE)
