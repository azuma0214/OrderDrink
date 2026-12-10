# Colab + tunnel 部署手冊與 LINE 展示清單

啟動器：[colab_launcher.ipynb](../colab_launcher.ipynb)（只負責開機，已把 REPO 設為 `azuma0214/OrderDrink`）。

## 設定
| 項目 | 值 |
|---|---|
| REPO | `azuma0214/OrderDrink` |
| BRANCH | 平常 `dev`；交件後展示改 `main` |
| MODEL_KEYS | `["GEMINI_API_KEY"]`（第 2 位的 adapter 若讀別的環境變數名，就改這裡） |
| Colab Secrets 名稱 | `GITHUB_TOKEN`、`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`、`GEMINI_API_KEY` |
| PORT | 8000 |
Tunnel 網址與 token 一律不寫進程式或筆記本；第 6 格每次自動 `PUT /v2/bot/channel/webhook/endpoint`。

## 啟動步驟
1. 群組先公告測試時段。
2. Colab：執行階段 → T4 GPU；確認 Secrets 已放好並開啟「筆記本存取權」。
3. 由上而下執行第 1~6 格（Secrets → clone → server → tunnel → 設 webhook 並 test）。
4. 瀏覽 `<公開網址>/health`，應得 `{"ok": true, "contract": "1.0"}`。

## 現場展示清單
- [ ] LINE Developers：Use webhook 開啟；Auto-reply messages 關閉；Greeting 視需要
- [ ] Bot 已加入展示群組（「Allow bot to join group chats」已開）
- [ ] 第 6 格 webhook test 回 success
- [ ] 傳文字 → 10 秒內有回覆；傳語音／照片 → 有回覆
- [ ] `/結單` → summary；`/table?group=<id>` 有 JSON list
- [ ] 兩個群組各傳訊息，確認不互相污染
- [ ] 日誌（server.log）無 token、無訊息全文

## 結束步驟
1. 執行第 10 格（或 6b 格）關閉 server 與 tunnel。
2. 回 LINE 後台確認 webhook 狀態；需要時把 endpoint 清掉或改回固定網址。
3. 第 9 格把 reports/ push 到 reports-* branch；不要上傳含個資的檔案。
4. 若 token 曾進 Git：立即到 LINE／Google 後台撤銷並重發。
