"""規格讀寫與驗證。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from sqlmerge_tool.models import JoinCondition, JoinSpec, MergeSpec, OutputColumnSpec

try:
    import sqlglot
    from sqlglot.errors import ParseError
except ImportError:  # pragma: no cover - optional dependency
    sqlglot = None
    ParseError = Exception


# 允許的欄位名稱：一般識別字（含中文等 Unicode 字母）或雙引號包起來的識別字。
# 欄位名稱會原樣拼進產生的 SQL，所以不能接受空白、括號、分號、註解等字元。
_SAFE_COLUMN_RE = re.compile(r'^(?:[^\W\d]\w*|"(?:[^"]|"")+")$')


def ensure_safe_column_name(value: str, label: str) -> None:
    """確認欄位名稱只能是單一識別字，避免 Excel/JSON 設定夾帶任意 SQL。"""
    if not _SAFE_COLUMN_RE.fullmatch(value.strip()):
        raise ValueError(
            f"{label}「{value}」不是合法的欄位名稱："
            "只能是英數字、底線或中文組成的識別字，或用雙引號包起來的名稱。"
        )


class SqlValidationError(Exception):
    """Raised when SQL syntax validation fails (sqlglot).

    This allows callers to present a short, user-friendly message while
    preserving the underlying exception for debugging.
    """
    pass


def load_merge_spec(spec_path: Path) -> MergeSpec:
    """從 JSON 載入合併規格。"""
    payload = json.loads(spec_path.read_text(encoding="utf-8"))
    joins = [
        JoinSpec(
            sql_file=item["sql_file"],
            join_type=item.get("join_type", "LEFT").upper(),
            conditions=[
                JoinCondition(
                    main_column=condition["main_column"],
                    other_column=condition["other_column"],
                )
                for condition in item.get("conditions", [])
            ],
        )
        for item in payload.get("joins", [])
    ]
    output_columns = [
        OutputColumnSpec(
            source_sql=item["source_sql"],
            column_name=item["column_name"],
            enabled=item.get("enabled", True),
            display_name=item.get("display_name", ""),
        )
        for item in payload.get("output_columns", [])
    ]
    return MergeSpec(
        main_sql=payload["main_sql"],
        joins=joins,
        output_columns=output_columns,
    )


def save_merge_spec(spec_path: Path, spec: MergeSpec) -> None:
    """將合併規格輸出成 JSON。"""
    payload = {
        "main_sql": spec.main_sql,
        "joins": [
            {
                "sql_file": join.sql_file,
                "join_type": join.join_type,
                "conditions": [
                    {
                        "main_column": condition.main_column,
                        "other_column": condition.other_column,
                    }
                    for condition in join.conditions
                ],
            }
            for join in spec.joins
        ],
        "output_columns": [
            {
                "source_sql": column.source_sql,
                "column_name": column.column_name,
                "enabled": column.enabled,
                "display_name": column.display_name,
            }
            for column in spec.output_columns
        ],
    }
    spec_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def validate_merge_spec(spec: MergeSpec, sql_paths: list[Path]) -> None:
    """檢查規格與選取的 SQL 檔案是否一致。"""
    if not sql_paths:
        raise ValueError("至少要選取一個 .sql 檔案。")

    file_names = {path.name for path in sql_paths}

    if spec.main_sql not in file_names:
        raise ValueError(f"主 SQL 不在已選檔案內: {spec.main_sql}")

    seen_files: set[str] = set()
    for join in spec.joins:
        if join.sql_file == spec.main_sql:
            raise ValueError("主 SQL 不能同時出現在 joins 內。")
        if join.sql_file not in file_names:
            raise ValueError(f"Join SQL 不在已選檔案內: {join.sql_file}")
        if join.sql_file in seen_files:
            raise ValueError(f"Join SQL 重複設定: {join.sql_file}")
        seen_files.add(join.sql_file)

        if join.join_type.upper() != "LEFT":
            raise ValueError("目前 MVP 只支援 LEFT JOIN。")
        if not join.conditions:
            raise ValueError(f"{join.sql_file} 至少要設定一組 join 條件。")

        for condition in join.conditions:
            if not condition.main_column.strip() or not condition.other_column.strip():
                raise ValueError(f"{join.sql_file} 的 join 欄位不可為空白。")
            ensure_safe_column_name(condition.main_column, f"{join.sql_file} 的主 SQL join 欄位")
            ensure_safe_column_name(condition.other_column, f"{join.sql_file} 的 join 欄位")

    if spec.output_columns:
        if not any(column.enabled for column in spec.output_columns):
            raise ValueError("至少要勾選一個最終輸出欄位。")
        for column in spec.output_columns:
            if column.source_sql not in file_names:
                raise ValueError(f"輸出欄位來源 SQL 不在已選檔案內: {column.source_sql}")
            if not column.column_name.strip():
                raise ValueError("輸出欄位名稱不可為空白。")
            ensure_safe_column_name(column.column_name, f"{column.source_sql} 的輸出欄位")


def validate_columns_against_schema(
    spec: MergeSpec,
    sql_output_columns: dict[str, list[str]],
) -> None:
    """合併前欄位存在檢查：確認 join key 與輸出欄位都存在於對應 SQL 的輸出欄位清單。

    若 sql_output_columns 為空（尚未讀取欄位），則略過此檢查。
    """
    if not sql_output_columns:
        return

    main_cols = set(sql_output_columns.get(spec.main_sql, []))

    for join in spec.joins:
        join_cols = set(sql_output_columns.get(join.sql_file, []))
        for condition in join.conditions:
            mc = condition.main_column.strip()
            oc = condition.other_column.strip()
            if mc and main_cols and mc not in main_cols:
                raise ValueError(
                    f"Join 設定錯誤：主 SQL「{spec.main_sql}」沒有欄位「{mc}」，"
                    f"請檢查 {join.sql_file} 的 join 條件。"
                )
            if oc and join_cols and oc not in join_cols:
                raise ValueError(
                    f"Join 設定錯誤：「{join.sql_file}」沒有欄位「{oc}」，"
                    f"請確認欄位名稱是否正確。"
                )

    if spec.output_columns:
        for column in spec.output_columns:
            if not column.enabled:
                continue
            source_cols = set(sql_output_columns.get(column.source_sql, []))
            if source_cols and column.column_name not in source_cols:
                raise ValueError(
                    f"輸出欄位錯誤：「{column.source_sql}」沒有欄位「{column.column_name}」，"
                    f"請重新讀取 SQL 欄位或確認設定。"
                )


def validate_sql_syntax_sqlglot(sql_text: str) -> None:
    """Use sqlglot to validate merged SQL syntax for SQLite dialect.

    Raises SqlValidationError when parsing fails.
    If sqlglot is not installed, this is a no-op.
    """
    if sqlglot is None:
        # Optional dependency not installed; skip strict validation.
        return
    try:
        # parse_one can raise ParseError on invalid syntax
        sqlglot.parse_one(sql_text, read="sqlite")
    except ParseError as e:
        # Raise a specific exception so callers can display a concise message
        raise SqlValidationError(str(e)) from e
