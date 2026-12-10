# 第 2 階段架構（討論草稿）

> 本文件依第 0 週架構提案整理，供全組確認。確認後再視為共用設計；外部 `contract/` 契約保持原樣。

## 1. 模組圖

```mermaid
flowchart LR
  line[LINE webhook / server.py] --> bot[bot.py：契約接線]
  score[score.py replay] --> bot
  bot --> core[core：訂單規則與 state]
  core --> nluport[NLU port]
  nluport --> cloud[雲端 NLU adapter]
  nluport --> local[自架 NLU adapter]
  core --> menu[菜單候選 / 比對 port]
  core --> asr[語音轉文字 port]
  core --> ocr[照片文字辨識 port]
  bot --> reply[contract.Reply]
  bot --> table[contract.OrderLine]
```

核心不依賴 LINE SDK 或特定模型套件。`bot.py` 負責把外部 `Event`、`Reply`、`OrderLine` 契約接到內部核心。

## 2. 誰負責哪個模組

| 模組 | 檔案 | 負責人 | 備援 |
|---|---|---|---|
| 核心、狀態與整合 | `core/`、`bot.py` | 核心＋整合 | 全組協作 |
| NLU（雲端、自架） | `adapters/nlu_*.py` | NLU＋自架 | 待全組填寫 |
| 菜單、語音、照片 | `adapters/` | 菜單＋語音＋照片 | 待全組填寫 |
| LINE 接頭與評估 | `server.py`、`reports/` | LINE＋評估 | 待全組填寫 |

## 3. 一則訊息走過哪些地方

以「Ben：珍奶」為例：

1. LINE 接頭或 score.py 將訊息轉成 `contract.Event`，呼叫 `bot.handle(event, state)`。
2. `bot.py` 對重複 `event.id` 去重；語音／照片先透過對應 port 轉成文字，貼圖不產生訂單操作。
3. 核心建立 `ParseContext` 和菜單候選，呼叫 NLU `parse_message(text, context, menu_candidates)`。
4. NLU 回傳 `Operation` 提案。核心驗證操作、菜單 ID、欄位、權限及結單狀態，再更新 `OrderState`；不合法或無權限的操作不改表。
5. 若飲料資料缺漏，核心產生 `kind="clarify"` 的 `Reply`；資料完整則產生確認回覆。收到 `/結單` 時產生 `kind="summary"`。
6. `export_table(state)` 將有效訂單轉成 `contract.OrderLine`；取消列不輸出，未補齊列輸出 `status="待確認"`，未知欄位及未知價格為 `None`。

   **待全組確認的邊界情況：**外部 `OrderLine.item_id` 必須是字串，但內部 `Order.item_id` 可為 `None`。依 `phase2-guide.md`，品項無法對到菜單時不新增該列，只回追問；因此不會把未知品項輸出到外部表格。

## 4. 介面與內部資料

模組函式簽名與例子以 `ports.py` 為準。NLU adapter 共用 `NLUPort.parse_message(text, context, menu_candidates) -> list[Operation]`；雲端、自架與假 adapter 使用同一份測試。

內部型別位於 `core/types.py`：

- `OrderState`：一個群組／事件紀錄的訂單、已處理事件 ID、結單狀態與訂單流水號。
- `Order`：訂單識別碼、飲料主人、代點者、品項查詢與 ID、規格、數量、總價、狀態及來源事件 ID。
- `Operation`：NLU 提出的 `add`、`copy`、`update`、`cancel` 動作；核心負責驗證與套用。
- `ParseContext`、`MenuCandidate`：傳給 NLU 的最小訂單摘要與允許選擇的菜單候選。

更新操作的 `fields` 僅包含要修改的鍵；未出現的鍵保持原值。若鍵存在且值為 `None`，代表明確清除此欄位。新增操作中的未知欄位可為 `None`，不得猜測。

`copy` 的 `source_person` 若對應多筆訂單，NLU 應依 `ParseContext` 指定 `target` 訂單 ID；單靠人名無法唯一決定時回傳空操作，讓核心追問。修改與取消也使用 `target`（`latest` 或 `order_id`），核心仍須檢查呼叫者權限。

## 5. 設定和金鑰

設定從環境變數或本機 `.env` 讀取；`.env` 不提交，`.env.example` 只列變數名稱。模型金鑰及 LINE 金鑰名稱依 `team-guide.md`、`contract/webhook.md` 和實際 adapter 設定補齊。Colab 使用 Secrets，不把金鑰寫入程式或 notebook。

## 6. 部署

第 0 週先在本機以假 adapter 和 `score.py` 驗證；LINE webhook 由 LINE＋評估負責人按 `team-kit/server-guide.md` 接通。最終部署位置、測試時段與啟動負責人待全組確認，預設參考 Colab T4＋Cloudflare tunnel。

