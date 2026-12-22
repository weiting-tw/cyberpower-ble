[English](README.md) | 繁體中文

# CyberPower UPS Bluetooth

給 **有藍牙（BLE）的 CyberPower UPS** 用的 Home Assistant 整合 —— 也就是
PowerPanel 手機 App 連得到的那些機種。它和 UPS 保持連線、每 5 秒讀一次狀態，
所以停電幾秒內就會反映出來；有 LED 燈條的機種還能控制燈。

[English](README.md)

> 本專案與 CyberPower Systems, Inc. 沒有任何關係，也未經其認可或贊助。
> 「CyberPower」與「PowerPanel」只用來說明適用的硬體與 App。

## 測試過的機種

| 型號 | 韌體 |
|---|---|
| GX150C2M | CR02602A4T14 |

其他廣播相同藍牙製造商 ID（`0x5043`）的 CyberPower UPS 也會被找到，但還沒有人
試過。

## 需求

- Home Assistant **2024.11** 以上，且已經設定好藍牙：內建藍牙、USB 藍牙棒，或
  **ESPHome 藍牙代理**，其中一個要在 UPS 的收訊範圍內。整合會透過收得到 UPS
  的那一個連線，代理不需要額外設定。
- **一次只能一個連線。** UPS 很可能只接受一個藍牙連線，而這個整合會一直連著。
  Home Assistant 連著的時候，PowerPanel App 就連不上。要用 App 時，先停用這個
  整合的項目（設定 → 裝置與服務 → CyberPower UPS Bluetooth → ⋮ → 停用），用完
  再啟用。

## 安裝

### 用 HACS 安裝

[![在你的 Home Assistant 開啟這個 HACS 儲存庫](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=weiting-tw&repository=cyberpower-ble&category=integration)

點上面的按鈕會直接在你自己的 Home Assistant 裡打開這個儲存庫，按 **Download**
之後重啟 HA 即可。

手動加的話：HACS → ⋮ →「自訂儲存庫」→ 貼上
`https://github.com/weiting-tw/cyberpower-ble`，類別選 **Integration** → 新增 →
Download → 重啟。

### 手動安裝

把 `custom_components/cyberpower_ble/` 複製到 `config/custom_components/`，
重啟 Home Assistant。

## 設定

Home Assistant 聽到 UPS 的藍牙廣播後會自動發現它，到「設定 → 裝置與服務」確認
即可。

[![在你的 Home Assistant 新增這個整合](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=cyberpower_ble)

或者：設定 → 裝置與服務 → 新增整合 → **CyberPower UPS Bluetooth**，從清單選
UPS。清單是空的話，確認藍牙轉接器或代理在收訊範圍內，而且 PowerPanel App 沒有
連著它。

## Entity

| Entity | 內容 |
|---|---|
| sensor：輸入電壓、輸出電壓 | V |
| sensor：輸入頻率、輸出頻率 | Hz（預設停用） |
| sensor：負載 | 額定功率的 % |
| sensor：輸出功率 | W，用負載 × UPS 回報的額定瓦數算出來；UPS 有回報額定值才會建立 |
| sensor：輸出電流 | A（預設停用） |
| sensor：電池電量 | % |
| sensor：電池電壓 | V（預設停用） |
| sensor：預估供電時間 | 靠電池還能撐的分鐘數 |
| binary sensor：市電 | 開 = 有市電（見「已知限制」） |
| binary sensor：電池電量低、過載、充電中 | UPS 自己的旗標 |
| binary sensor：UPS 輸出 | 開 = UPS 的插座有在供電 |
| light：LED 燈 | LED 燈條：開關、亮度、顏色、燈效（只有有 LED 的機種） |
| number：燈效速度 | 目前燈效的速度，0 到該燈效的最高段（只有有 LED 的機種） |

狀態每 5 秒讀一次。燈大約每 30 秒讀一次，從 Home Assistant 改完燈之後也會馬上
再讀一次。

## 安全性

UPS 也接受**關閉輸出**的指令（插在上面的設備會斷電），以及**修改 UPS 設定**的
指令。這個整合送不出這些指令：所有指令都要先通過 `protocol.py` 的白名單，白名單
只允許狀態與資訊的讀取、燈的讀取，以及三個 LED 指令（LED 開關、預覽燈光設定、
儲存或放棄預覽）。其他指令在送到藍牙之前就會丟出錯誤。

沒有任何 service 或 entity 能開關 UPS 的輸出或修改 UPS 設定，以後也不會有。
把 **light** 關掉只會關 LED 燈。

## 已知限制

- **「使用電池」旗標還沒確認過。** 「市電」讀的是一個狀態位元，它的意義來自
  PowerPanel App 的事件對照表，還沒有在真正停電時觀察到它變化。如果你遇到停電
  時看到它有（或沒有）反應，請開 issue 告訴我們。
- **顏色是所有 LED 一起設定。** 在 Home Assistant 選的顏色會套到每一顆 LED；
  在別處設定的逐顆顏色，這裡只會顯示第一顆的顏色。
- **亮度只有 80 段。** Home Assistant 的 1–255 對應到 UPS 的 1–80；HA 最低亮度
  仍是第 1 段，不會全暗。
- 在 Home Assistant 以外改的燈光，大約 30 秒內會反映出來。

## 另一種做法：MQTT 橋接（選用）

這個整合不需要 MQTT broker，也不用填 IP：它直接用 Home Assistant 自己的藍牙連
UPS。如果 Home Assistant 的藍牙收不到 UPS，[`bridge/`](bridge/) 有另一種做法：在
UPS 附近的機器跑一支獨立程式，經 MQTT 把 UPS 送進 Home Assistant。兩種擇一，
不要同時用。

## 協定

指令是 ASCII 文字加一個 CR，以不需回應的方式寫入 `0000ffe1` 特徵值；回覆以
notification 從同一個特徵值回來，開頭是 `#`。測試的機器不需要登入：讀取和燈光
寫入直接就能用，寫入成功會回 `#0`。

| 指令 | 用途 |
|---|---|
| `D` | 狀態：電壓、頻率、負載、電流、電池、預估供電時間、旗標 |
| `P2` / `P4` / `P9` | 額定值／型號、韌體、序號／功能位元表（有沒有 LED） |
| `L1` / `L7:0,0` | LED 開或關／目前的燈光設定 |
| `L4:0` / `L5:0,<模式>` | 亮度範圍與支援的模式／每個模式能調什麼 |
| `M1:0`、`M1:1` | LED 關／開 |
| `M2:…` | 預覽燈光設定（約 60 秒後自己還原） |
| `M3:1`、`M3:0` | 儲存／放棄預覽 |

用語見 [CONTEXT.md](CONTEXT.md)。

## 測試

測試都不會碰藍牙。

- 在 repo 根目錄跑 `pytest`：協定和連線處理的測試（需要 `pytest`、`bleak`）。
- `tests_ha/`：在測試用的 Home Assistant 裡用假的 UPS 跑整合。先裝 `pytest-homeassistant-custom-component`，再裝 `python tests_ha/bluetooth_requirements.py` 印出的套件，然後在 `tests_ha/` 裡跑 `pytest`。

## 授權

MIT
