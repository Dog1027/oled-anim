"""讀取 scene 文件字串裡的劇本時間軸，讓程式的時間全部來自劇本。

劇本格式（規範見 docs/script-workflow.md）：

    時間軸（秒）：
    0.0   [fly]    風中吹來一封信
    1.5   [land]   信封緩緩飄落地面
    2.0   結束

  - 「時間軸」那一行之後、到第一個空行為止，每一行是：開始時間 [標籤] 描述
  - 每段的結束就是下一段的開始；最後一行「時間 結束」是影片長度
  - 標籤是英文小寫、數字、底線，程式用它取時間：T["fly"].start
  - 時間要由上往下遞增，第一段從 0 開始

用法（scene 裡）：

    from lib import script
    T = script.timeline(__doc__)
    DURATION = T.duration
    T["flap"].start, T["flap"].end, T["flap"].mid, T["flap"].at(0.3)
"""

import re
from dataclasses import dataclass

_NUM = r"(\d+(?:\.\d+)?)"
_LINE = re.compile(r"^\s*" + _NUM + r"\s+\[([a-z][a-z0-9_]*)\]\s*(.*?)\s*$")
_END = re.compile(r"^\s*" + _NUM + r"\s+(?:結束|\[end\])\s*$")
_RANGE = re.compile(r"^\s*\d+(?:\.\d+)?\s*[-–~]\s*\d+(?:\.\d+)?")
_TIME = re.compile(r"^\s*\d+(?:\.\d+)?\s")


class ScriptError(ValueError):
    """劇本格式錯誤：訊息會指出是哪一行、哪裡不對。"""


@dataclass(frozen=True)
class Segment:
    tag: str
    start: float
    end: float
    text: str
    line: int  # 文件字串裡的行號（從 1 開始），錯誤訊息用

    @property
    def mid(self):
        return (self.start + self.end) / 2

    @property
    def length(self):
        return self.end - self.start

    @property
    def span(self):
        return self.start, self.end

    def at(self, frac):
        """這一段裡 frac（0–1）位置的時間，用來在一段裡再切小步驟。"""
        return self.start + (self.end - self.start) * frac

    def sub(self, f0, f1):
        """這一段裡 f0–f1 的子區間 (start, end)。"""
        return self.at(f0), self.at(f1)


class Timeline:
    def __init__(self, segments):
        self.segments = segments
        self._by_tag = {s.tag: s for s in segments}
        self.duration = segments[-1].end

    def __getitem__(self, tag):
        try:
            return self._by_tag[tag]
        except KeyError:
            raise ScriptError(f"劇本裡沒有標籤 [{tag}]（現有：{', '.join(self._by_tag)}）") from None

    def __contains__(self, tag):
        return tag in self._by_tag

    def __iter__(self):
        return iter(self.segments)

    def sample_times(self, tags=None, fps=30):
        """檢查用的取樣時間：每段的開頭、中間、結尾前一格。tags 指定只取哪幾段。"""
        out = []
        for s in self.segments:
            if tags and s.tag not in tags:
                continue
            out += [s.start, s.mid, max(s.start, s.end - 1 / fps)]
        return sorted(set(round(t, 4) for t in out))


def timeline(doc):
    if not doc:
        raise ScriptError("scene 沒有文件字串，找不到劇本")
    lines = doc.splitlines()
    head = next((i for i, l in enumerate(lines) if "時間軸" in l), None)
    if head is None:
        raise ScriptError("文件字串裡找不到「時間軸」那一行")
    starts, end = [], None  # starts: (時間, 標籤, 描述, 行號)
    for i in range(head + 1, len(lines)):
        raw = lines[i]
        n = i + 1
        if not raw.strip():
            if starts or end is not None:
                break
            continue
        if end is not None:
            raise ScriptError(f"第 {n} 行在「結束」之後；「結束」要是時間軸的最後一行：{raw.strip()}")
        if _RANGE.match(raw):
            raise ScriptError(f"第 {n} 行：時間只要寫開始就好（結束就是下一行的開始），例如「2.0 [flap] …」：{raw.strip()}")
        m = _END.match(raw)
        if m:
            end = (float(m[1]), n, raw)
            continue
        m = _LINE.match(raw)
        if not m:
            if _TIME.match(raw) and "[" in raw:
                raise ScriptError(f"第 {n} 行的標籤格式不對（只能用英文小寫、數字、底線，例如 [flap]）：{raw.strip()}")
            if _TIME.match(raw):
                raise ScriptError(f"第 {n} 行少了 [標籤]：{raw.strip()}")
            raise ScriptError(f"第 {n} 行不是「開始時間 [標籤] 描述」的格式：{raw.strip()}"
                              "（時間軸結束後要空一行）")
        t, tag, text = float(m[1]), m[2], m[3]
        if any(s[1] == tag for s in starts):
            raise ScriptError(f"第 {n} 行的標籤 [{tag}] 重複了")
        if starts and t <= starts[-1][0]:
            raise ScriptError(f"第 {n} 行的時間 {t:g} 要比上一行 [{starts[-1][1]}] 的 {starts[-1][0]:g} 晚：{raw.strip()}")
        starts.append((t, tag, text, n))
    if not starts:
        raise ScriptError("「時間軸」底下沒有任何一段")
    if end is None:
        raise ScriptError(f"時間軸最後要有一行「時間 結束」（影片長度），例如「{starts[-1][0] + 1:g}  結束」")
    if end[0] <= starts[-1][0]:
        raise ScriptError(f"第 {end[1]} 行「結束」的時間要比最後一段 [{starts[-1][1]}] 的 {starts[-1][0]:g} 晚")
    if starts[0][0] != 0:
        raise ScriptError(f"第一段要從 0 開始（現在是 {starts[0][0]:g}）")
    ends = [s[0] for s in starts[1:]] + [end[0]]
    return Timeline([Segment(tag, t, e, text, n) for (t, tag, text, n), e in zip(starts, ends)])
