"""找動畫專案的根目錄（放 scenes/ 和 out/ 的地方）。

oled-anim 可以單獨使用，這時根目錄就是 oled-anim 自己；
也可以當成別的專案的 git submodule：在那個專案裡執行 oled-anim/main.py，
就會用那個專案的 scenes/ 和 out/，lib/ 與 assets/ 仍然來自 oled-anim。

規則：環境變數 OLED_ANIM_PROJECT；沒有的話，從目前資料夾往上找第一個有 scenes/ 的資料夾；
都找不到就用 oled-anim 自己。
"""

import os
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent  # oled-anim 本身
ASSETS = ENGINE / "assets"


def root() -> Path:
    env = os.environ.get("OLED_ANIM_PROJECT")
    if env:
        return Path(env).resolve()
    cwd = Path.cwd().resolve()
    for p in [cwd, *cwd.parents]:
        if (p / "scenes").is_dir():
            return p
    return ENGINE


def use() -> Path:
    """回傳專案根目錄，並讓 `import scenes.<名稱>` 讀到那個專案的 scenes/。"""
    r = root()
    sys.path.insert(0, str(r))
    return r
