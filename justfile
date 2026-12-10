# 列出所有指令
default:
    @just --list

# 安裝 / 同步相依套件
setup:
    uv sync

# 列出所有動畫與輸出狀態
list:
    @uv run main.py list

# 即時預覽動畫，例如 just preview teapot
preview name:
    uv run main.py preview {{name}}

# 輸出到 out/<name>/
render name:
    uv run main.py render {{name}}

# 輸出 scenes/ 裡所有動畫
render-all:
    #!/usr/bin/env bash
    set -euo pipefail
    for f in scenes/[!_]*.py; do just render "$(basename "$f" .py)"; done

# OLED 模擬器：按住 D/→ 正播、A/← 逆播；--real 或按 R 看實際大小，--scale N 指定倍數（原始檔比輸出新時會先重新輸出）
sim name *args:
    just _fresh {{name}}
    uv run sim.py {{name}} {{args}}

# 原始檔比輸出新（或還沒輸出）時重新輸出
[private]
_fresh name:
    #!/usr/bin/env bash
    set -euo pipefail
    src="scenes/{{name}}.py" bin="out/{{name}}/frames.bin"
    if [ -f "$src" ] && { [ ! -f "$bin" ] || [ "$src" -nt "$bin" ]; }; then
        just render {{name}}
    fi

# 刪除某個動畫的輸出；不給名稱則刪除全部
clean name="":
    rm -rf out/{{name}}
