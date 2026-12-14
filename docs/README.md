# docs 資料夾

把 HPE 文件丟進這個資料夾，機器人啟動時會自己讀、切段建索引。
支援格式：PDF、Word (.docx)、txt、md。
有人問問題時，先查 knowledge_base.json，找不到就搜尋這裡的文件，
回覆最相關的段落並標明出處檔案。

更新方式：上傳新文件到 GitHub 的 docs/ 資料夾，Commit 後 Railway
會自動重新部署，約一分鐘後生效。舊文件直接覆蓋同名檔案即可。
