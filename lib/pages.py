"""信的文字：從劇本讀出、自動斷行分頁、安排每一頁的時間。

劇本裡的格式（規範見 docs/script-workflow.md）：

    信的內容：
    - [write]  「你好：好久不見，最近過得好嗎？
                這裡一切都好。＃第二頁從這裡開始……」

  - 每封信用寫字那一段的標籤對應；「」之間可以跨好幾行，換行和縮排會被忽略
  - 自動斷行（依字寬），／強制換行，＃強制換頁；每頁 4 行
  - 標點不放在行首（，。！？：；」…）、開引號不放在行尾（「『（）
  - 信的最後自動接一顆跳動的愛心（佔一個字的位置）

用法（scene 裡）：

    from lib import pages
    TEXTS = pages.texts(__doc__)                       # {標籤: 文字}
    LETTER = pages.Letter(TEXTS["write"], T["write"], pages.font_measure(font()))
    LETTER.state(t)    # 現在第幾頁、寫到第幾個字、翻頁進度
    LETTER.warnings    # 時間不夠、缺字……（檢查工具會印出來）
"""

import re
from dataclasses import dataclass, field

LINE_BREAK, PAGE_BREAK = "／", "＃"
HEART = "♥"  # 信尾的愛心（畫的時候換成點陣愛心）

# 版面（畫面座標，鏡頭正對信紙時）
TEXT_LEFT = 6
TEXT_RIGHT = 118          # 字最右到這裡；119–123 留給頁碼點點
ROW_Y = (6, 19, 32, 45)   # 四行平均分布（信紙中間沒有摺線）
LINES_PER_PAGE = len(ROW_Y)

# 節奏
CHARS_PER_SEC = 15.0
FLIP_SEC = 0.7            # 翻一頁的時間
MIN_HOLD_SEC = 0.8        # 每頁寫完至少停留這麼久，少於這個就提醒

NO_LINE_START = set("，。、！？：；」』）》…─～,.!?:;)]}%")
NO_LINE_END = set("「『（《([{")


def font_measure(font):
    """依 Zpix 的 12px 格子量字寬：全形 12、半形 6；字型沒有的字回傳 0。
    （pygame 回報的寬度有些全形字是 13，照它排會每行少一個字。）"""
    import unicodedata

    def measure(ch):
        if font.size(ch)[0] <= 0:
            return 0
        return 12 if unicodedata.east_asian_width(ch) in ("W", "F", "A") else 6
    return measure


class TextError(ValueError):
    """信的文字無法排版（例如字型沒有這個字）。"""


def texts(doc):
    """從文件字串的「信的內容」區塊讀出 {標籤: 文字}。沒有這個區塊就回傳空 dict。"""
    lines = doc.splitlines()
    head = next((i for i, l in enumerate(lines) if l.strip().startswith("信的內容")), None)
    if head is None:
        return {}
    out, tag, buf = {}, None, []

    def flush():
        if tag is None:
            return
        block = "\n".join(buf)
        a, b = block.find("「"), block.rfind("」")
        if a < 0 or b < a:
            raise TextError(f"[{tag}] 的文字要用「」包起來")
        body = block[a + 1:b]
        out[tag] = "".join(part.strip() for part in body.splitlines())

    for raw in lines[head + 1:]:
        m = re.match(r"^\s*-\s*\[([a-z][a-z0-9_]*)\]", raw)
        if m:
            flush()
            tag, buf = m[1], [raw[m.end():]]
        elif not raw.strip() and tag is not None and "」" in "\n".join(buf):
            break  # 區塊結束
        elif tag is not None:
            buf.append(raw)
        elif raw.strip():
            break
    flush()
    return out


@dataclass
class Cell:
    ch: str
    x: int
    y: int
    w: int
    page: int
    index: int  # 這封信裡的第幾個字（含愛心）


def layout(text, measure):
    """斷行分頁。measure(ch) 回傳字寬（px），0 代表字型沒有這個字。回傳 (cells, 頁數)。"""
    missing = sorted({ch for ch in text if ch not in (LINE_BREAK, PAGE_BREAK) and measure(ch) <= 0})
    if missing:
        raise TextError(f"字型裡沒有這些字：{' '.join(missing)}")
    width = TEXT_RIGHT - TEXT_LEFT
    pages, page, line, line_w = [], [], [], 0

    def end_line():
        nonlocal line, line_w, page
        page.append(line)
        line, line_w = [], 0
        if len(page) == LINES_PER_PAGE:
            end_page()

    def end_page():
        nonlocal page
        if line:
            page.append([])  # 不會發生：end_line 先處理
        pages.append(page)
        page = []

    chars = list(text) + [HEART]
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch == LINE_BREAK:
            end_line()
            i += 1
            continue
        if ch == PAGE_BREAK:
            if line:
                end_line()
            if page:
                end_page()
            i += 1
            continue
        w = 12 if ch == HEART else measure(ch)
        if line_w + w > width and line:
            # 標點不放行首：把這一行最後一個字一起帶到下一行
            carry = []
            if ch in NO_LINE_START and len(line) > 1:
                carry = [line.pop()]
            # 開引號不放行尾
            while line and line[-1][0] in NO_LINE_END:
                carry.insert(0, line.pop())
            line_w = sum(c[1] for c in line)
            end_line()
            line, line_w = carry, sum(c[1] for c in carry)
        line.append((ch, w))
        line_w += w
        i += 1
    if line:
        end_line()
    if page:
        end_page()

    cells, idx = [], 0
    for p, pg in enumerate(pages):
        for r, ln in enumerate(pg):
            x = TEXT_LEFT
            for ch, w in ln:
                cells.append(Cell(ch, x, ROW_Y[r], w, p, idx))
                x += w
                idx += 1
    return cells, len(pages)


@dataclass
class PageTime:
    write: tuple   # (開始, 結束)：逐字寫
    hold: tuple    # (開始, 結束)：停留
    flip: tuple    # (開始, 結束)：翻到下一頁；最後一頁沒有翻頁，長度 0


@dataclass
class State:
    page: int        # 目前在第幾頁（翻頁中 = 正在翻走的那一頁）
    written: int     # 這一頁已寫好的字數
    flip: float      # 翻頁進度 0–1（0 = 沒有在翻）


@dataclass
class Letter:
    text: str
    segment: object   # lib.script.Segment
    measure: object
    hold: float = None  # 指定每頁停留秒數：整封信的長度由字數決定，不照 segment 的長度（見 length）
    cells: list = field(init=False)
    n_pages: int = field(init=False)
    times: list = field(init=False)
    warnings: list = field(init=False)

    def __post_init__(self):
        self.cells, self.n_pages = layout(self.text, self.measure)
        self.warnings = []
        per_page = [sum(1 for c in self.cells if c.page == p) for p in range(self.n_pages)]
        write = [n / CHARS_PER_SEC for n in per_page]
        flips = FLIP_SEC * (self.n_pages - 1)
        spare = self.segment.length - sum(write) - flips
        hold = spare / self.n_pages if self.hold is None else self.hold
        need = sum(write) + flips + MIN_HOLD_SEC * self.n_pages
        if self.hold is None and hold < MIN_HOLD_SEC:
            self.warnings.append(
                f"[{self.segment.tag}] {self.n_pages} 頁、{sum(per_page) - 1} 字，這一段 {self.segment.length:g} 秒不夠"
                f"（每頁只能停留 {max(hold, 0):.1f} 秒），建議至少 {need:.1f} 秒")
            hold = max(hold, 0.0)
            # 時間不夠時等比例壓縮寫字速度，整段仍照劇本的時間
            scale = (self.segment.length - flips) / max(1e-9, sum(write))
            write = [w * min(1.0, scale) for w in write]
        self.times = []
        t = self.segment.start
        for p in range(self.n_pages):
            w = (t, t + write[p])
            h = (w[1], w[1] + hold)
            f = (h[1], h[1] + (FLIP_SEC if p < self.n_pages - 1 else 0.0))
            self.times.append(PageTime(w, h, f))
            t = f[1]

    @property
    def length(self):
        """寫完整封信（含每頁停留與換頁）要幾秒。"""
        return self.times[-1].flip[1] - self.segment.start

    @property
    def hold_sec(self):
        """每頁停留幾秒。"""
        return self.times[0].hold[1] - self.times[0].hold[0]

    def page_cells(self, p):
        return [c for c in self.cells if c.page == p]

    def state(self, t):
        for p, pt in enumerate(self.times):
            if t < pt.flip[1] or p == self.n_pages - 1:
                n = len(self.page_cells(p))
                if t < pt.write[0]:
                    written = 0
                elif t < pt.write[1]:
                    written = int(n * (t - pt.write[0]) / max(1e-9, pt.write[1] - pt.write[0]))
                else:
                    written = n
                flip = 0.0
                if pt.flip[1] > pt.flip[0] and t >= pt.flip[0]:
                    flip = min(1.0, (t - pt.flip[0]) / (pt.flip[1] - pt.flip[0]))
                return State(p, written, flip)
        return State(self.n_pages - 1, len(self.page_cells(self.n_pages - 1)), 0.0)
