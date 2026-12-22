[English](README.md) | 繁體中文

# 藍牙轉 MQTT 橋接

給這種情況用：Home Assistant 自己的藍牙收不到 UPS，但有另一台一直開著的機器收得到（Mac mini、Linux 主機、放在 UPS 旁邊的樹莓派）。橋接程式和 UPS 保持一條藍牙連線，再透過 MQTT discovery 把它交給 Home Assistant：感測器、二元感測器、燈和燈效速度，跟整合提供的一樣。

如果 Home Assistant 收得到 UPS（直接收，或透過 ESPHome 藍牙中繼），請改用整合。**兩者不要同時跑**：UPS 看起來一次只接受一條藍牙連線。

它直接匯入整合的 `protocol.py` 和 `device.py`，所以適用同一份指令白名單：橋接沒辦法開關 UPS 輸出，也改不了 UPS 的設定。

## 安裝

需要 Python 3.11 以上、可用的藍牙介面，以及 Home Assistant 用的 MQTT broker（例如 Mosquitto add-on），並替橋接開一組帳號。

```sh
mkdir -p ~/.local/share/cyberpower-bridge && cd ~/.local/share/cyberpower-bridge
cp /path/to/cyberpower-ble/bridge/cyberpower_mqtt_bridge.py .
cp /path/to/cyberpower-ble/custom_components/cyberpower_ble/{protocol,device}.py .
python3 -m venv .venv && .venv/bin/pip install bleak paho-mqtt
```

在只有自己讀得到的地方建立 `config.json`（`chmod 600`，裡面有 MQTT 密碼）：

```json
{"mqtt_host": "homeassistant.local", "mqtt_username": "cyberpower-bridge", "mqtt_password": "..."}
```

可選的欄位：`mqtt_port`（1883）、`name`（UPS 廣播的藍牙名稱，`GX150C2M`）、`address`（指定某一台 UPS；macOS 上這是 CoreBluetooth 的 UUID，不是 MAC）、`discovery_prefix`（`homeassistant`）、`status_interval`（5 秒）、`light_interval`（30 秒）。

先在前景跑一次確認：

```sh
.venv/bin/python cyberpower_mqtt_bridge.py --config /path/to/config.json --debug
```

### 在 macOS 上常駐

用 LaunchAgent（放在 `~/Library/LaunchAgents/`），以 `launchctl bootstrap gui/$(id -u) <plist>` 載入：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>local.cyberpower-bridge</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/YOU/.local/share/cyberpower-bridge/.venv/bin/python</string>
    <string>/Users/YOU/.local/share/cyberpower-bridge/cyberpower_mqtt_bridge.py</string>
    <string>--config</string><string>/Users/YOU/.config/cyberpower-bridge/config.json</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>/Users/YOU/.local/share/cyberpower-bridge/bridge.log</string>
  <key>StandardErrorPath</key><string>/Users/YOU/.local/share/cyberpower-bridge/bridge.log</string>
</dict>
</plist>
```

檔案不要放在 `~/Documents`、`~/Desktop`、`~/Downloads`，macOS 會限制背景程式存取這些資料夾。在 macOS 26 上，照這樣設定的 LaunchAgent 可以用藍牙；如果你的不行，去「系統設定 → 隱私權與安全性 → 藍牙」看看。

Linux 上用 systemd 服務跑同一個指令即可（使用者在 `bluetooth` 群組裡，BlueZ 就不需要額外權限）。

## MQTT 主題

| 主題 | 內容 |
|---|---|
| `cyberpower_ble/bridge/availability` | `online`／`offline`（遺囑訊息） |
| `cyberpower_ble/<id>/availability` | UPS 連線的 `online`／`offline` |
| `cyberpower_ble/<id>/status` | JSON 狀態，每 `status_interval` 一次 |
| `cyberpower_ble/<id>/light`、`/light/set` | JSON 燈光狀態和指令 |
| `cyberpower_ble/<id>/speed`、`/speed/set` | 燈效速度 |
| `homeassistant/device/cyberpower_ble_<id>/config` | Discovery（retained） |

`<id>` 是 UPS 序號的小寫。解除安裝後要從 Home Assistant 移除這個裝置，對 discovery 主題發一則空的 retained 訊息。
