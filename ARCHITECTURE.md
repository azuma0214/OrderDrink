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
4. NLU 回傳 `Operation` 提案。核心以實際 `Event.user` 驗證權限、菜單 ID、欄位及結單狀態，再更新 `OrderState`；不合法或無權限的操作不改表。修改／取消只有訂單所屬者 `person` 或原代點者 `created_by` 可以執行。取消保留內部紀錄並設為 `cancelled`。
5. 明確的新點若缺大小、甜度或冰塊，核心建立待確認訂單並以 `kind="clarify"` 一次詢問缺項；回答後由核心更新同一筆待確認訂單。非點單、JSON 格式錯誤或無法辨識操作時，NLU 回傳 `[]`，不新增訂單。收到 `/結單` 時產生 `kind="summary"`。
6. `export_table(state)` 將有效訂單轉成 `contract.OrderLine`；取消列不輸出，未補齊列輸出 `status="待確認"`，未知欄位及未知價格為 `None`。

   **待全組確認的邊界情況：**外部 `OrderLine.item_id` 必須是字串，但內部 `Order.item_id` 可為 `None`。依 `phase2-guide.md`，品項無法對到菜單時不新增該列，只回追問；因此不會把未知品項輸出到外部表格。

## 4. 介面與內部資料

模組函式簽名與例子以 `ports.py` 為準。NLU adapter 共用 `NLUPort.parse_message(text, context, menu_candidates) -> list[Operation]`；雲端、自架與假 adapter 使用同一份測試。

目前已有 Gemini adapter：`adapters/nlu_gemini.py`，透過 `build_adapter()` 實作同一個 port。預設仍使用 `FakeNLU`；設定環境變數 `NLU=gemini` 可選用 Gemini。Gemini 金鑰由 `.env` 的 `GEMINI_API_KEY` 讀取，模型呼叫經 `contract.llm_cache.cached(...)`，CI 可用 replay。實際 Gemini API 呼叫預設至少間隔 4 秒；可用 `GEMINI_MIN_INTERVAL_SECONDS` 調整，快取命中不會等待。

內部型別位於 `core/types.py`：

- `OrderState`：一個群組／事件紀錄的訂單、已處理事件 ID、結單狀態與訂單流水號。
- `Order`：訂單識別碼、飲料主人、代點者、品項查詢與 ID、規格、數量、總價、狀態及來源事件 ID。
- `Operation`：NLU 提出的 `add`、`copy`、`update`、`cancel` 動作；核心負責驗證與套用。
- `ParseContext`、`MenuCandidate`：傳給 NLU 的訊息作者、最小訂單摘要與允許選擇的菜單候選。

更新操作的 `fields` 僅包含要修改的鍵；未出現的鍵保持原值。若鍵存在且值為 `None`，代表明確清除此欄位。新增操作中的未知欄位可為 `None`，不得猜測。

修改與取消目標 `target` 使用 `"latest"` 或明確的 `order_id`。`+1` 指向當時最近點的訂單；「跟某人一樣」只在來源唯一時指定該訂單 ID。若「跟某人一樣」有多筆來源，或「改我的」無法決定目標，NLU 回傳意圖明確但 `target=None` 的操作，由核心追問且不改表。`copy` 可用 `source_person` 表示來源人，但核心仍需確認唯一目標。所有修改／取消都要由核心用實際 `Event.user` 檢查該使用者是否為訂單的 `person` 或 `created_by`。

`update.fields` 只包含使用者明確提及的欄位；省略代表維持原值，欄位存在且值為 `None` 才代表清除。NLU 不得把未提及欄位放進 `fields`。

**目前實作範圍：**假 NLU 預設回傳 `[]`；核心已套用 `add`、`copy`、`update`、`cancel`，檢查菜單與欄位、權限、複製獨立性、待確認訂單及價格。`/結單` 會鎖定 state 並產生確定性摘要。LINE server、雲端 NLU 的實際模型呼叫、菜單模糊比對、ASR 與照片辨識仍需各負責模組完成和整合驗收。

## 5. 設定和金鑰

設定從環境變數或本機 `.env` 讀取；`.env` 不提交，`.env.example` 只列變數名稱。模型金鑰及 LINE 金鑰名稱依 `team-guide.md`、`contract/webhook.md` 和實際 adapter 設定補齊。Colab 使用 Secrets，不把金鑰寫入程式或 notebook。

## 6. 部署

第 0 週先在本機以假 adapter 和 `score.py` 驗證；LINE webhook 由 LINE＋評估負責人按 `team-kit/server-guide.md` 接通。最終部署位置、測試時段與啟動負責人待全組確認，預設參考 Colab T4＋Cloudflare tunnel。

