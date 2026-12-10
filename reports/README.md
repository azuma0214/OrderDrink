# reports/ 報告保存規則

每份報告都要在下表登記：branch／commit、資料集、命令、日期、總分。只放**實際執行**的結果，不手改數字。

| 檔案 | branch @ commit | 資料集 | 命令 | 日期 | 總分 |
|---|---|---|---|---|---|
| dev-direct-fakebot.json/html | feature/line-deploy-eval @ 75b7fc7（含未提交變更） | tools/phase2/dev（3 份） | `python -X utf8 tools/score.py --phase 2 --bot bot.py --cache replay --report reports/dev-direct-fakebot.json --html reports/dev-direct-fakebot.html` | 2026-12-10 | 0.6（假 bot，只驗證流程） |
| dev-webhook-fakebot.json/html | 同上 | 同上 | `python -X utf8 server.py --test --port 8001` 後 `python -X utf8 tools/score.py --phase 2 --mode webhook --cache replay --webhook-url http://localhost:8001/callback --report reports/dev-webhook-fakebot.json --html reports/dev-webhook-fakebot.html` | 2026-12-10 | 0.6（與 direct 一致） |

隱私：報告不得含真實訂單、人名、媒體檔。公開前先檢查 html。
