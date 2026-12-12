# -*- coding: utf-8 -*-
"""merge_sql.py 的測試案例。執行: python -m unittest test_merge_sql.py -v"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "merge_sql.py"


def write(path, text, encoding="utf-8"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode(encoding))


def run(root, *extra):
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(root), *extra],
        capture_output=True, text=True, encoding="utf-8",
    )


def read(path, encoding="utf-8"):
    return path.read_text(encoding=encoding)


class MergeSqlTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "root"
        self.root.mkdir()
        self.out = self.root / "_merged"

    def tearDown(self):
        self._tmp.cleanup()

    # 1. 三種類型各自合併成一個檔
    def test_splits_by_kind(self):
        write(self.root / "A/001-orders-Before.sql", "SELECT 1;\n")
        write(self.root / "A/001-orders-Update.sql", "UPDATE orders SET x=1;\n")
        write(self.root / "A/001-orders-After.sql", "SELECT 2;\n")
        r = run(self.root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("SELECT 1;", read(self.out / "ALL-Before.sql"))
        self.assertIn("UPDATE orders SET x=1;", read(self.out / "ALL-Update.sql"))
        self.assertIn("SELECT 2;", read(self.out / "ALL-After.sql"))
        self.assertNotIn("UPDATE orders", read(self.out / "ALL-Before.sql"))
        self.assertNotIn("SELECT 1;", read(self.out / "ALL-Update.sql"))

    # 2. 註解要寫 folder 名稱與原檔名
    def test_comment_has_folder_and_file(self):
        write(self.root / "Ticket123/002-cust-Update.sql", "DELETE FROM cust WHERE id=9;\n")
        run(self.root)
        text = read(self.out / "ALL-Update.sql")
        self.assertIn("-- Folder : Ticket123", text)
        self.assertIn("-- File   : 002-cust-Update.sql", text)
        # 註解在 SQL 之前
        self.assertLess(text.index("-- Folder : Ticket123"), text.index("DELETE FROM cust"))

    # 3. 原始 SQL 內容一字不改 (含多行 update + delete、註解、空白)
    def test_content_preserved_verbatim(self):
        sql = "-- 原本的註解\nUPDATE a\n   SET b = 'x;y'\n WHERE id = 1;\n\nDELETE FROM a WHERE id = 2;"
        write(self.root / "F/001-a-Update.sql", sql + "\n")
        run(self.root)
        self.assertIn(sql, read(self.out / "ALL-Update.sql"))

    # 4. 排序: 資料夾 -> 編號(數字) -> 表名；資料夾名稱依自然排序
    def test_sort_order(self):
        write(self.root / "B/001-t-Update.sql", "-- B1\n")
        write(self.root / "A/010-t-Update.sql", "-- A10\n")
        write(self.root / "A/002-t-Update.sql", "-- A2\n")
        write(self.root / "A/002-a-Update.sql", "-- A2a\n")
        write(self.root / "F10/001-t-Update.sql", "-- F10\n")
        write(self.root / "F2/001-t-Update.sql", "-- F2\n")
        run(self.root)
        text = read(self.out / "ALL-Update.sql")
        order = ["-- A2a", "-- A2\n", "-- A10", "-- B1", "-- F2", "-- F10"]
        idx = [text.index(m) for m in order]
        self.assertEqual(idx, sorted(idx))

    # 5. 子資料夾 (多層) 也要掃到，folder 寫相對路徑
    def test_nested_folders(self):
        write(self.root / "Proj/sub/001-t-Update.sql", "UPDATE t SET a=1;\n")
        run(self.root)
        self.assertIn("-- Folder : Proj/sub", read(self.out / "ALL-Update.sql"))

    # 6. 檔名大小寫不拘；不符合命名的檔案略過
    def test_name_matching(self):
        write(self.root / "A/001-t-update.SQL", "UPDATE t SET a=1;\n")
        write(self.root / "A/readme.sql", "SHOULD_NOT_APPEAR\n")
        write(self.root / "A/001-t-Rollback.sql", "SHOULD_NOT_APPEAR\n")
        write(self.root / "A/t-Update.sql", "SHOULD_NOT_APPEAR\n")
        r = run(self.root)
        text = read(self.out / "ALL-Update.sql")
        self.assertIn("UPDATE t SET a=1;", text)
        self.assertNotIn("SHOULD_NOT_APPEAR", text)
        self.assertIn("1 個檔案", r.stdout)

    # 7. 表名含 '-' 也能正確辨識
    def test_table_name_with_dash(self):
        write(self.root / "A/003-my-table-Before.sql", "SELECT 3;\n")
        run(self.root)
        self.assertIn("-- File   : 003-my-table-Before.sql", read(self.out / "ALL-Before.sql"))

    # 8. Big5/CP950 編碼的檔案能讀，中文不亂碼
    def test_big5_input(self):
        write(self.root / "A/001-cust-Update.sql", "UPDATE cust SET name='測試';\n", encoding="cp950")
        run(self.root)
        self.assertIn("name='測試'", read(self.out / "ALL-Update.sql"))

    # 9. UTF-8 BOM 不會混進合併檔中間
    def test_utf8_bom_stripped(self):
        write(self.root / "A/001-t-Update.sql", "﻿UPDATE t SET a=1;\n")
        run(self.root)
        self.assertNotIn("﻿", read(self.out / "ALL-Update.sql"))

    # 10. 可指定輸出編碼 cp950
    def test_out_encoding_cp950(self):
        write(self.root / "A/001-t-Update.sql", "UPDATE t SET n='中文';\n")
        run(self.root, "--out-encoding", "cp950")
        self.assertIn("n='中文'", read(self.out / "ALL-Update.sql", encoding="cp950"))

    # 11. 重跑時不會把上次的輸出再合併進去
    def test_rerun_skips_output_dir(self):
        write(self.root / "A/001-t-Update.sql", "UPDATE t SET a=1;\n")
        run(self.root)
        (self.out / "999-x-Update.sql").write_text("SHOULD_NOT_APPEAR\n", encoding="utf-8")
        run(self.root)
        text = read(self.out / "ALL-Update.sql")
        self.assertEqual(text.count("-- File   :"), 1)
        self.assertNotIn("SHOULD_NOT_APPEAR", text)

    # 12. 只有某些類型時，只產生有的那幾個檔
    def test_missing_kinds_not_created(self):
        write(self.root / "A/001-t-Update.sql", "UPDATE t SET a=1;\n")
        run(self.root)
        self.assertTrue((self.out / "ALL-Update.sql").exists())
        self.assertFalse((self.out / "ALL-Before.sql").exists())
        self.assertFalse((self.out / "ALL-After.sql").exists())

    # 13. 最後一句沒有分號時提醒 (但不改內容)
    def test_warn_missing_semicolon(self):
        write(self.root / "A/001-t-Update.sql", "UPDATE t SET a=1\n")
        r = run(self.root)
        self.assertIn("沒有分號", r.stderr)
        self.assertIn("UPDATE t SET a=1\n-- End of", read(self.out / "ALL-Update.sql"))

    # 16. Windows CRLF 換行的檔案不會變成 \r\r\n
    def test_crlf_input(self):
        write(self.root / "A/001-t-Update.sql", "UPDATE t\r\nSET a=1;\r\n")
        run(self.root)
        raw = (self.out / "ALL-Update.sql").read_bytes()
        self.assertNotIn(b"\r\r", raw)
        self.assertIn(b"UPDATE t\r\nSET a=1;", raw)

    # 14. 找不到任何檔案 / 根目錄不存在 -> 非 0 結束
    def test_no_files_and_bad_root(self):
        self.assertNotEqual(run(self.root).returncode, 0)
        self.assertNotEqual(run(self.root / "nope").returncode, 0)

    # 15. -o 指定輸出資料夾
    def test_custom_output_dir(self):
        write(self.root / "A/001-t-Update.sql", "UPDATE t SET a=1;\n")
        out = Path(self._tmp.name) / "elsewhere"
        run(self.root, "-o", str(out))
        self.assertTrue((out / "ALL-Update.sql").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
