# 合併 Before / Update / After SQL

把各資料夾裡 `NNN-表名-Before.sql`、`NNN-表名-Update.sql`、`NNN-表名-After.sql` 依類型合併成三個檔：

```
<根目錄>/_merged/ALL-Before.sql
<根目錄>/_merged/ALL-Update.sql
<根目錄>/_merged/ALL-After.sql
```

## 用法

```bash
python merge_sql.py D:\work\release_20261207
python merge_sql.py D:\work\release_20261207 -o D:\out --out-encoding cp950
```

Windows 也可以把根目錄拖到 `merge_sql.bat` 上。只用 Python 標準函式庫，不用安裝套件。

## 規則

- 遞迴掃描所有子資料夾，檔名大小寫不拘；表名可以含 `-`。
- 排序：資料夾名稱（自然排序，F2 在 F10 前）→ 編號（數字）→ 表名。
- 每段 SQL 前加註解：

  ```sql
  -- ======================================================================
  -- Folder : Ticket123
  -- File   : 001-orders-Update.sql
  -- ======================================================================
  UPDATE orders SET status = 'X' WHERE id = 1;
  DELETE FROM orders WHERE id = 2;
  -- End of : Ticket123/001-orders-Update.sql
  ```

- 原始 SQL 內容不改；只把換行統一成 CRLF。
- 讀檔自動判斷 UTF-8（含 BOM）或 Big5/CP950；輸出預設 UTF-8，可用 `--out-encoding cp950`。
- 最後一句沒有 `;` 或 `GO` 時會提醒（不會自動補）。
- 重跑時會略過輸出資料夾，不會把上次結果再合併進去。
- 建議執行順序：ALL-Before → ALL-Update → ALL-After。

## 測試

```bash
python test_merge_sql.py
```
