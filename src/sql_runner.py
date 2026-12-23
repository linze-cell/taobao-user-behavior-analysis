"""Small helpers for running named SQL queries kept in the sql/ directory."""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path


def load_named_queries(path: Path) -> OrderedDict[str, str]:
    """Parse blocks introduced by ``-- @query name`` and terminated by ``;``."""
    queries: OrderedDict[str, str] = OrderedDict()
    name = None
    lines: list[str] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("-- @query "):
            if name is not None:
                raise ValueError(f"Incomplete query block before {stripped!r} in {path}")
            name = stripped.split(None, 2)[2]
            lines = []
        elif name is not None:
            lines.append(line)
            if stripped.endswith(";"):
                sql = "\n".join(lines).strip()
                if name in queries:
                    raise ValueError(f"Duplicate query name {name!r} in {path}")
                queries[name] = sql[:-1].rstrip() if sql.endswith(";") else sql
                name, lines = None, []
    if name is not None:
        raise ValueError(f"Query {name!r} has no terminating semicolon in {path}")
    if not queries:
        raise ValueError(f"No named queries found in {path}")
    return queries


def run_query(conn, sql: str, parameters=None) -> tuple[list[str], list[tuple]]:
    cursor = conn.execute(sql, parameters or [])
    if cursor.description is None:
        return [], []
    columns = [item[0] for item in cursor.description]
    return columns, cursor.fetchall()
