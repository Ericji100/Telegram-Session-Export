# Telegram Chat Export Tool

將 Telegram 聊天記錄匯出為本地檔案的工具，輸出格式接近 Telegram Desktop 官方格式。

## 功能

- 支援私訊、群組、頻道匯出
- 支援文字、圖片、影片、檔案下載
- 輸出資料夾依聊天名稱分類
- 產生接近 Telegram Desktop 官方格式的 `result.json`
- 支援增量同步（只匯出新增訊息）
- 支援冷卻設定，降低連續請求 Telegram API 的頻率
- 每次執行產生 manifest、report、index、summary seed，供後續 AI 摘要與資料庫匯入使用

## 安裝步驟

### 1. 建立虛擬環境

```powershell
cd D:\code\tg_chat_export_tool
python -m venv .venv
```

### 2. 安裝依賴

```powershell
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 3. 複製設定檔

```powershell
copy config.example.yaml config.yaml
```

### 4. 編輯 config.yaml

填入您的 Telegram API 憑證（從 https://my.telegram.org/apps 取得）:

```yaml
telegram:
  api_id: YOUR_API_ID
  api_hash: YOUR_API_HASH
  session_name: my_session
```

## 查詢可用 Chat

第一次使用前，建議先執行 `list_chats.bat` 查看您帳號可用的聊天清單：

1. 雙擊 `list_chats.bat`
2. 第一次執行會要求輸入 Telegram 驗證碼（正常行為）
3. 完成後會列出所有聊天，依最近一次訊息時間由新到舊排序
4. 每列前方會顯示序號
5. 輸入序號後會自動加入 `config.yaml`

可一次輸入多個序號：

```text
1,3,5
```

直接按 Enter 會只查看清單，不修改 `config.yaml`。

程式會自動略過已存在的 chat，不會重複加入相同 `entity`。

## 指定要匯出的 Chat

在 `config.yaml` 的 `chats` 區塊加入要匯出的聊天：

```yaml
chats:
  - name: "david"
    entity: "@username_or_chat_id"
    category: "personal"
  - name: "test_group"
    entity: -1001234567890
    category: "groups"
  - name: "test_channel"
    entity: "@channel_username"
    category: "channels"
```

- `name`: 匯出資料夾的名稱（自訂）
- `entity`: 使用 `@username` 或 Chat ID
- `category`: `personal`、`groups` 或 `channels`

## 執行匯出

### 執行時選擇匯出範圍

執行 `run_export.bat` 後，會先出現選單：

```text
1. 全部訊息
2. 指定區間
```

選擇 `1` 會掃描該 chat 可取得的全部訊息，已存在於 `result.json` 的訊息會自動略過。

選擇 `2` 需要輸入日期區間：

```text
2026-05-13~2026-05-20
```

日期區間會依 Asia/Taipei 日期判斷，包含開始日 00:00 到結束日 23:59:59。
指定區間匯出不會更新 `state.json`。

### 自動執行（開機時）

請使用 `run_incremental.bat`。  
它會直接匯出尚未處理的新訊息，並在 CMD 顯示進度與保留 log。

### 手動互動匯出

執行 `run_export.bat`，執行完後會顯示 log 並停在 `pause`。  
適合手動匯出、測試或查看錯誤訊息。
執行過程會即時顯示進度，並同步寫入 `logs/run_export.log`。

進度內容包含：
- 已執行時間
- 進度百分比（若 Telegram 無法提供總數，會顯示 `N/A`）
- 已掃描訊息數
- 已略過既有訊息數
- 新增訊息數
- 已下載媒體數
- 目前處理的 message id
- 單一檔案下載百分比（每 5% 顯示一次）

### 自動增量匯出

執行 `run_incremental.bat` 會直接匯出尚未處理的新訊息，不會跳出選單。
執行時會在 CMD 顯示進度，並同步寫入 `logs\run_incremental.log`。
執行完會停在 `pause`，方便查看結果。

若要放入 Windows 啟動資料夾：

```text
shell:startup
```

請放 `run_incremental.bat` 的捷徑。
注意：目前版本執行完會停在視窗，適合你確認同步結果。

增量匯出依 `state.json` 的 `last_message_id` 判斷。

### 匯入 Telegram Desktop 官方匯出

如果某些群組歷史訊息量很大，建議先用 Telegram Desktop 官方程式匯出歷史資料，再讓本工具接手後續增量同步。

先確認 `config.yaml` 已有要匯入的 chat，例如：

```yaml
chats:
  - name: "Barry"
    entity: 957438043
    category: "personal"
```

執行 `import_official_export.bat` 後，程式會先為每個 chat 建立：

```text
output\{category}\{chat_name}\official_export\
```

請把 Telegram Desktop 官方匯出的資料放到該 chat 的 `official_export` 內。

支援完整匯出結構：

```text
output\personal\Barry\official_export\
  result.json
  photos\
  files\
  video_files\
  voice_messages\
  stickers\
```

也支援指定日期匯出結構：

```text
output\personal\Barry\official_export\
  ChatExport_2026-05-21\
    result.json
    photos\
    files\
    video_files\
    voice_messages\
    stickers\
```

可同時存在多個：

```text
official_export\
  result.json
  ChatExport_2026-05-20\result.json
  ChatExport_2026-05-21\result.json
```

執行：

```bat
import_official_export.bat
```

程式會：

- 掃描 `official_export\result.json`
- 掃描 `official_export\ChatExport_*\result.json`
- 依 message id 去重合併到本工具的 `result.json`
- 不搬動官方媒體檔
- 將媒體路徑改成可從 chat 根資料夾找到的位置
- 依最大 message id 更新 `state.json`
- 產生 `logs\official_import_report.json`

匯入完成後，日常同步請執行：

```bat
run_incremental.bat
```

它會依 `state.json` 只抓新訊息。

### 首次完整匯出

當 `config.yaml` 中 `full_export_on_first_run: true`（預設值）時：
- 第一次執行會完整匯出指定 chat 的所有歷史訊息
- 之後執行依 `state.json` 做增量同步，只抓取新訊息

當 `full_export_on_first_run: false` 時：
- 第一次執行只會匯出最近 `backfill_days` 天（例如 7 天）內的訊息
- 之後執行依 `state.json` 做增量同步

### 重新完整匯出

若要重新完整匯出某個 chat，需手動刪除該 chat 的 state 項目（`state.json` 中 `chat_{id}` 區塊），或刪除整個 `state.json`。  
`result.json` 不會自動刪除，請自行處理輸出資料。

### 增量同步

程式會自動維護 `state.json`，記錄每個 chat 最後處理的訊息 ID。
再次執行時只會匯出新增的訊息，不會重複下載。

### 重複訊息與檔案

- 訊息以 message id 去重。
- 已存在於 `result.json` 的 message id 會略過。
- 媒體檔案若路徑已存在，且 `overwrite_existing_media: false`，會略過下載。
- 不同 message id 即使內容相同，仍視為不同訊息。

### 支援的匯出內容

目前支援：
- 純文字訊息
- 圖片，輸出到 `photos/`
- 影片，輸出到 `video_files/`
- 一般檔案，輸出到 `files/`
- 語音，輸出到 `voice_messages/`
- 貼圖，輸出到 `stickers/`

### 設定不下載特定媒體

如果不想下載 `.apk`、`.zip`、超大檔案等媒體，可執行：

```bat
setup_media_filter.bat
```

程式會逐步詢問：

1. 是否啟用指定類型或大檔不下載。
2. 要略過哪些副檔名，例如 `.apk,.zip,.rar`。
3. 是否設定超過多少 MB 就不下載。
4. 是否設定 MIME type。

一般使用者建議先只設定副檔名和大小上限，MIME type 可先跳過。

設定會寫入 `config.yaml`：

```yaml
media_filter:
  skip_download:
    enabled: true
    extensions:
      - ".apk"
      - ".zip"
      - ".rar"
    mime_types: []
    max_file_size_mb: 300
```

符合規則的媒體不會下載，但訊息仍會寫入 `result.json`，並保留檔案資訊：

```json
{
  "file_name": "app-release.apk",
  "file_size": 351234567,
  "mime_type": "application/vnd.android.package-archive",
  "media_download_skipped": true,
  "media_download_skip_reason": "extension .apk is configured to skip"
}
```

MIME type 是檔案的內容類型標籤，例如：

- `.zip` 常見 MIME type：`application/zip`
- `.apk` 常見 MIME type：`application/vnd.android.package-archive`
- `.jpg` 常見 MIME type：`image/jpeg`
- `.mp4` 常見 MIME type：`video/mp4`

簡單理解：

- 副檔名看檔案名字。
- MIME type 看 Telegram 或系統標記的檔案類型。

### API 冷卻設定

可在 `config.yaml` 的 `sync` 區塊調整：

```yaml
sync:
  cooldown_every_messages: 100
  api_cooldown_seconds: 1
  chat_cooldown_seconds: 5
  chat_retry_count: 3
  chat_retry_seconds: 10
```

意思：
- 每掃描 100 則訊息，休息 1 秒。
- 每個 chat 之間休息 5 秒。
- 單一 chat 遇到暫時性錯誤時，最多嘗試 3 次。
- 每次重試前等待 10 秒。

### 連線中斷與自動重試

如果看到：

```text
Server closed the connection: 0 bytes read on a total of 8 expected bytes
```

通常是 Telegram 或網路中途關閉連線，不一定是 API 憑證錯誤。

程式會依 `sync.chat_retry_count` 和 `sync.chat_retry_seconds` 自動重試該 chat。
如果重試後仍失敗，會記錄錯誤並繼續下一個 chat，不會讓整個匯出流程中斷。

如果仍常發生，可把 chat 之間冷卻時間調高：

```yaml
sync:
  chat_cooldown_seconds: 10
```

### 後續給 AI 摘要與索引

每次執行後會自動產生：

- `output/_manifests/{run_id}.json`：本次新增的 message id、文字預覽、媒體路徑
- `output/_index/messages_index.json`：累積索引，依 chat + message id 去重
- `output/_summaries/{run_id}.md`：給 AI 摘要使用的新增內容種子
- `logs/export_reports/{run_id}.json`：本次執行報告
- `logs/failed_media/{run_id}.json`：媒體下載失敗清單

後續資料庫或 AI 摘要流程請優先讀 `output/_manifests/` 的最新檔案，不要每天重讀整個 `result.json`。

### 輸出位置

匯出結果會放在 `output/{category}/{chat_name}/` 目錄下：

```
output/
├── _manifests/
│   └── 20260521_190000.json
├── _index/
│   └── messages_index.json
├── _summaries/
│   └── 20260521_190000.md
├── personal/
│   └── david/
│       ├── result.json
│       ├── official_export/
│       ├── photos/
│       ├── video_files/
│       ├── files/
│       ├── voice_messages/
│       └── stickers/
├── groups/
│   └── test_group/
│       └── ...
└── channels/
    └── test_channel/
        └── ...
```

## 放入 Windows 啟動資料夾

1. 按 `Win + R`
2. 輸入 `shell:startup`
3. 將 `run_incremental.bat` 的捷徑放入此資料夾

這樣開機時會自動執行增量匯出，不需要手動選擇匯出範圍。

## 注意事項

### Session 檔案

`.session` 檔案包含登入資訊，**請勿上傳**到 Git 或公開場合。

### 驗證問題

第一次執行時會要求輸入 Telegram 驗證碼，若有設定 2FA 密碼也需要輸入。這是正常行為。

### Session 鎖定或 SQLite 錯誤

請不要同時執行多個匯出程式。  
若出現 `sqlite3.OperationalError: disk I/O error`，請先關閉所有正在執行的 `run_export*.bat`、`run_incremental.bat`、Python 視窗，再重新執行。  
若仍失敗，請先備份 `.session` 檔案，再處理殘留的 `.session-journal`。

### 官方 JSON 格式

`result.json` 盡力對齊 Telegram Desktop 官方格式，但該格式非公開標準，可能存在差異。

## 檔案說明

| 檔案 | 說明 |
|------|------|
| `sync_tg.py` | 主程式，負責匯出 |
| `list_chats.py` | 列出可用聊天 |
| `exporters/telegram_desktop_json.py` | JSON 格式化工具 |
| `config.example.yaml` | 設定範本 |
| `setup_media_filter.py` | 互動式設定媒體下載排除規則 |
| `setup_media_filter.bat` | 執行媒體下載排除設定 |
| `run_export.bat` | 互動式匯出用，會顯示進度並寫入 log |
| `run_incremental.bat` | 自動增量匯出用，會顯示進度並寫入 log |
| `import_official_export.py` | 匯入 Telegram Desktop 官方匯出 |
| `import_official_export.bat` | 執行官方匯出匯入流程 |
| `list_chats.bat` | 列出聊天 |
