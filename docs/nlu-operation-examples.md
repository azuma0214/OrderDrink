# NLU Operation JSON 範例

以下範例依 `core/types.py` 的 `Operation` 欄位和 `ports.py` 的 NLU 規則撰寫，供 adapter prompt 與測試使用。NLU 只提議操作；權限、菜單驗證、價格、state 更新和追問由核心負責。

## 新增完整訂單

輸入：「我要一杯四季春青茶，大杯半糖少冰」

```json
{
  "operations": [
    {
      "type": "add",
      "person": null,
      "item_query": "四季春青茶",
      "item_id": "TE03",
      "size": "L",
      "sugar": "半糖",
      "ice": "少冰",
      "qty": 1
    }
  ]
}
```

## 新增但欄位不足

輸入：「我要珍奶」

```json
{
  "operations": [
    {
      "type": "add",
      "person": null,
      "item_query": "珍奶",
      "item_id": "CH02",
      "size": null,
      "sugar": null,
      "ice": null,
      "qty": 1
    }
  ]
}
```

核心建立待確認訂單並詢問缺少的大小、甜度和冰塊。NLU 不自行補值。

## 複製訂單

輸入：「+1」；context 能識別最近一筆可複製訂單。

```json
{
  "operations": [
    {
      "type": "copy",
      "person": null,
      "source_person": null,
      "target": "latest",
      "qty": 1
    }
  ]
}
```

若輸入「跟 Amy 一樣」，但 context 中 Amy 有多筆訂單，保留明確意圖並要求核心追問，不猜來源：

```json
{
  "operations": [
    {
      "type": "copy",
      "person": null,
      "source_person": "Amy",
      "target": null,
      "qty": 1
    }
  ]
}
```

## 修改訂單

輸入：「我那杯改成大杯」；有唯一目標時：

```json
{
  "operations": [
    {
      "type": "update",
      "person": null,
      "target": "order-001",
      "fields": {
        "size": "L"
      }
    }
  ]
}
```

`fields` 未列出的甜度、冰塊等維持原值。若使用者明確說「甜度改成無糖」，才輸出 `{"sugar":"無糖"}`；只有使用者明確要求清除該欄時才輸出 `{"sugar":null}`。意圖明確但無法判斷是哪一杯時，`target` 設為 `null`，由核心追問。

## 取消訂單

輸入：「我剛剛那杯取消」；目標唯一時：

```json
{
  "operations": [
    {
      "type": "cancel",
      "person": null,
      "target": "order-001"
    }
  ]
}
```

若有多杯都可能是「剛剛那杯」，輸出明確的 `cancel` 意圖並設 `target` 為 `null`，核心追問；不可自行挑一杯。核心依實際 `Event.user` 檢查訂單所屬者或原代點者權限。

## 非點單、無法解析

閒聊、單純詢問、格式錯誤或無法辨認操作時回傳：

```json
{"operations": []}
```
