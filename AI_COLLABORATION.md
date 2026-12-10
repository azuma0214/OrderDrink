# AI 協作紀錄：菜單、語音與照片 adapter

日期：2026-12-10  
分支：`feature/menu-media`  
相關提交：`23dde41`、`eafca1b`、`b629483`、`5bd4553`、`554496e`

依 Phase 2 指南記錄 AI 協作過程。模型尚未安裝，以下不宣稱已有真實語音或 OCR 辨識成績。

| 步驟 | 我對 AI 說了什麼（摘要） | AI 哪裡寫錯或寫多了 | 我怎麼發現的 |
|---|---|---|---|
| 菜單比對 | 依權威 `menu.json` 做精確名稱／別名、正規化、錯字候選與 `resolve()`。 | 初版測試把「奶茶」當成模糊詞，預期候選是珍珠奶茶；但它其實是菜單正式品名。 | 菜單測試失敗後查 `menu.json`，確認「奶茶」應精確解析到 `MK06`，修正 fixture；模糊候選只提供建議，不自動定品項。 |
| ports 與媒體 adapter | 加入 ASR、OCR、照片草稿型別，避免 import 時載入大型模型，並把媒體文字送到共用流程。 | 初版直接重寫部分既有型別說明，刪掉原文件中的操作規則；檢閱 diff 後改為保留原文件、只增補欄位與 port。 | 跑菜單、媒體、路由測試；確認低信心語音及媒體辨識錯誤不會送進文字 callback。 |
| 媒體評估器 | 用課程 `goldNN.json` 的 `media_text` 比較音檔與圖片，輸出 CER、信心、錯誤和延遲。 | 初版把空白辨識結果算成 CER 1.0，造成「平均 CER 1.000」的誤導。 | 使用者實跑後看到所有項目都是 `ModuleNotFoundError`，但仍出現 CER 1.0；修正為失敗／空白輸出不計 CER，並加回歸測試。 |
| pytest 收集 | 修正預設全 repo pytest 收集時，`team-kit/tests` 範本和正式 `tests` 同名造成的收集錯誤。 | 一度嘗試修改範本的 ROOT 路徑；發現該範本是供複製到 repo 根目錄，修改後反而不適用，因此還原範本。 | 改用 `pytest.ini` 將預設收集範圍限定在正式 `tests/`；`py -m pytest -q` 全部 32 項通過。 |

## 驗證與尚待完成

- 本分支 adapter／路由／評估測試：28 項通過；加入 `pytest.ini` 後完整 `py -m pytest -q`：32 項通過。
- Phase 2 契約檢查通過；目前核心仍是 stub，因此不代表訂單流程已整合完成。
- 評估器讀取了 6 筆課程媒體，但目前環境沒有 Whisper、Tesseract，故沒有真實辨識結果，也尚未校準模型信心或 embedding 門檻。
- 照片 OCR 文字已能走共用 callback；多人物、多杯的實際草稿解析仍待共用 NLU／核心接入後驗證。

## Follow-up after dev core became available (2026-12-10)

The remote `dev` branch gained `core.logic` and the NLU adapter after the earlier placeholder status was written. I merged `origin/dev` into `feature/menu-media`, resolved `bot.py` and `ports.py`, and connected ASR/OCR text to the actual `NLUPort` → `apply_operation()` path. Added mocked integration tests verify audio-to-one-order and image-to-multiple-orders. Full suite now reports 48 passed and 4 subtests passed; Phase 2 contract check passes. Real Whisper/Tesseract execution is still pending because these optional packages are not installed in this local Python environment.

## Follow-up: model evaluation setup (2026-12-10)

Prepared `media/evaluate_media_colab.ipynb` for a T4 run comparing Whisper `tiny` and `small` against the six course media labels. Added provisional confidence-cutoff calculation for audio and image rows, using zero-CER acceptance with zero false accepts, and Tesseract mean word confidence. Updated Whisper to use fp16 only on CUDA. Unit tests cover these behaviors with fake models. The notebook has not been executed; no real model scores or thresholds are claimed.


## Follow-up: user-provided Colab reports (2026-12-10)

Reviewed `media-tiny.json` and `media-small.json`. Whisper small audio mean CER was 0.0421 vs tiny 0.1654; all five audio rows completed. The only image had Tesseract CER 0.60 and confidence 0.5964. Added a redacted aggregate report, set provisional route cutoffs (audio 0.7584 for CER <= 0.10, image 0.65), and added server-startup ASR warmup because cold load measured about 11 seconds. These cutoffs reflect only five audio clips and one image; they are not general calibration.
