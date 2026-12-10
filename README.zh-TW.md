# oled-anim

[English](README.md) | **繁體中文**

用 Pygame 做 128×64 單色 OLED 動畫：在電腦上逐格算出畫面，輸出成微控制器逐格播放用的資料。
播放是使用者自己按鍵前進 / 倒退，所以每支動畫都能倒放（倒放就是時間倒流）。

- 顯示器：任何 128×64 單色螢幕都可以（資料格式見[輸出](#輸出)）
- 畫面：30 fps，只有純黑與純白
- 風格：程式產生的 3D 模型，畫成白色線稿（不做光影）

## 分工

- **劇本**：你寫，在每支動畫 `scenes/<名稱>.py` 最上面的說明文字裡。
- **動畫程式**：Claude 依劇本寫。程式裡的時間全部從劇本讀出來，只改時間不需要改程式。
- **播放韌體**：你處理；這個專案只負責輸出畫面資料。

劇本怎麼寫、改了之後怎麼交接，見 **[劇本與程式的協作規範](docs/script-workflow.md)**。

## 安裝

需要 [uv](https://docs.astral.sh/uv/) 與 [just](https://github.com/casey/just)。

```bash
just setup   # uv sync：安裝 pygame-ce、numpy
```

## 常用指令

| 指令 | 用途 |
|---|---|
| `just list` | 列出所有動畫與輸出狀態 |
| `just sim <名稱>` | 在模擬器播放；動畫檔比輸出新時會先自動重新輸出 |
| `just sim <名稱> --real` | 以 1.3 吋 OLED 的實際大小顯示（播放中按 R 也能切換） |
| `just sim <名稱> --scale N` | 指定放大倍數 |
| `just render <名稱>` | 只輸出到 `out/<名稱>/` |
| `just render-all` | 輸出所有動畫 |
| `just preview <名稱>` | 不輸出，直接即時預覽 |
| `just clean [名稱]` | 刪除某支（或全部）輸出 |
| `uv run python .claude/skills/monochrome-pixel-pygame/scripts/check_scene.py <名稱> [--tags a,b]` | 檢查規則（只有黑白、可倒放、不會長時間靜止、線條間距），並產生對照圖 `out/.check/<名稱>.png`；`--tags` 只看劇本中指定的段落 |

### 模擬器操作

| 按鍵 | 動作 |
|---|---|
| 按住 D 或 → | 正播 |
| 按住 A 或 ← | 逆播 |
| 放開 | 暫停 |
| （循環） | 頭尾相接：一開始就能逆播（從最後一格開始），順播到底回到第 0 格 |
| R | 切換放大 / 實際大小 |
| Home / End | 跳到開頭 / 結尾 |
| Esc | 離開 |

實際大小模式會依視窗所在螢幕的 DPI 換算；畫面下方有 50 mm 校正尺，不準時加 `--dpi <數值>`。

## 新增一支動畫

建立 `scenes/<名稱>.py`，只寫說明文字（劇本）就好，其他交給 Claude。格式見[協作規範](docs/script-workflow.md)。

## 檔案結構

| 路徑 | 內容 |
|---|---|
| `scenes/<名稱>.py` | 一支動畫：最上面是劇本，下面是畫面程式 `draw(canvas, t)` |
| `lib/line3d.py` | 線稿 3D：模型產生、鏡頭、深度、找線條、畫到畫面上 |
| `lib/script.py` | 讀劇本時間軸 |
| `lib/motion.py` | scene 共用的緩動與內插：`ease`、`phase`、`lerp` |
| `lib/oled.py` | OLED 規格：128×64、每格 1024 bytes |
| `lib/project.py` | 找專案根目錄（單獨使用或當 submodule） |
| `main.py` | 預覽 / 輸出 |
| `sim.py` | OLED 模擬器 |
| `assets/fonts/cubic11.ttf` | 俐方體 11 號（繁體點陣字，所有畫面上的字都用它；用 12 的大小；SIL OFL 授權，見 `cubic11-LICENSE.txt`） |
| `docs/` | 文件 |
| `out/<名稱>/` | 輸出（見下方） |
| `.claude/skills/monochrome-pixel-pygame/` | 給 Claude 的做法說明與檢查工具 |

## 當成 submodule 用在自己的專案

想把自己的動畫放在另一個（例如私人的）repo，用 git submodule 引入 oled-anim：

```bash
git submodule add <oled-anim 的網址> oled-anim
mkdir scenes && touch scenes/__init__.py
uv run oled-anim/main.py render <名稱>   # 在自己專案的根目錄執行
```

工具會從目前資料夾往上找第一個有 `scenes/` 的資料夾當專案根目錄（也可用環境變數 `OLED_ANIM_PROJECT` 指定），
讀那裡的 `scenes/`、輸出到那裡的 `out/`；`lib/` 與 `assets/` 一律來自 oled-anim。
scene 裡要用字型時，用 `from lib.project import ASSETS` 取得 oled-anim 的 `assets/`。
`uv run oled-anim/main.py` 會用 oled-anim 自己的 `pyproject.toml` 建立環境（`oled-anim/.venv`），外層專案不需要另外裝 pygame-ce、numpy。

## 輸出

`just render <名稱>` 會產生 `out/<名稱>/`：

| 檔案 | 用途 |
|---|---|
| `frames.h` | 給韌體用的 C 陣列 |
| `frames.bin` | 同樣的資料（二進位），給模擬器讀 |
| `meta.json` | 格數、fps 等資訊 |

每格 1024 bytes，page 格式：8 個 page × 128 bytes，每個 byte 是垂直 8 個像素，bit0 在最上面。
這就是 SSD1306、SH1106、SSD1309 等常見 128×64 控制晶片的顯示記憶體排法，一格可以直接整塊送到螢幕。
如果用的是逐列畫點陣圖的程式庫（例如 Adafruit GFX 的 `drawBitmap`），要先轉換格式。
SH1106 內部是 132 欄，送資料時要偏移 2 欄（多數驅動程式庫會處理）。
