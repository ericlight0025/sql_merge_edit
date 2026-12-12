#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合併各資料夾內的 NNN-表名-Before/Update/After.sql

用法:
    python merge_sql.py <根目錄> [-o 輸出資料夾] [--out-encoding utf-8|utf-8-sig|cp950]

規則:
  * 遞迴掃描根目錄下所有子資料夾，找出檔名符合
        <編號>-<表名>-Before.sql / -Update.sql / -After.sql   (大小寫不拘)
    的檔案。
  * 依類型各自合併成 ALL-Before.sql、ALL-Update.sql、ALL-After.sql。
  * 排序: 資料夾名稱 -> 編號(數字) -> 表名。
  * 每段 SQL 前加註解，寫明來源資料夾名稱與原檔名；原始 SQL 內容一字不改。
  * 讀檔自動判斷 UTF-8 (含 BOM) 或 Big5/CP950。
  * 只用 Python 標準函式庫，不需安裝套件。
"""
import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

PATTERN = re.compile(r"^(\d+)-(.+)-(before|update|after)\.sql$", re.IGNORECASE)
KINDS = ("Before", "Update", "After")
SEP = "-- " + "=" * 70


def natural_key(text):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text)]


def read_text(path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp950"):
        try:
            return raw.decode(enc).replace("\r\n", "\n"), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n"), "utf-8(replace)"


def collect(root, out_dir):
    found = {k: [] for k in KINDS}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            path.relative_to(out_dir)
            continue  # 略過輸出資料夾本身
        except ValueError:
            pass
        m = PATTERN.match(path.name)
        if not m:
            continue
        num, table, kind = m.group(1), m.group(2), m.group(3).capitalize()
        rel_dir = path.parent.relative_to(root)
        folder = root.name if str(rel_dir) == "." else rel_dir.as_posix()
        found[kind].append((natural_key(folder), int(num), table.lower(), folder, path))
    for k in KINDS:
        found[k].sort(key=lambda x: (x[0], x[1], x[2]))
    return found


def main():
    ap = argparse.ArgumentParser(description="合併 NNN-表名-Before/Update/After.sql")
    ap.add_argument("root", help="要掃描的根目錄")
    ap.add_argument("-o", "--out", default=None, help="輸出資料夾 (預設: <根目錄>/_merged)")
    ap.add_argument("--out-encoding", default="utf-8", help="輸出編碼 (預設 utf-8；需要 Big5 時用 cp950)")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    if not root.is_dir():
        sys.exit(f"找不到資料夾: {root}")
    out_dir = Path(args.out).resolve() if args.out else root / "_merged"
    out_dir.mkdir(parents=True, exist_ok=True)

    found = collect(root, out_dir)
    total = sum(len(v) for v in found.values())
    if total == 0:
        sys.exit("沒有找到符合 NNN-表名-Before/Update/After.sql 的檔案")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for kind in KINDS:
        items = found[kind]
        if not items:
            continue
        parts = [
            SEP,
            f"-- 合併檔: ALL-{kind}.sql",
            f"-- 根目錄: {root}",
            f"-- 產生時間: {now}",
            f"-- 共 {len(items)} 個檔案 (排序: 資料夾 -> 編號 -> 表名)",
            SEP,
            "",
        ]
        for _, _, _, folder, path in items:
            text, enc = read_text(path)
            parts += [
                SEP,
                f"-- Folder : {folder}",
                f"-- File   : {path.name}",
                SEP,
                text.rstrip("\r\n"),
                f"-- End of : {folder}/{path.name}",
                "",
            ]
            stripped = text.strip()
            if stripped and not re.search(r"(;|\bGO)\s*$", stripped, re.IGNORECASE):
                print(f"  [提醒] {folder}/{path.name} 最後一句沒有分號或 GO，請確認", file=sys.stderr)
            if enc != "utf-8-sig":
                print(f"  [編碼] {folder}/{path.name} 以 {enc} 讀取")
        out_file = out_dir / f"ALL-{kind}.sql"
        out_file.write_text("\n".join(parts) + "\n", encoding=args.out_encoding, newline="\r\n")
        print(f"{kind:7s}: {len(items):3d} 個檔案 -> {out_file}")

    print(f"完成，共合併 {total} 個檔案。建議執行順序: ALL-Before -> ALL-Update -> ALL-After")


if __name__ == "__main__":
    main()
