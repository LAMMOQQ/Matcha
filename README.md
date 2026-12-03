# 丸久小山園（Marukyu Koyamaen）抹茶補貨 LINE 通知機器人

這是一套可部署在免費 **GitHub Actions** 上的自動化監控程式，會定時檢查 [丸久小山園英文官網抹茶目錄頁](https://www.marukyu-koyamaen.co.jp/english/shop/products/catalog/matcha)，當任何一款抹茶粉由缺貨變為可購買時，立即透過 [LINE Messaging API](https://developers.line.biz/en/services/messaging-api/) 推播通知到你的 LINE。

## 專案檔案說明

- `monitor.py`：主程式，使用 Playwright 載入網頁、解析所有抹茶品項庫存，並比對 `state.json` 避免重複推播。
- `state.json`：記錄上次掃描的各品項庫存狀態（僅在狀態從「缺貨 → 有貨」時推播）。
- `requirements.txt`：Python 相依套件清單。
- `.github/workflows/monitor.yml`：GitHub Actions 排程設定檔（預設每 10 分鐘執行一次）。

---

## 步驟一：申請 LINE Messaging API（免費）

> LINE Notify 已於 2025 年 3 月底終止服務，改用 LINE 官方帳號的 Messaging API。台灣輕用量方案為免費，每月提供 200 則主動推播額度，個人監控相當充裕。

1. 前往 [LINE Developers Console](https://developers.line.biz/console/) 並用你的 LINE 帳號登入。
2. 建立一個新的 **Provider**（名稱隨意，例如 `MatchaAlert`）。
3. 在該 Provider 下點選 **Create a Messaging API channel**，依序填入基本資料建立頻道。
4. 進入剛建立的頻道：
   - 在 **Basic settings** 頁籤最下方，複製你的 **Your user ID**（開頭為 `U` 的長字串）→ 這是 `LINE_USER_ID`。
   - 切換到 **Messaging API** 頁籤，掃描頁面的 QR Code 將這個官方帳號加為好友（一定要加好友才收得到推播）。
   - 在 **Messaging API** 頁籤最下方點選 **Issue** 產生 **Channel access token (long-lived)** → 這是 `LINE_CHANNEL_ACCESS_TOKEN`。

---

## 步驟二：上傳到免費的 GitHub Actions

1. 登入 [GitHub](https://github.com/)，點右上角 **+** → **New repository** 建立一個新儲存庫（例如 `matcha-monitor`）。
   - 選擇 **Public**（公開儲存庫使用標準 GitHub Actions 執行器免費，且不計入每月 2,000 分鐘私有額度；你的 LINE 金鑰會存在 Secrets 裡，不會公開曝光）。
2. 將解壓縮後的所有檔案（包含隱藏資料夾 `.github/workflows/monitor.yml`）上傳並推送到該儲存庫。
3. 在儲存庫頁面點選 **Settings** → 左側 **Secrets and variables** → **Actions** → 點 **New repository secret**，新增以下兩組金鑰：
   - Name: `LINE_CHANNEL_ACCESS_TOKEN`（貼上剛剛的 Channel access token）
   - Name: `LINE_USER_ID`（貼上剛剛的 Your user ID）
4. 在儲存庫頁面點選 **Settings** → 左側 **Actions** → **General** → 往下滑找到 **Workflow permissions**，勾選 **Read and write permissions** 後按 Save（讓程式可以自動更新 `state.json`）。

---

## 步驟三：手動測試 LINE 推播與掃描

1. 進入儲存庫上方的 **Actions** 頁籤，點選左側的 **Marukyu Koyamaen Matcha Monitor**。
2. 點選右側 **Run workflow**：
   - 第一次建議在 `test_line` 欄位輸入 `true` 執行一次，確認手機 LINE 有收到測試訊息。
   - 測試成功後，再按一次 **Run workflow**（`test_line` 維持 `false`），檢查執行紀錄是否成功抓到商品清單。

---

## 步驟四：調整掃描頻率

打開 `.github/workflows/monitor.yml` 修改 `cron` 設定即可：

- **每 10 分鐘一次（預設）**：`*/10 * * * *`
- **只在日本營業時間每 10 分鐘一次**（週一至週五 台灣時間 08:00～17:59）：`*/10 0-9 * * 1-5`
- **每 5 分鐘一次**（GitHub Actions 支援的最短排程間隔）：`*/5 * * * *`

## 注意事項

- 丸久小山園官網啟用了 Cloudflare 防護，雲端機房 IP 偶爾可能會被驗證頁攔截；程式遇到驗證頁時會自動略過並等待下一次排程，不會造成報錯洗版。
- 請保持溫和的存取頻率，勿將程式用於高頻率壓測或自動搶購下單。
