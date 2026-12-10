# Colab T4 本機 NLU adapter

`adapters/nlu_local.py` 使用 Hugging Face Transformers 載入本機指令模型，輸出仍使用共用的 `Operation` 格式。預設模型為 `Qwen/Qwen2.5-1.5B-Instruct`，可用環境變數 `ORDER_BOT_LOCAL_MODEL` 更換。

## 在 Colab 執行

1. 在 Colab 選單的「執行階段 → 變更執行階段類型」選 GPU（T4）。
2. 從 repo 根目錄安裝專用依賴：

   ```bash
   pip install -r requirements-local.txt
   ```

   Colab GPU 執行階段通常已附 PyTorch；adapter 會在首次解析時檢查 CUDA。若套件安裝後 CUDA/PyTorch 不相容，先重新啟動執行階段，再確認 `nvidia-smi` 和 `python -c "import torch; print(torch.cuda.is_available())"`。

3. 在應用程式接線處改用 `LocalNLU`：

   ```python
   from adapters.nlu_local import LocalNLU

   nlu = LocalNLU()
   operations = nlu.parse_message(text, context, menu_candidates)
   ```

模型只會在第一次有效呼叫時下載、載入並留在 GPU 記憶體。`requirements-local.txt` 不屬於 CI 或一般筆電安裝清單；CI replay 可使用已錄製的回覆，不必載入模型。

## 快取與評測

此 adapter 使用 `contract.llm_cache.cached`。先以 `ORDER_BOT_LLM_CACHE=record`（或評測工具提供的 `--cache record`）記錄模型回覆，再用 `--cache replay` 重播；改模型名稱、提示詞或輸入 context 會產生新的快取鍵。

`LocalNLU` 會先套用 Gemini adapter 共用的 Operation 驗證器，擋下未知欄位、菜單外的 `item_id`、錯誤尺寸和無效數量。模型輸出無效時回傳 `[]`，由核心處理追問與狀態更新。
