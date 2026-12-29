"""Standalone, script-free review of one cutline-otio/1 audit."""
from collections import Counter

MAX_ROWS = 500
MAX_PARTS = 250
MAX_LANES = 6


def _clock(ms):
    seconds, sub = divmod(int(ms), 1000)
    minutes, s = divmod(seconds, 60)
    hours, m = divmod(minutes, 60)
    return f"{hours:02}:{m:02}:{s:02}.{sub:03}"


def _interval(span):
    a, b = span
    return f'<span class="tc">{_clock(a)}</span> <span class="arrow">→</span> <span class="tc">{_clock(b)}</span>'


def _diagram(report, tr, multi):
    parts, rows = report["parts"], report["rows"]
    duration = int(report["duration"])
    if len(parts) > MAX_PARTS or len(rows) > MAX_ROWS or not duration:
        return ""

    # Pack overlapping captions into separate lanes. Never overpaint a cue.
    positions, ends = [], []
    for row in rows:
        left, right = row["after"]
        lane = next((i for i, end in enumerate(ends) if end <= left), len(ends))
        if lane == MAX_LANES:
            return ""
        if lane == len(ends):
            ends.append(right)
        else:
            ends[lane] = right
        positions.append(lane)
    height = 76 + 32 * max(len(ends), 1)
    out = [
        '<figure aria-hidden="true">',
        f'<svg width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">',
        '<defs><pattern id="gap" width="6" height="6" patternUnits="userSpaceOnUse">'
        '<path d="M-1,1 L1,-1 M0,6 L6,0 M5,7 L7,5" stroke="currentColor" opacity=".3"/>'
        '</pattern></defs>',
    ]
    for k in range(5):
        x = k * 25
        anchor = "start" if not k else "end" if k == 4 else "middle"
        extra = ' class="inner"' if 0 < k < 4 else ""
        out.append(f'<line x1="{x}%" x2="{x}%" '
                   f'y1="24" y2="{height}" stroke="currentColor" opacity=".22" stroke-dasharray="3 3"/>')
        tick = _clock((duration * k + 2) // 4)
        if duration < 60_000:
            tick = tick[6:] + " s"
        elif duration < 3_600_000:
            tick = tick[3:]
        out.append(f'<text{extra} x="{x}%" y="13" text-anchor="{anchor}">{tick}</text>')

    def rect(span, y, size, style, label):
        a, b = map(int, span)
        width = 100 * (b - a) / duration
        if b <= a:
            return
        out.append(f'<rect class="{style}" x="{100*a/duration:.6f}%" width="{width:.6f}%" '
                   f'y="{y}" height="{size}" rx="3"/>')
        needed = 9 * len(label) + 8
        if label and width * 9.8 >= needed:
            middle = 50 * (a + b) / duration
            narrow = " inner" if width * 2.5 < needed else ""
            if width * 6 < needed:
                narrow += " medium"
            out.append(f'<text class="label {style}-ink{narrow}" text-anchor="middle" '
                       f'x="{middle:.6f}%" y="{y+size//2+4}">{label}</text>')

    for part in parts:
        selected = part["source"] == report["source"]
        style = "edit" if selected else ("other" if part["source"] else "gap")
        rect(part["range"], 29, 36, style, f'#{int(part["item"])}' if style != "gap" else "")
    for lane, row in zip(positions, rows):
        cue = int(row["source_cue"])
        label = tr(f"句 {cue}", f"Cue {cue}")
        rect(row["after"], 74 + lane*32, 27, "repeat" if cue in multi else "once", label)
    out.append("</svg></figure>")
    return "".join(out)


_STYLES = """
:root{color-scheme:light dark;--bg:#f3f4f0;--paper:#fff;--ink:#152c35;--quiet:#48616a;--rule:#d5dedb;
--accent:#00695d;--edit:#087669;--other:#e9af69;--once:#deedec;--again:#dce2ff;--wash:#f2f7f6}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1080px;width:94%;margin:32px auto;border:1px solid var(--rule);background:var(--paper);border-radius:16px;overflow:hidden}
header,section,footer{padding:24px clamp(20px,4vw,42px)}
header{background:#122e38;color:#fbfffc;padding-top:26px;padding-bottom:28px}
.brand,.meta,.title,.legend{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px 18px}
.brand{font-weight:700;letter-spacing:1px;font-size:14px;color:#8ce8d2}
.brand span:last-child{color:#d7e5e7;letter-spacing:0;font-weight:500}
.mark{display:inline-block;width:20px;height:13px;transform:skew(-22deg);border:solid currentColor;border-width:0 6px 0 10px;margin:0 10px 0 2px}
h1,h2,dl,dd,figure,p{margin:0}
h1{font-size:clamp(25px,3.2vw,38px);line-height:1.22;letter-spacing:-.03em}
.title{margin-top:23px}
.title code{font:bold clamp(18px,2.2vw,25px) ui-monospace,monospace;color:#a8f6df}
h2{font-size:20px;line-height:1.3;letter-spacing:-.01em}
dl{display:grid;grid-template-columns:repeat(4,1fr);padding:19px clamp(20px,4vw,42px);background:var(--wash)}
dl div{display:flex;align-items:baseline;gap:4px 12px;flex-wrap:wrap;flex-direction:row-reverse;justify-content:flex-end}
dt,.meta p,footer,.note,.scope{font-size:14px;color:var(--quiet)}
dd{font-size:26px;font-weight:700;color:var(--accent)}
figure{margin:20px 0 13px}
svg{display:block;overflow:visible;color:var(--quiet)}
svg text{font:12px ui-monospace,monospace;fill:currentColor}
svg rect{stroke:var(--paper);stroke-width:2px}
svg .label{font:bold 13px system-ui,sans-serif;fill:#122e38}
.edit{fill:var(--edit);background:var(--edit)}
svg .edit-ink{fill:#fff}
.other{fill:var(--other);background:var(--other)}
.once{fill:var(--once);background:var(--once)}
.repeat{fill:var(--again);background:var(--again)}
svg .gap{fill:url(#gap)}
.legend{justify-content:flex-start;color:var(--quiet);font-size:13px}
.legend span{display:inline-flex;align-items:center;gap:7px}
i{display:inline-block;border-radius:3px;width:15px;height:12px}
i.gap{background:repeating-linear-gradient(135deg,transparent 0 3px,#849b9a 3px 4px)}
section+section{padding-top:10px}
.note{margin:12px 0 0}
table{border-collapse:collapse;text-align:left;font-size:14px;width:100%;margin-top:16px}
th,td{padding:12px 8px;border-bottom:1px solid var(--rule)}
th{border-top:1px solid var(--rule);font-size:13px;font-weight:600;color:var(--quiet);background:var(--wash)}
td:first-child{color:var(--accent);font-weight:700}
.tc{font-family:ui-monospace,monospace;white-space:nowrap;font-size:13px}
.arrow{color:var(--quiet)}
b{background:var(--again);color:#213686;padding:3px 6px;border-radius:5px;margin-left:6px;font-size:12px;white-space:nowrap}
.scope{margin-top:13px}
footer{padding-top:0}
@media(max-width:1150px){.medium{display:none}}
@media(max-width:940px){dl div{flex-direction:column-reverse;justify-content:flex-start;gap:0}
.tc{display:block}.arrow{display:none}th,td{padding:9px 5px}}
@media(max-width:720px){main{margin:12px auto}.inner{display:none}dl{grid-template-columns:1fr 1fr;gap:12px}
header,section{padding-top:20px;padding-bottom:20px}.title{margin-top:16px}table,tbody,tr,td{display:block}
thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
tr{padding:11px 0;border-top:1px solid var(--rule);break-inside:avoid}
td{display:grid;grid-template-columns:32% 1fr;align-items:baseline;gap:6px;padding:4px 0;border:none;overflow-wrap:anywhere}
td::before{content:attr(data-key);font-size:13px;color:var(--quiet);font-weight:500}
.tc{display:inline}.arrow{display:inline}.legend{gap:6px 14px}}
@media(max-width:520px){.tc,.arrow{display:block}.arrow{line-height:1}}
@media(prefers-color-scheme:dark){:root{--bg:#0c1b20;--paper:#12262c;--ink:#edf6f8;--quiet:#b6ccd0;
--rule:#38525a;--accent:#87e1cd;--wash:#183039;--edit:#067465}}
@media print{*{print-color-adjust:exact;-webkit-print-color-adjust:exact}
main{width:100%;margin:0;border:0;overflow:visible}
header,section,dl{padding:12px}tr,figure{break-inside:avoid}thead{display:table-header-group}}
"""


def html(report, zh=False):
    """Only a fixed vocabulary and integers from the audit reach the page."""
    def tr(chinese, english):
        return chinese if zh else english

    rows = report["rows"]
    source = int(report["source"])
    track = int(report["track"])
    multi = {key for key, count in Counter(int(row["source_cue"]) for row in rows).items() if count > 1}
    title = tr("剪辑后的字幕落点", "Where the captions land")
    summary = tr(f"视频轨 {track}　·　素材 {source}", f"Video track {track} · Source {source}")
    out = [
        '<!doctype html>', f'<html lang="{tr("zh-CN", "en")}"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
        f'<title>{title} · Cutline Conform</title><style>{_STYLES}</style></head><body><main>',
        '<header><div class="brand"><span><i class="mark"></i>CUTLINE CONFORM</span>',
        f'<span>{summary}</span></div><div class="title"><h1>{title}</h1>',
        f'<code>{_clock(report["duration"])}</code></div></header><dl>',
    ]
    for key, label in [
        ("input_cues", tr("原始字幕", "Input cues")),
        ("output_cues", tr("成片字幕", "Output cues")),
        ("clipped_outputs", tr("被裁短的输出", "Trimmed outputs")),
        ("unseen_cues", tr("未采用的原句", "Unused inputs")),
    ]:
        out.append(f'<div><dt>{label}</dt><dd>{int(report[key])}</dd></div>')
    out.append("</dl>")
    diagram = _diagram(report, tr, multi)
    if diagram:
        n = int(report["selected_clips"])
        count = len(report["parts"])
        breakdown = tr(f"使用 {n} 段所选素材，共 {count} 段", f"{n} of {count} items use this source")
        out.extend([
            '<section><div class="meta">',
            f'<h2>{tr("成片时间线", "Timeline")}</h2><p>{breakdown}</p></div>',
            diagram, '<div class="legend">',
        ])
        for key, label in [
            ("edit", tr("所选素材", "Selected footage")), ("other", tr("其他素材", "Other footage")),
            ("gap", tr("空白或占位", "Gap or placeholder")), ("once", tr("原句出现一次", "Single use")),
            ("repeat", tr("同一原句多次出现", "Reused cue")),
        ]:
            if f'<rect class="{key}"' in diagram:
                out.append(f'<span><i class="{key}"></i>{label}</span>')
        out.extend([
            "</div>",
            '<p class="note">',
            tr("上排编号对应剪辑条目，下排标出原字幕序号。极短片段请查看下表。",
               "Top labels are edit items. Lower labels are input cue numbers. See the table for brief fragments."),
            "</p></section>",
        ])
    else:
        out.append('<section><p class="note">' +
                   tr("此时间线不显示缩略图。请用 JSON 核对完整剪辑条目。",
                      "Overview omitted. Use the JSON audit to inspect every timeline item.") + '</p></section>')
    out.extend([
        '<section><div class="meta">',
        f'<h2>{tr("逐句核对", "Caption map")}</h2>',
        f'<p>{tr("按成片顺序排列，精确至毫秒", "Playback order · millisecond precision")}</p></div>',
    ])
    if len(rows) > MAX_ROWS:
        out.append('<p class="note">' + tr(
            f"仅预览前 {MAX_ROWS} 条，共 {len(rows)} 条。完整记录请导出 JSON。",
            f"Showing {MAX_ROWS} of {len(rows)} outputs. Export JSON for the full map.") + "</p>")
    if report["submillisecond_omissions"]:
        count = int(report["submillisecond_omissions"])
        out.append('<p class="note">' + tr(
            f"{count} 处交集取整后长度为零，已省略。",
            f"{count} intersections rounded to zero duration and were omitted.") + "</p>")
    if not rows:
        out.append('<p class="note">' + tr("所选素材中没有可输出的字幕。", "No surviving captions on this source.") + "</p>")
    else:
        keys = (tr("成片", "Output"), tr("原句", "Input"), tr("片段", "Item"),
                tr("原始时间", "Source time"), tr("成片时间", "Timeline time"), tr("状态", "Extent"))
        out.append('<table><thead><tr>' + ''.join(f'<th scope="col">{key}</th>' for key in keys)
                   + '</tr></thead><tbody>')
        for row in rows[:MAX_ROWS]:
            cue = int(row["source_cue"])
            tag = f'<b>{tr("复用", "Reused")}</b>' if cue in multi else ""
            status = tr("已裁短", "Trimmed") if row["clipped"] else tr("完整", "Full")
            values = (f'{int(row["output_cue"]):02}', f'{cue}{tag}', f'#{int(row["item"])}',
                      _interval(row["before"]), _interval(row["after"]), status)
            out.append('<tr>' + ''.join(f'<td data-key="{k}"><span>{v}</span></td>'
                                        for k, v in zip(keys, values)) + '</tr>')
        out.append("</tbody></table>")
    out.extend([
        "</section><footer>",
        tr("以素材文件和成片各自的起点为零。报告省略文件名、链接和台词，分享前仍请核对时间信息。",
           "Times start at zero for each file and the edit. File names, links and dialogue are omitted. Check timing details before sharing."),
        "</footer></main></body></html>\n",
    ])
    return "\n".join(out)
