# HPE Storage 規格查詢 LINE Bot

給同事用的 LINE 官方帳號機器人。問 HPE storage 問題，依官方文件知識庫回答，附來源；查不到就說查不到。

目前知識庫：HPE Alletra Storage MP X10000 + Data Intelligence Node，17 條，QuickSpecs ver. 12（2026-10-05）。
之後擴充其他 HPE storage 產品，只要往 `knowledge_base.json` 加條目即可。
注意：問到知識庫以外的產品（B10000 規格、Alletra 9000/6000/5000、StoreOnce、Primera、競品等），機器人會回查不到，不會拿 X10000 的答案硬套；B10000 只回答與 X10000 的定位差別。

## 你要做的事（開帳號，約 10 分鐘）

### 1. 開 LINE 官方帳號
- 到 LINE Official Account Manager（manager.line.biz）用你的 LINE 帳號登入，建立官方帳號
- 名稱建議：HPE Storage 小幫手（不要用 HPE 官方名義，避免誤會；這是內部工具）

### 2. 啟用 Messaging API
- 在官方帳號後台「設定 → Messaging API」啟用，系統會建立 Channel
- 到 LINE Developers Console（developers.line.biz/console）找到這個 Channel
- 記下兩個值：**Channel secret** 和 **Channel access token**（在 Messaging API 分頁按 Issue 發行）
- 這兩個值不要貼在聊天室、不要寫進程式、不要上傳 GitHub

### 3. 關閉預設自動回覆
- 官方帳號後台「回應設定」：關閉「自動回應訊息」和「加入好友的歡迎訊息」，開啟 Webhook
- 不關的話，LINE 預設回覆會跟機器人搶著回

## 部署到 Railway

1. GitHub 開 private repo，上傳這個資料夾的檔案（app.py、knowledge_base.json、requirements.txt、Procfile、railway.json、runtime.txt），不要上傳任何 token
2. railway.app 用 GitHub 登入，New Project → Deploy from GitHub repo
3. 在 Railway 專案 Variables 設定：
   - `LINE_CHANNEL_SECRET` = 你的 Channel secret
   - `LINE_CHANNEL_ACCESS_TOKEN` = 你的 access token
4. 部署完成後 Railway 會給一個網址，例如 `https://xxxx.up.railway.app`
5. 回 LINE Developers Console，在 Channel 的 Messaging API 分頁填 Webhook URL：
   `https://xxxx.up.railway.app/webhook`
   按 Verify，成功後把「Use webhook」打開

## 測試
- 用手機加官方帳號好友，會收到歡迎訊息
- 傳「X10000 最多可以擴到多大？」應該回容量數字加來源
- 傳「幫助」看主題列表
- 傳「今天天氣如何」應該回查不到，不硬猜

## 費用
- LINE：同事問、機器人用 reply 回覆，不計入訊息額度；輕用量方案月費 0 元。不要用推播功能就不會產生 LINE 費用
- Railway：依用量計費，小流量每月約幾美元，免費額度可能夠用，以 Railway 當下方案為準

## 注意
- 回答只來自知識庫，價格與相容性以 HPE 正式報價 / SPOCK 為準
- 知識庫更新後，更新 GitHub repo 的 knowledge_base.json，Railway 會自動重新部署
- Channel secret / access token 外洩等於別人能代表官方帳號發言，外洩就去 Developers Console 重新發行
