from __future__ import annotations

import re

from .models import GraphQueryAuditResult


class NqlAuditGuard:
    """NebulaGraph 只读审计器。

    它只允许后端模板生成的 GO / LOOKUP / FETCH 查询通过，
    并阻断写入、DDL、USE 切库、多语句拼接等危险形态。
    GraphQueryBuilder 生成的语句也必须经过这里再执行。
    """

    ALLOWED_START = {"GO", "LOOKUP", "FETCH"}
    FORBIDDEN_TOKENS = {
        "ALTER",
        "BALANCE",
        "CREATE",
        "DELETE",
        "DROP",
        "INSERT",
        "REBUILD",
        "REMOVE",
        "SUBMIT",
        "UPDATE",
        "UPSERT",
        "USE",
    }
    TOKEN_PATTERN = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")

    def audit(self, statement: str) -> GraphQueryAuditResult:
        normalized = self._normalize(statement)
        if not normalized:
            return GraphQueryAuditResult(False, "nGQL 为空。", normalized)
        if self._has_semicolon_chaining(normalized):
            return GraphQueryAuditResult(False, "禁止多语句拼接。", normalized)
        tokens = [token.upper() for token in self.TOKEN_PATTERN.findall(normalized)]
        if not tokens:
            return GraphQueryAuditResult(False, "未识别到 nGQL 操作。", normalized)
        if tokens[0] not in self.ALLOWED_START:
            return GraphQueryAuditResult(False, f"只允许 {sorted(self.ALLOWED_START)} 开头的只读语句。", normalized)
        blocked = sorted(set(tokens) & self.FORBIDDEN_TOKENS)
        if blocked:
            return GraphQueryAuditResult(False, f"包含禁止关键字: {', '.join(blocked)}。", normalized)
        return GraphQueryAuditResult(True, "只读 nGQL 审计通过。", normalized)

    def assert_allowed(self, statement: str) -> str:
        result = self.audit(statement)
        if not result.allowed:
            raise ValueError(f"Unsafe nGQL rejected: {result.reason}")
        return result.normalized_statement

    @staticmethod
    def _normalize(statement: str) -> str:
        return " ".join(statement.strip().split())

    @staticmethod
    def _has_semicolon_chaining(statement: str) -> bool:
        stripped = statement.rstrip()
        if ";" not in stripped:
            return False
        return not stripped.endswith(";") or stripped.count(";") > 1
