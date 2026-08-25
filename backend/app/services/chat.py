from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import defaultdict
from contextvars import ContextVar
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, AsyncIterator
from uuid import uuid4

from ..config import settings
from ..database import get_pool
from ..models.chat import (
    ChatAction,
    ChatChartSpec,
    ChatConversation,
    ChatHistoryMessage,
    ChatHistoryResponse,
    ChatQuery,
    ChatResponse,
)

logger = logging.getLogger(__name__)


class UnsafeSQL(ValueError):
    """Raised when a query is not provably read-only."""


class QueryScopeMismatch(ValueError):
    """Raised when generated SQL drops an explicit question scope."""


class ChatExecutionError(RuntimeError):
    """A database failure that is safe to display to a chat user."""

    def __init__(
        self,
        message: str,
        *,
        internal_reason: str = "",
        recoverable_plan_error: bool = False,
    ) -> None:
        super().__init__(message)
        self.internal_reason = internal_reason
        self.recoverable_plan_error = recoverable_plan_error


class PlannerOutputError(ValueError):
    """Raised when the model stops before returning a complete SQL plan."""


_DISALLOWED_SQL = {
    "ALTER",
    "ANALYZE",
    "CALL",
    "CLUSTER",
    "COMMENT",
    "COPY",
    "CREATE",
    "DEALLOCATE",
    "DELETE",
    "DISCARD",
    "DO",
    "DROP",
    "EXECUTE",
    "GRANT",
    "INSERT",
    "INTO",
    "LISTEN",
    "LOAD",
    "LOCK",
    "MERGE",
    "NOTIFY",
    "PREPARE",
    "REASSIGN",
    "REFRESH",
    "REINDEX",
    "RESET",
    "REVOKE",
    "SECURITY",
    "SET",
    "TRUNCATE",
    "UNLISTEN",
    "UPDATE",
    "VACUUM",
}
_DISALLOWED_FUNCTIONS = {
    "dblink",
    "lo_export",
    "lo_import",
    "pg_advisory_lock",
    "pg_read_binary_file",
    "pg_read_file",
    "pg_sleep",
    "pg_terminate_backend",
}
_CONVERSATIONS: dict[str, dict[str, ChatConversation]] = defaultdict(dict)
_MAX_CONVERSATIONS_PER_USER = 20
_MAX_MESSAGES_PER_CONVERSATION = 50
_GENAI_CLIENT: Any | None = None
_GENAI_CLIENT_CONFIG: tuple[Any, ...] | None = None
_QUERY_CACHE: dict[str, tuple[float, tuple[dict[str, Any], ...]]] = {}
_PLAN_CACHE: dict[
    tuple[str, str],
    tuple[float, tuple[str, str, ChatChartSpec | None]],
] = {}
_MAX_CACHED_QUERIES = 128
_MAX_CACHED_PLANS = 128
_LLM_UNAVAILABLE_UNTIL = 0.0
_LAST_LLM_ERROR: ContextVar[str | None] = ContextVar(
    "chat_last_llm_error", default=None
)
_ALLOWED_RELATIONS = {
    "bridge_brand_branches",
    "dim_brands",
    "dim_entities",
    "fact_review_absa_results",
    "information_schema.columns",
    "v_aspect_breakdown",
    "v_entity_aspect_summary",
    "v_entity_sentiment_overview",
    "v_sentiment_daily_trends",
}

_ANALYTICS_SCHEMA = """\
Tables and columns:
- dim_entities(entity_id, entity_name, platform, platform_entity_key, platform_metadata)
- fact_review_absa_results(result_id, feedback_id, entity_id, feedback_timestamp,
  raw_text, aspect_category, sentiment_label, confidence_score)
- dim_brands(brand_id, brand_name)
- bridge_brand_branches(brand_id, entity_id)
Views and columns:
- v_entity_sentiment_overview(entity_id, entity_name, platform, total_reviews,
  positive_count, negative_count, neutral_count, positive_ratio, negative_ratio, avg_confidence)
- v_aspect_breakdown(aspect_category, sentiment_label, count, avg_confidence)
- v_sentiment_daily_trends(feedback_date, entity_id, entity_name, platform,
  total_reviews, positive_count, negative_count, neutral_count, positive_ratio)
- v_entity_aspect_summary(entity_id, entity_name, platform, aspect_category,
  sentiment_label, count)
"""

_BUSINESS_CONTEXT = """\
Additional context:
- Aspect categories: product_quality, fulfillment_and_speed, price_and_value, staff_and_service, variety_and_availability
- Sentiment labels: Positive, Negative, Neutral
- Platform: foodpanda
- Prefer views (v_*) for aggregate/overview questions. Use base tables for detailed drill-down queries (e.g., raw review text).
- Foreign keys: fact_review_absa_results.entity_id -> dim_entities.entity_id; bridge_brand_branches.brand_id -> dim_brands.brand_id; bridge_brand_branches.entity_id -> dim_entities.entity_id.
- A branch is a Foodpanda restaurant listing mapped through bridge_brand_branches. Preserve brand scope when ranking branches. Do not rank unrelated entities.
- Net aspect sentiment is (positive observations - negative observations) / classified observations; neutral remains in the denominator.
- Use COUNT(DISTINCT (entity_id, feedback_id)) for reviews. Do not rank branches below 10 reviews or brands below 30 reviews."""


def _build_system_prompt() -> str:
    return (
        "You are a SQL analyst for a Burmese sentiment analytics dashboard.\n"
        "Given a natural-language question, write a single SELECT query against PostgreSQL.\n"
        "Rules: ONLY SELECT. No DML, no DDL. Use LIMIT 100 max.\n"
        "The SQL must answer the exact question and retain every named filter.\n"
        "Never silently drop a requested filter.\n"
        "Return ONLY the raw SQL — no markdown fences, no explanation, no commentary.\n\n"
        f"Database schema:\n{_ANALYTICS_SCHEMA}\n\n"
        f"{_BUSINESS_CONTEXT}"
    )


def _json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _serialize_rows(rows: list[Any]) -> list[dict[str, Any]]:
    return [
        {key: _json_value(value) for key, value in dict(row).items()}
        for row in rows
    ]


def _sql_structure(sql: str) -> str:
    """Remove comments and quoted values while retaining SQL structure."""
    output: list[str] = []
    index = 0
    length = len(sql)
    while index < length:
        char = sql[index]
        next_char = sql[index + 1] if index + 1 < length else ""
        if char == "-" and next_char == "-":
            index += 2
            while index < length and sql[index] not in "\r\n":
                index += 1
            output.append(" ")
            continue
        if char == "/" and next_char == "*":
            end = sql.find("*/", index + 2)
            if end == -1:
                raise UnsafeSQL("Unterminated SQL comment")
            output.append(" ")
            index = end + 2
            continue
        if char in {"'", '"'}:
            quote = char
            output.append(" ")
            index += 1
            while index < length:
                if sql[index] == quote:
                    if index + 1 < length and sql[index + 1] == quote:
                        index += 2
                        continue
                    index += 1
                    break
                index += 1
            else:
                raise UnsafeSQL("Unterminated quoted SQL value")
            continue
        if char == "$":
            # Dollar-quoted values are unnecessary for analytics queries and
            # make lexical validation needlessly ambiguous.
            if re.match(r"\$[A-Za-z0-9_]*\$", sql[index:]):
                raise UnsafeSQL("Dollar-quoted SQL values are not allowed")
        output.append(char)
        index += 1
    return "".join(output)


def validate_readonly_sql(sql: str) -> str:
    """Validate a single SELECT/CTE statement before it reaches PostgreSQL."""
    if not sql or not sql.strip():
        raise UnsafeSQL("SQL query is empty")

    structure = _sql_structure(sql).strip()
    statements = [part.strip() for part in structure.split(";") if part.strip()]
    if len(statements) != 1:
        raise UnsafeSQL("Exactly one SQL statement is allowed")

    statement = statements[0]
    if statement.count("(") != statement.count(")"):
        raise UnsafeSQL("SQL query has unbalanced parentheses")
    first_keyword = re.match(r"^[A-Za-z]+", statement)
    if not first_keyword or first_keyword.group(0).upper() not in {"SELECT", "WITH"}:
        raise UnsafeSQL("Only SELECT queries and read-only CTEs are allowed")

    tokens = {token.upper() for token in re.findall(r"\b[A-Za-z_]+\b", statement)}
    blocked = sorted(tokens.intersection(_DISALLOWED_SQL))
    if blocked:
        raise UnsafeSQL(f"Disallowed SQL keyword: {blocked[0]}")
    if re.search(
        r"\bFOR\s+(?:NO\s+KEY\s+)?(?:UPDATE|SHARE)\b",
        statement,
        flags=re.IGNORECASE,
    ):
        raise UnsafeSQL("Row-locking SELECT queries are not allowed")

    lowered = statement.lower()
    for function_name in _DISALLOWED_FUNCTIONS:
        if re.search(rf"\b{re.escape(function_name)}\s*\(", lowered):
            raise UnsafeSQL(f"Disallowed SQL function: {function_name}")

    cte_names = {
        name.lower()
        for name in re.findall(
            r"(?:\bWITH|,)\s*([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\(",
            statement,
            flags=re.IGNORECASE,
        )
    }
    relations = {
        relation.lower()
        for relation in re.findall(
            r"\b(?:FROM|JOIN)\s+((?:[A-Za-z_][A-Za-z0-9_]*\.)?"
            r"[A-Za-z_][A-Za-z0-9_]*)",
            statement,
            flags=re.IGNORECASE,
        )
    }
    unknown_relations = sorted(relations - _ALLOWED_RELATIONS - cte_names)
    if unknown_relations:
        raise UnsafeSQL(f"Relation is not available to chat: {unknown_relations[0]}")

    return sql.strip().rstrip(";").strip()


def validate_question_scope(question: str, sql: str) -> None:
    """Reject plans that omit an explicitly requested brand-branch scope."""
    branch_brand = _branch_brand_filter(question)
    if not branch_brand:
        return

    lowered_sql = sql.lower()
    required_relations = {"dim_brands", "bridge_brand_branches"}
    if not required_relations.issubset(set(re.findall(r"\b[a-z_]+\b", lowered_sql))):
        raise QueryScopeMismatch(
            "Generated SQL did not preserve the requested brand branch filter"
        )
    if branch_brand.lower() not in lowered_sql:
        raise QueryScopeMismatch(
            "Generated SQL did not include the requested brand name"
        )


async def _execute_readonly(sql: str) -> list[dict[str, Any]]:
    safe_sql = validate_readonly_sql(sql)
    now = time.monotonic()
    cached = _QUERY_CACHE.get(safe_sql)
    if cached and cached[0] > now:
        return [dict(row) for row in cached[1]]

    bounded_sql = f"SELECT * FROM ({safe_sql}) AS chat_result LIMIT 100"
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction(readonly=True):
                rows = await conn.fetch(bounded_sql, timeout=8)
    except (TimeoutError, asyncio.TimeoutError) as exc:
        logger.warning("Chat analytics query timed out")
        raise ChatExecutionError(
            "The analytics query timed out. Try a narrower question or try again."
        ) from exc
    except Exception as exc:
        logger.exception("Chat analytics query failed")
        error_name = type(exc).__name__
        recoverable_plan_error = error_name in {
            "AmbiguousColumnError",
            "DatatypeMismatchError",
            "GroupingError",
            "PostgresSyntaxError",
            "UndefinedColumnError",
            "UndefinedFunctionError",
            "UndefinedTableError",
        }
        raise ChatExecutionError(
            "The analytics database could not complete the query. Please try again.",
            internal_reason=f"{error_name}: {str(exc)}"[:500],
            recoverable_plan_error=recoverable_plan_error,
        ) from exc
    serialized = _serialize_rows(rows)
    if settings.CHAT_QUERY_CACHE_SECONDS > 0:
        if len(_QUERY_CACHE) >= _MAX_CACHED_QUERIES:
            oldest_key = min(_QUERY_CACHE, key=lambda key: _QUERY_CACHE[key][0])
            _QUERY_CACHE.pop(oldest_key, None)
        _QUERY_CACHE[safe_sql] = (
            now + settings.CHAT_QUERY_CACHE_SECONDS,
            tuple(dict(row) for row in serialized),
        )
    return serialized


def _translate(explanation: str, language: str) -> str:
    if language != "my":
        return explanation
    translations = {
        "Here are the most frequently detected aspect and sentiment pairs.": (
            "á€¡á€™á€»á€¬á€¸á€†á€¯á€¶á€¸ á€á€½á€±á€·á€›á€¾á€­á€‘á€¬á€¸á€žá€±á€¬ á€¡á€€á€¼á€±á€¬á€„á€ºá€¸á€¡á€›á€¬á€”á€¾á€„á€·á€º á€…á€­á€á€ºá€á€¶á€…á€¬á€¸á€™á€¾á€¯ á€¡á€á€½á€²á€™á€»á€¬á€¸á€€á€­á€¯ "
            "á€–á€±á€¬á€ºá€•á€¼á€‘á€¬á€¸á€•á€«á€žá€Šá€ºá‹"
        ),
        "This is the daily sentiment trend for the last 30 days.": (
            "á€œá€½á€”á€ºá€á€²á€·á€žá€±á€¬ á€›á€€á€º áƒá€ á€¡á€á€½á€„á€ºá€¸ á€”á€±á€·á€…á€‰á€º á€…á€­á€á€ºá€á€¶á€…á€¬á€¸á€™á€¾á€¯ á€œá€™á€ºá€¸á€€á€¼á€±á€¬á€„á€ºá€¸á€–á€¼á€…á€ºá€•á€«á€žá€Šá€ºá‹"
        ),
        "Entities are ranked by negative-review ratio, with review volume used as the tie-breaker.": (
            "á€¡á€–á€½á€²á€·á€¡á€…á€Šá€ºá€¸á€™á€»á€¬á€¸á€€á€­á€¯ á€¡á€”á€¯á€á€ºá€œá€€á€¹á€á€á€¬ á€žá€¯á€¶á€¸á€žá€•á€ºá€á€»á€€á€ºá€¡á€á€»á€­á€¯á€¸á€¡á€œá€­á€¯á€€á€º á€…á€®á€‘á€¬á€¸á€•á€¼á€®á€¸ "
            "á€¡á€á€»á€­á€¯á€¸á€á€°á€•á€«á€€ á€žá€¯á€¶á€¸á€žá€•á€ºá€á€»á€€á€ºá€¡á€›á€±á€¡á€á€½á€€á€ºá€–á€¼á€„á€·á€º á€†á€¯á€¶á€¸á€–á€¼á€á€ºá€‘á€¬á€¸á€•á€«á€žá€Šá€ºá‹"
        ),
        "Entities are ranked by positive-review ratio, with review volume used as the tie-breaker.": (
            "á€¡á€–á€½á€²á€·á€¡á€…á€Šá€ºá€¸á€™á€»á€¬á€¸á€€á€­á€¯ á€¡á€•á€¼á€¯á€žá€˜á€±á€¬ á€žá€¯á€¶á€¸á€žá€•á€ºá€á€»á€€á€ºá€¡á€á€»á€­á€¯á€¸á€¡á€œá€­á€¯á€€á€º á€…á€®á€‘á€¬á€¸á€•á€¼á€®á€¸ "
            "á€¡á€á€»á€­á€¯á€¸á€á€°á€•á€«á€€ á€žá€¯á€¶á€¸á€žá€•á€ºá€á€»á€€á€ºá€¡á€›á€±á€¡á€á€½á€€á€ºá€–á€¼á€„á€·á€º á€†á€¯á€¶á€¸á€–á€¼á€á€ºá€‘á€¬á€¸á€•á€«á€žá€Šá€ºá‹"
        ),
        "Here is the current sentiment overview by entity.": (
            "á€¡á€–á€½á€²á€·á€¡á€…á€Šá€ºá€¸á€¡á€œá€­á€¯á€€á€º á€œá€€á€ºá€›á€¾á€­ á€…á€­á€á€ºá€á€¶á€…á€¬á€¸á€™á€¾á€¯ á€¡á€”á€¾á€…á€ºá€á€»á€¯á€•á€ºá€€á€­á€¯ á€–á€±á€¬á€ºá€•á€¼á€‘á€¬á€¸á€•á€«á€žá€Šá€ºá‹"
        ),
        "Here are the results for your query.": (
            "á€žá€„á€·á€ºá€™á€±á€¸á€á€½á€”á€ºá€¸á€¡á€á€½á€€á€º á€›á€œá€’á€ºá€™á€»á€¬á€¸á€€á€­á€¯ á€–á€±á€¬á€ºá€•á€¼á€‘á€¬á€¸á€•á€«á€žá€Šá€ºá‹"
        ),
    }
    return translations.get(explanation, explanation)


def _public_llm_error(exc: Exception) -> str:
    raw = str(exc)
    lowered = raw.lower()
    error_name = type(exc).__name__.lower()
    if isinstance(exc, PlannerOutputError):
        return "The generated query was incomplete. Please try again."
    if isinstance(exc, QueryScopeMismatch):
        return (
            "The generated query did not preserve the requested brand or branch "
            "filter. Please try the question again."
        )
    if "location is not supported" in lowered:
        return (
            "Google could not serve the request from the current network region. "
            "Confirm that the US VPN is connected, then try again."
        )
    if (
        "deadline" in lowered
        or "timeout" in error_name
        or isinstance(exc, (TimeoutError, asyncio.TimeoutError))
    ):
        return "The planning request timed out. Please try again."
    if (
        "disconnected" in lowered
        or "connection" in lowered
        or error_name in {"readerror", "writeerror"}
    ):
        return "The connection to the AI planner was interrupted. Please try again."
    if "429" in lowered or "resource_exhausted" in lowered:
        return "Google is rate-limiting requests. Please try again shortly."
    return "Google could not complete the planning request. Please try again."


def _retryable_planner_error(exc: Exception) -> bool:
    """Return whether a fresh model connection may recover this failure."""
    raw = str(exc).lower()
    error_name = type(exc).__name__.lower()
    if "location is not supported" in raw:
        return False
    if isinstance(
        exc,
        (
            PlannerOutputError,
            QueryScopeMismatch,
            UnsafeSQL,
            TimeoutError,
            asyncio.TimeoutError,
        ),
    ):
        return True
    return any(
        marker in raw or marker in error_name
        for marker in (
            "429",
            "connection",
            "disconnected",
            "protocol",
            "rate",
            "readerror",
            "resource_exhausted",
            "timeout",
            "unavailable",
            "writeerror",
        )
    )


def _clarification(normalized: str, has_history: bool, language: str) -> str | None:
    if (
        "aspect" in normalized
        and re.search(r"\b(gap|gaps|difference|differences)\b", normalized)
        and not _aspect_gap_brand_filter(normalized)
    ):
        if language == "my":
            return "ဘယ် brand ရဲ့ branch တွေကို နှိုင်းယှဉ်ပေးရမလဲ။"
        return "Which brand should I compare for branch-level aspect gaps?"

    if (
        re.search(r"\breviews?\b", normalized)
        and re.search(r"\b(raw|support|supporting|evidence)\b", normalized)
        and re.search(r"\bbranch\b", normalized)
        and not _raw_review_branch_filter(normalized)
    ):
        if language == "my":
            return "ဘယ် branch ရဲ့ supporting reviews တွေကို ကြည့်ချင်ပါသလဲ။"
        return "Which exact branch should I show supporting reviews for?"

    vague_phrases = {
        "show me more",
        "what about them",
        "compare them",
        "what about it",
        "tell me more",
        "more",
    }
    is_vague = normalized in vague_phrases or (
        len(normalized.split()) <= 3
        and any(word in normalized.split() for word in {"it", "them", "those", "more"})
    )
    if is_vague and not has_history:
        if language == "my":
            return (
                "á€˜á€šá€ºá€¡á€–á€½á€²á€·á€¡á€…á€Šá€ºá€¸áŠ á€¡á€á€»á€­á€”á€ºá€€á€¬á€œ á€žá€­á€¯á€·á€™á€Ÿá€¯á€á€º á€…á€­á€á€ºá€á€¶á€…á€¬á€¸á€™á€¾á€¯á€€á€­á€¯ "
                "á€†á€”á€ºá€¸á€…á€…á€ºá€œá€­á€¯á€•á€«á€žá€œá€²á‹"
            )
        return (
            "Which entity, date range, or sentiment should I analyze? "
            "For example: “Show negative trends for the last 30 days.”"
        )
    return None


def _sql_string_literal(value: str) -> str:
    """Quote a trusted route value without allowing it to change SQL structure."""
    return "'" + value.replace("'", "''") + "'"


def _branch_brand_filter(routing_text: str) -> str | None:
    """Extract the brand named in common branch-comparison questions."""
    if not re.search(r"\bbranch(?:es)?\b", routing_text):
        return None

    patterns = (
        r"\bbranch(?:es)?\s+(?:of|for)\s+(.+?)(?=\s+(?:has|have|with|by|in)\b|[?.]|$)",
        r"\b(?:which|what)\s+(.+?)\s+branch(?:es)?\b",
        r"\b([a-z0-9][a-z0-9 &'’-]{0,50})\s+branch(?:es)?\b",
    )
    for pattern in patterns:
        match = re.search(pattern, routing_text, flags=re.IGNORECASE)
        if match:
            candidate = " ".join(match.group(1).split()).strip(" -.,?!")
            generic_words = {
                "a",
                "all",
                "an",
                "best",
                "branch",
                "branches",
                "compare",
                "eligible",
                "perform",
                "result",
                "results",
                "review",
                "reviews",
                "show",
                "supporting",
                "what",
                "which",
                "worst",
            }
            words = set(candidate.lower().split())
            if candidate and not words.intersection(generic_words):
                return candidate[:60]
    return None


def _aspect_gap_brand_filter(routing_text: str) -> str | None:
    """Extract an explicit brand from an aspect-gap question."""
    patterns = (
        r"\bfor\s+(.+?)[?.]?$",
        r"\bwithin\s+(.+?)(?:\s+brand)?[?.]?$",
        r"\bbrand\s+(.+?)[?.]?$",
    )
    for pattern in patterns:
        match = re.search(pattern, routing_text, flags=re.IGNORECASE)
        if not match:
            continue
        candidate = " ".join(match.group(1).split()).strip(" -.,?!")
        if candidate.lower() not in {
            "a",
            "a brand",
            "an",
            "an brand",
            "brand",
            "the",
            "the brand",
        }:
            return candidate[:60]
    return None


def _raw_review_branch_filter(routing_text: str) -> str | None:
    """Extract an exact branch name from a raw-review drill-down question."""
    patterns = (
        r"\b(?:for|from)\s+(.+?)[?.]?$",
        r"\bbranch(?:\s+named)?\s+(.+?)[?.]?$",
    )
    for pattern in patterns:
        match = re.search(pattern, routing_text, flags=re.IGNORECASE)
        if not match:
            continue
        candidate = " ".join(match.group(1).split()).strip(" -.,?!")
        if candidate.lower() not in {"a", "an", "result", "the result"}:
            return candidate[:100]
    return None


def _branch_performance_route(
    branch_brand: str | None,
    language: str,
) -> tuple[str, str, ChatChartSpec]:
    joins = ""
    brand_where = ""
    label = "Eligible branches"
    if branch_brand:
        brand_sql = _sql_string_literal(branch_brand)
        joins = (
            " JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id"
            " JOIN dim_brands brand ON brand.brand_id = bridge.brand_id"
        )
        brand_where = f" AND LOWER(brand.brand_name) = LOWER({brand_sql})"
        label = f"Eligible {_brand_label(branch_brand)} branches"

    sql = (
        "WITH branch_scores AS ("
        " SELECT e.entity_id, e.entity_name,"
        " COUNT(DISTINCT r.feedback_id)::int AS review_count,"
        " COUNT(*) FILTER (WHERE r.aspect_category IS NOT NULL"
        " AND r.aspect_category <> 'no_aspect')::int AS observation_count,"
        " ROUND(((COUNT(*) FILTER (WHERE r.aspect_category IS NOT NULL"
        " AND r.aspect_category <> 'no_aspect' AND r.sentiment_label = 'Positive')"
        " - COUNT(*) FILTER (WHERE r.aspect_category IS NOT NULL"
        " AND r.aspect_category <> 'no_aspect' AND r.sentiment_label = 'Negative'))::numeric"
        " / NULLIF(COUNT(*) FILTER (WHERE r.aspect_category IS NOT NULL"
        " AND r.aspect_category <> 'no_aspect'), 0)), 4) AS net_sentiment"
        " FROM dim_entities e"
        " JOIN fact_review_absa_results r ON r.entity_id = e.entity_id"
        f"{joins} WHERE e.platform = 'foodpanda'{brand_where}"
        " GROUP BY e.entity_id, e.entity_name"
        " HAVING COUNT(DISTINCT r.feedback_id) >= 10"
        " AND COUNT(*) FILTER (WHERE r.aspect_category IS NOT NULL"
        " AND r.aspect_category <> 'no_aspect') > 0"
        "), ranked AS ("
        " SELECT branch_scores.* ,"
        " ROW_NUMBER() OVER (ORDER BY net_sentiment DESC, review_count DESC,"
        " LOWER(entity_name), entity_id) AS best_rank,"
        " ROW_NUMBER() OVER (ORDER BY net_sentiment ASC, review_count DESC,"
        " LOWER(entity_name), entity_id) AS worst_rank"
        " FROM branch_scores"
        ") SELECT CASE WHEN best_rank <= 5 THEN 'Best' ELSE 'Worst' END"
        " AS performance_band, entity_id, entity_name, review_count,"
        " observation_count, net_sentiment FROM ranked"
        " WHERE best_rank <= 5 OR worst_rank <= 5"
        " ORDER BY CASE WHEN best_rank <= 5 THEN 0 ELSE 1 END,"
        " CASE WHEN best_rank <= 5 THEN best_rank ELSE worst_rank END LIMIT 10"
    )
    explanation = (
        f"{label} are shown at both ends of the net aspect-sentiment ranking. "
        "Branches need at least 10 distinct reviews; neutral observations remain "
        "in the score denominator."
    )
    return (
        sql,
        _translate(explanation, language),
        ChatChartSpec(type="bar", x_key="entity_name", y_keys=["net_sentiment"]),
    )


def _branch_improvement_route(
    language: str,
) -> tuple[str, str, ChatChartSpec]:
    """Compare recent branch sentiment with the immediately preceding period."""
    sql = (
        "WITH period_scores AS ("
        " SELECT e.entity_id, e.entity_name,"
        " (COUNT(DISTINCT r.feedback_id) FILTER (WHERE r.feedback_timestamp >="
        " CURRENT_DATE - INTERVAL '3 months'))::int AS recent_review_count,"
        " (COUNT(DISTINCT r.feedback_id) FILTER (WHERE r.feedback_timestamp >="
        " CURRENT_DATE - INTERVAL '6 months' AND r.feedback_timestamp <"
        " CURRENT_DATE - INTERVAL '3 months'))::int AS previous_review_count,"
        " ROUND(((COUNT(*) FILTER (WHERE r.feedback_timestamp >= CURRENT_DATE -"
        " INTERVAL '3 months' AND r.aspect_category IS NOT NULL AND"
        " r.aspect_category <> 'no_aspect' AND r.sentiment_label = 'Positive') -"
        " COUNT(*) FILTER (WHERE r.feedback_timestamp >= CURRENT_DATE -"
        " INTERVAL '3 months' AND r.aspect_category IS NOT NULL AND"
        " r.aspect_category <> 'no_aspect' AND r.sentiment_label = 'Negative'))::numeric"
        " / NULLIF(COUNT(*) FILTER (WHERE r.feedback_timestamp >= CURRENT_DATE -"
        " INTERVAL '3 months' AND r.aspect_category IS NOT NULL AND"
        " r.aspect_category <> 'no_aspect'), 0)), 4) AS recent_net_sentiment,"
        " ROUND(((COUNT(*) FILTER (WHERE r.feedback_timestamp >= CURRENT_DATE -"
        " INTERVAL '6 months' AND r.feedback_timestamp < CURRENT_DATE -"
        " INTERVAL '3 months' AND r.aspect_category IS NOT NULL AND"
        " r.aspect_category <> 'no_aspect' AND r.sentiment_label = 'Positive') -"
        " COUNT(*) FILTER (WHERE r.feedback_timestamp >= CURRENT_DATE -"
        " INTERVAL '6 months' AND r.feedback_timestamp < CURRENT_DATE -"
        " INTERVAL '3 months' AND r.aspect_category IS NOT NULL AND"
        " r.aspect_category <> 'no_aspect' AND r.sentiment_label = 'Negative'))::numeric"
        " / NULLIF(COUNT(*) FILTER (WHERE r.feedback_timestamp >= CURRENT_DATE -"
        " INTERVAL '6 months' AND r.feedback_timestamp < CURRENT_DATE -"
        " INTERVAL '3 months' AND r.aspect_category IS NOT NULL AND"
        " r.aspect_category <> 'no_aspect'), 0)), 4) AS previous_net_sentiment"
        " FROM dim_entities e JOIN fact_review_absa_results r"
        " ON r.entity_id = e.entity_id WHERE e.platform = 'foodpanda'"
        " AND r.feedback_timestamp >= CURRENT_DATE - INTERVAL '6 months'"
        " GROUP BY e.entity_id, e.entity_name"
        ") SELECT entity_id, entity_name, recent_review_count, previous_review_count,"
        " recent_net_sentiment, previous_net_sentiment,"
        " ROUND(recent_net_sentiment - previous_net_sentiment, 4)"
        " AS sentiment_improvement FROM period_scores"
        " WHERE recent_review_count >= 10 AND previous_review_count >= 10"
        " AND recent_net_sentiment IS NOT NULL AND previous_net_sentiment IS NOT NULL"
        " ORDER BY sentiment_improvement DESC, recent_review_count DESC,"
        " LOWER(entity_name), entity_id LIMIT 10"
    )
    explanation = (
        "Branches are ranked by the change in net aspect sentiment during the latest "
        "three months versus the preceding three months. Both periods require at "
        "least 10 distinct reviews, and neutral observations remain in the denominator."
    )
    return (
        sql,
        _translate(explanation, language),
        ChatChartSpec(
            type="bar", x_key="entity_name", y_keys=["sentiment_improvement"]
        ),
    )


def _high_volume_below_average_route(
    language: str,
) -> tuple[str, str, ChatChartSpec]:
    """Find material-volume branches whose review sentiment trails the benchmark."""
    sql = (
        "WITH eligible AS ("
        " SELECT entity_id, entity_name, total_reviews, positive_count, negative_count,"
        " neutral_count, ROUND((positive_count - negative_count)::numeric /"
        " NULLIF(positive_count + negative_count + neutral_count, 0), 4)"
        " AS net_sentiment FROM v_entity_sentiment_overview"
        " WHERE platform = 'foodpanda' AND total_reviews >= 10"
        "), benchmark AS ("
        " SELECT AVG(total_reviews)::numeric AS avg_review_volume,"
        " AVG(net_sentiment)::numeric AS avg_net_sentiment FROM eligible"
        ") SELECT eligible.entity_id, eligible.entity_name, eligible.total_reviews,"
        " eligible.net_sentiment, ROUND(benchmark.avg_review_volume, 1)"
        " AS benchmark_review_volume, ROUND(benchmark.avg_net_sentiment, 4)"
        " AS benchmark_net_sentiment"
        " FROM eligible CROSS JOIN benchmark"
        " WHERE eligible.total_reviews >= benchmark.avg_review_volume"
        " AND eligible.net_sentiment < benchmark.avg_net_sentiment"
        " ORDER BY eligible.total_reviews DESC, eligible.net_sentiment ASC,"
        " LOWER(eligible.entity_name), eligible.entity_id LIMIT 10"
    )
    explanation = (
        "ဒီဆိုင်ခွဲတွေမှာ eligible branch ပျမ်းမျှထက် review ပိုများပေမယ့် "
        "net customer sentiment က ပျမ်းမျှအောက်မှာ ရှိနေပါတယ်။"
        if language == "my"
        else (
            "These branches have at least the average review volume among eligible "
            "branches, but their net customer sentiment is below the eligible-branch "
            "average. Eligibility requires at least 10 distinct reviews."
        )
    )
    return (
        sql,
        explanation,
        ChatChartSpec(type="bar", x_key="entity_name", y_keys=["net_sentiment"]),
    )


def _aspect_gap_route(
    brand_name: str,
    language: str,
) -> tuple[str, str, ChatChartSpec]:
    brand_sql = _sql_string_literal(brand_name)
    sql = (
        "WITH branch_aspect_scores AS ("
        " SELECT e.entity_id, e.entity_name, r.aspect_category AS aspect,"
        " COUNT(*)::int AS observation_count,"
        " ROUND(((COUNT(*) FILTER (WHERE r.sentiment_label = 'Positive')"
        " - COUNT(*) FILTER (WHERE r.sentiment_label = 'Negative'))::numeric"
        " / NULLIF(COUNT(*), 0)), 4) AS net_sentiment"
        " FROM fact_review_absa_results r"
        " JOIN dim_entities e ON e.entity_id = r.entity_id"
        " JOIN bridge_brand_branches bridge ON bridge.entity_id = e.entity_id"
        " JOIN dim_brands brand ON brand.brand_id = bridge.brand_id"
        f" WHERE LOWER(brand.brand_name) = LOWER({brand_sql})"
        " AND e.platform = 'foodpanda' AND r.aspect_category IS NOT NULL"
        " AND r.aspect_category <> 'no_aspect'"
        " GROUP BY e.entity_id, e.entity_name, r.aspect_category"
        " HAVING COUNT(*) >= 5"
        "), ranked AS ("
        " SELECT branch_aspect_scores.* ,"
        " ROW_NUMBER() OVER (PARTITION BY aspect ORDER BY net_sentiment DESC,"
        " observation_count DESC, LOWER(entity_name), entity_id) AS top_rank,"
        " ROW_NUMBER() OVER (PARTITION BY aspect ORDER BY net_sentiment ASC,"
        " observation_count DESC, LOWER(entity_name), entity_id) AS bottom_rank"
        " FROM branch_aspect_scores"
        ") SELECT top.aspect, top.entity_id AS strongest_entity_id,"
        " top.entity_name AS strongest_branch, top.net_sentiment AS strongest_net,"
        " bottom.entity_id AS weakest_entity_id,"
        " bottom.entity_name AS weakest_branch, bottom.net_sentiment AS weakest_net,"
        " ROUND(top.net_sentiment - bottom.net_sentiment, 4) AS sentiment_gap"
        " FROM ranked top JOIN ranked bottom ON bottom.aspect = top.aspect"
        " WHERE top.top_rank = 1 AND bottom.bottom_rank = 1"
        " AND top.entity_id <> bottom.entity_id"
        " AND ABS(top.net_sentiment - bottom.net_sentiment) >= 0.10"
        " ORDER BY sentiment_gap DESC, top.aspect LIMIT 10"
    )
    explanation = (
        f"These are the largest branch-level aspect gaps within "
        f"{_brand_label(brand_name)}. Each branch-aspect cell has at least five "
        "observations, and only gaps of 0.10 or more are shown."
    )
    return (
        sql,
        _translate(explanation, language),
        ChatChartSpec(type="bar", x_key="aspect", y_keys=["sentiment_gap"]),
    )


def _raw_review_route(
    branch_name: str,
    language: str,
) -> tuple[str, str, None]:
    branch_sql = _sql_string_literal(branch_name)
    sql = (
        "SELECT e.entity_id, e.entity_name, r.feedback_id, r.feedback_timestamp,"
        " r.raw_text, r.aspect_category AS aspect, r.sentiment_label AS sentiment,"
        " r.confidence_score AS confidence"
        " FROM fact_review_absa_results r"
        " JOIN dim_entities e ON e.entity_id = r.entity_id"
        f" WHERE e.platform = 'foodpanda' AND LOWER(e.entity_name) = LOWER({branch_sql})"
        " ORDER BY r.feedback_timestamp DESC NULLS LAST, r.feedback_id,"
        " r.aspect_category LIMIT 50"
    )
    explanation = (
        f"These are the latest aspect-level review observations supporting the "
        f"result for {branch_name}."
    )
    return sql, _translate(explanation, language), None


def _brand_label(value: str) -> str:
    return value.upper() if len(value) <= 4 else value.title()


def _keyword_route(
    routing_text: str, language: str
) -> tuple[str, str, ChatChartSpec | None] | None:
    branch_brand = _branch_brand_filter(routing_text)
    raw_review_request = bool(
        re.search(r"\breviews?\b", routing_text)
        and re.search(r"\b(raw|support|supporting|evidence)\b", routing_text)
        and re.search(r"\bbranch\b", routing_text)
    )
    aspect_gap_request = "aspect" in routing_text and re.search(
        r"\b(gap|gaps|difference|differences)\b", routing_text
    )
    branch_performance_request = bool(
        re.search(r"\bbranch(?:es)?\b", routing_text)
        and re.search(
            r"\b(best|worst|perform|performance|rank|ranking|eligible)\b",
            routing_text,
        )
    )
    branch_improvement_request = bool(
        re.search(r"\bbranch(?:es)?\b", routing_text)
        and re.search(r"\b(improve|improved|improvement)\b", routing_text)
        and re.search(r"\b(previous|prior|compared|versus|vs)\b", routing_text)
    )
    high_volume_below_average_request = bool(
        (
            re.search(r"\bbranch(?:es)?\b", routing_text)
            and re.search(r"\b(many|high|large)\b", routing_text)
            and re.search(r"\breviews?\b", routing_text)
            and re.search(r"\bbelow[- ]average\b", routing_text)
            and "sentiment" in routing_text
        )
        or (
            "ဆိုင်ခွဲ" in routing_text
            and "review" in routing_text
            and "sentiment" in routing_text
            and "ပျမ်းမျှအောက်" in routing_text
        )
    )

    if raw_review_request:
        branch_name = _raw_review_branch_filter(routing_text)
        if not branch_name:
            return None
        return _raw_review_route(branch_name, language)
    if aspect_gap_request:
        brand_name = _aspect_gap_brand_filter(routing_text)
        if not brand_name:
            return None
        return _aspect_gap_route(brand_name, language)
    if branch_improvement_request:
        return _branch_improvement_route(language)
    if high_volume_below_average_request:
        return _high_volume_below_average_route(language)
    if branch_performance_request:
        return _branch_performance_route(branch_brand, language)
    if "aspect" in routing_text:
        sql = (
            "SELECT aspect_category AS aspect, sentiment_label AS sentiment, "
            "count, avg_confidence FROM v_aspect_breakdown "
            "ORDER BY count DESC LIMIT 20"
        )
        explanation = (
            "Here are the most frequently detected aspect and sentiment pairs."
        )
        chart = ChatChartSpec(type="bar", x_key="aspect", y_keys=["count"])
    elif "trend" in routing_text or "over time" in routing_text:
        sql = (
            "SELECT feedback_date AS date, SUM(total_reviews)::int AS total_reviews, "
            "SUM(positive_count)::int AS positive_count, "
            "SUM(negative_count)::int AS negative_count, "
            "SUM(neutral_count)::int AS neutral_count "
            "FROM v_sentiment_daily_trends "
            "WHERE feedback_date >= CURRENT_DATE - INTERVAL '30 days' "
            "GROUP BY feedback_date ORDER BY feedback_date LIMIT 100"
        )
        explanation = "This is the daily sentiment trend for the last 30 days."
        chart = ChatChartSpec(
            type="line",
            x_key="date",
            y_keys=["positive_count", "negative_count", "neutral_count"],
        )
    elif "negative" in routing_text and (
        "most" in routing_text
        or "highest" in routing_text
        or "worst" in routing_text
    ):
        if branch_brand:
            brand_sql = _sql_string_literal(branch_brand)
            sql = (
                "SELECT overview.entity_id, overview.entity_name, overview.platform, "
                "overview.total_reviews, overview.negative_count, overview.negative_ratio "
                "FROM v_entity_sentiment_overview overview "
                "JOIN bridge_brand_branches bridge "
                "ON bridge.entity_id = overview.entity_id "
                "JOIN dim_brands brand ON brand.brand_id = bridge.brand_id "
                f"WHERE LOWER(brand.brand_name) = LOWER({brand_sql}) "
                "ORDER BY overview.negative_ratio DESC NULLS LAST, "
                "overview.total_reviews DESC LIMIT 10"
            )
            explanation = (
                f"{_brand_label(branch_brand)} branches are ranked by negative-review "
                "ratio, with review volume used as the tie-breaker."
            )
        else:
            sql = (
                "SELECT entity_id, entity_name, platform, total_reviews, negative_count, "
                "negative_ratio FROM v_entity_sentiment_overview "
                "ORDER BY negative_ratio DESC NULLS LAST, total_reviews DESC LIMIT 10"
            )
            explanation = (
                "Entities are ranked by negative-review ratio, with review volume "
                "used as the tie-breaker."
            )
        chart = ChatChartSpec(
            type="bar", x_key="entity_name", y_keys=["negative_ratio"]
        )
    elif "positive" in routing_text and (
        "most" in routing_text
        or "highest" in routing_text
        or "best" in routing_text
    ):
        if branch_brand:
            brand_sql = _sql_string_literal(branch_brand)
            sql = (
                "SELECT overview.entity_id, overview.entity_name, overview.platform, "
                "overview.total_reviews, overview.positive_count, overview.positive_ratio "
                "FROM v_entity_sentiment_overview overview "
                "JOIN bridge_brand_branches bridge "
                "ON bridge.entity_id = overview.entity_id "
                "JOIN dim_brands brand ON brand.brand_id = bridge.brand_id "
                f"WHERE LOWER(brand.brand_name) = LOWER({brand_sql}) "
                "ORDER BY overview.positive_ratio DESC NULLS LAST, "
                "overview.total_reviews DESC LIMIT 10"
            )
            explanation = (
                f"{_brand_label(branch_brand)} branches are ranked by positive-review "
                "ratio, with review volume used as the tie-breaker."
            )
        else:
            sql = (
                "SELECT entity_id, entity_name, platform, total_reviews, positive_count, "
                "positive_ratio FROM v_entity_sentiment_overview "
                "ORDER BY positive_ratio DESC NULLS LAST, total_reviews DESC LIMIT 10"
            )
            explanation = (
                "Entities are ranked by positive-review ratio, with review volume "
                "used as the tie-breaker."
            )
        chart = ChatChartSpec(
            type="bar", x_key="entity_name", y_keys=["positive_ratio"]
        )
    elif "schema" in routing_text or "database structure" in routing_text:
        sql = (
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name IN "
            "('dim_entities', 'dim_brands', 'bridge_brand_branches', "
            "'fact_review_absa_results') "
            "ORDER BY table_name, ordinal_position LIMIT 100"
        )
        explanation = (
            "The data analyst receives a restricted schema map containing these "
            "analytics tables and columns."
        )
        chart = None
    elif re.search(r"\b(how many|count|total)\b", routing_text) and re.search(
        r"\breviews?\b", routing_text
    ):
        sql = (
            "SELECT COUNT(DISTINCT (entity_id, feedback_id))::int AS total_reviews "
            "FROM fact_review_absa_results"
        )
        explanation = "This is the total number of distinct reviews in the dataset."
        chart = None
    elif re.search(r"\b(how many|count|total)\b", routing_text) and re.search(
        r"\bentities\b|\bshops?\b", routing_text
    ):
        sql = (
            "SELECT COUNT(*)::int AS total_entities FROM dim_entities "
            "WHERE platform = 'foodpanda'"
        )
        explanation = "This is the total number of entities in the dataset."
        chart = None
    elif re.search(r"\b(how many|count|total)\b", routing_text) and re.search(
        r"\bbrands?\b", routing_text
    ):
        sql = "SELECT COUNT(*)::int AS total_brands FROM dim_brands"
        explanation = "This is the total number of mapped brands in the dataset."
        chart = None
    elif (
        "sentiment overview" in routing_text
        or "compare entities" in routing_text
        or "compare shops" in routing_text
        or "compare all branches" in routing_text
        or "all entities" in routing_text
    ):
        sql = (
            "SELECT entity_id, entity_name, platform, total_reviews, "
            "positive_count, negative_count, neutral_count, positive_ratio, "
            "negative_ratio FROM v_entity_sentiment_overview "
            "ORDER BY total_reviews DESC LIMIT 20"
        )
        explanation = "Here is the current sentiment overview by entity."
        chart = ChatChartSpec(
            type="bar", x_key="entity_name", y_keys=["positive_ratio", "negative_ratio"]
        )
    else:
        return None

    return sql, _translate(explanation, language), chart


async def _llm_query_plan(
    question: str, language: str
) -> tuple[str, str, ChatChartSpec | None] | None:
    global _GENAI_CLIENT, _GENAI_CLIENT_CONFIG
    global _LLM_UNAVAILABLE_UNTIL

    if not settings.GOOGLE_API_KEY:
        return None
    now = time.monotonic()
    cache_key = (question, language)
    cached_plan = _PLAN_CACHE.get(cache_key)
    if cached_plan and cached_plan[0] > now:
        return cached_plan[1]
    if now < _LLM_UNAVAILABLE_UNTIL:
        _LAST_LLM_ERROR.set(
            "The planner is temporarily unavailable. Please try again shortly."
        )
        return None

    try:
        from google import genai
        from google.genai import types

        timeout_ms = max(1, round(settings.GOOGLE_TIMEOUT_SECONDS * 1000))
        models = settings.google_models
        attempts = max(1, settings.GOOGLE_RETRY_ATTEMPTS, len(models))
        client_config = (tuple(models), timeout_ms, attempts)
        sql: str | None = None
        for attempt in range(attempts):
            client = None
            model = models[min(attempt, len(models) - 1)]
            try:
                # A fresh client per attempt prevents a proxy/VPN disconnect from
                # poisoning every later request through a stale HTTP connection pool.
                client = genai.Client(
                    api_key=settings.GOOGLE_API_KEY,
                    http_options=types.HttpOptions(
                        timeout=timeout_ms,
                        retry_options=types.HttpRetryOptions(attempts=1),
                        async_client_args=(
                            {"proxy": settings.GOOGLE_PROXY_URL}
                            if settings.GOOGLE_PROXY_URL
                            else None
                        ),
                    ),
                )
                _GENAI_CLIENT = client
                _GENAI_CLIENT_CONFIG = client_config
                request = client.aio.models.generate_content(
                    model=model,
                    contents=question,
                    config=types.GenerateContentConfig(
                        system_instruction=_build_system_prompt(),
                        max_output_tokens=max(
                            512, settings.GOOGLE_MAX_OUTPUT_TOKENS
                        ),
                        thinking_config=types.ThinkingConfig(
                            thinking_level="minimal"
                        ),
                    ),
                )
                response = await asyncio.wait_for(
                    request,
                    timeout=settings.GOOGLE_TIMEOUT_SECONDS + 2,
                )

                finish_reason = None
                if response.candidates:
                    finish_reason = response.candidates[0].finish_reason
                finish_value = str(
                    getattr(finish_reason, "value", finish_reason)
                ).upper()
                if "MAX_TOKENS" in finish_value:
                    raise PlannerOutputError(
                        "Planner response reached the output token limit"
                    )

                sql = (response.text or "").strip()
                sql = re.sub(
                    r"^```sql\s*|^```\s*|```$", "", sql, flags=re.MULTILINE
                ).strip()
                sql = validate_readonly_sql(sql)
                validate_question_scope(question, sql)
                break
            except Exception as attempt_error:
                if attempt + 1 >= attempts or not _retryable_planner_error(
                    attempt_error
                ):
                    raise
                logger.warning(
                    "Gemini planner attempt %s/%s with %s failed (%s); retrying with a fresh connection",
                    attempt + 1,
                    attempts,
                    model,
                    type(attempt_error).__name__,
                )
                await asyncio.sleep(0.25 * (attempt + 1))
            finally:
                if client is not None:
                    try:
                        await client.aio.aclose()
                    except Exception:
                        logger.debug("Gemini async client close failed", exc_info=True)
                if _GENAI_CLIENT is client:
                    _GENAI_CLIENT = None
                    _GENAI_CLIENT_CONFIG = None

        if sql is None:
            raise PlannerOutputError("Planner returned no SQL")
        _LAST_LLM_ERROR.set(None)
        _LLM_UNAVAILABLE_UNTIL = 0.0
        plan = (
            sql,
            _translate("Here are the results for your query.", language),
            None,
        )
        if settings.CHAT_PLAN_CACHE_SECONDS > 0:
            if len(_PLAN_CACHE) >= _MAX_CACHED_PLANS:
                oldest_key = min(_PLAN_CACHE, key=lambda key: _PLAN_CACHE[key][0])
                _PLAN_CACHE.pop(oldest_key, None)
            _PLAN_CACHE[cache_key] = (
                now + settings.CHAT_PLAN_CACHE_SECONDS,
                plan,
            )
        return plan
    except Exception as exc:
        raw_error = str(exc) or type(exc).__name__
        _LAST_LLM_ERROR.set(_public_llm_error(exc))
        if "location is not supported" in raw_error.lower():
            _LLM_UNAVAILABLE_UNTIL = time.monotonic() + 15
        logger.warning("Gemini LLM query plan failed: %s", raw_error)
        return None


async def _repair_llm_query_plan(
    question: str,
    failed_sql: str,
    database_error: str,
    language: str,
) -> tuple[str, str, ChatChartSpec | None] | None:
    """Ask the planner once for corrected SQL after a PostgreSQL planning error."""
    repair_request = (
        f"Original question: {question}\n\n"
        "The previous SQL was read-only but PostgreSQL rejected it. Correct the SQL "
        "while preserving the original question and every filter.\n\n"
        f"Previous SQL:\n{failed_sql}\n\n"
        f"PostgreSQL error:\n{database_error}\n\n"
        "Return only the complete corrected SELECT query."
    )
    return await _llm_query_plan(repair_request, language)


async def query_data(
    question: str,
    *,
    conversation_id: str | None = None,
    language: str = "en",
    history: list[ChatHistoryMessage] | None = None,
) -> ChatResponse:
    """Answer analytics questions with LLM-generated, validated read-only SQL."""
    history = history or []
    normalized = " ".join(question.lower().split())
    message_id = str(uuid4())

    routing_text = normalized
    previous_questions = [
        item.question for item in history if item.role == "user" and item.question
    ]
    waiting_for_detail = bool(
        history
        and history[-1].role == "assistant"
        and history[-1].response
        and history[-1].response.clarification_question
    )
    if previous_questions and (
        waiting_for_detail
        or any(
            word in normalized.split() for word in {"it", "them", "those", "more"}
        )
    ):
        routing_text = f"{previous_questions[-1]} for {normalized}"

    clarification = _clarification(routing_text, bool(history), language)
    if clarification:
        return ChatResponse(
            question=question,
            conversation_id=conversation_id,
            message_id=message_id,
            language=language,
            clarification_question=clarification,
            explanation=clarification,
        )

    # Deterministic routes answer common product questions immediately and keep
    # benchmark semantics stable. The external planner handles only the long tail.
    result = _keyword_route(routing_text, language)
    planned_by_llm = False
    if result is None:
        planned_by_llm = True
        _LAST_LLM_ERROR.set(None)
        result = await _llm_query_plan(routing_text, language)

    if result is None:
        llm_error = _LAST_LLM_ERROR.get()
        if settings.GOOGLE_API_KEY and llm_error:
            error = f"The AI query planner is unavailable: {llm_error}"
        else:
            error = (
                "I can answer questions about aspects, trends, sentiment rankings, "
                "and branch review sentiment. For other questions, configure GOOGLE_API_KEY in "
                "your .env file to enable AI-powered SQL generation."
            )
        return ChatResponse(
            question=question,
            conversation_id=conversation_id,
            message_id=message_id,
            language=language,
            error=error,
        )

    sql, explanation, chart = result
    try:
        results = await _execute_readonly(sql)
    except ChatExecutionError as exc:
        if planned_by_llm and exc.recoverable_plan_error:
            repaired = await _repair_llm_query_plan(
                routing_text,
                sql,
                exc.internal_reason,
                language,
            )
            if repaired is not None and repaired[0] != sql:
                sql, explanation, chart = repaired
                try:
                    results = await _execute_readonly(sql)
                except ChatExecutionError as repaired_error:
                    exc = repaired_error
                else:
                    exc = None
            if exc is not None:
                return ChatResponse(
                    question=question,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    language=language,
                    error=(
                        "The generated query could not be corrected automatically. "
                        "Please rephrase the question with a specific metric or period."
                    ),
                )
        else:
            return ChatResponse(
                question=question,
                conversation_id=conversation_id,
                message_id=message_id,
                language=language,
                error=str(exc),
            )
    if results is None:
        return ChatResponse(
            question=question,
            conversation_id=conversation_id,
            message_id=message_id,
            language=language,
            error="The analytics query completed without a readable result.",
        )
    actions = [
        ChatAction(action="pin", label="Pin to Dashboard"),
        ChatAction(action="export_csv", label="Export CSV"),
        ChatAction(action="view_raw_reviews", label="View Raw Reviews"),
    ]
    return ChatResponse(
        question=question,
        sql=sql,
        results=results,
        explanation=explanation,
        conversation_id=conversation_id,
        message_id=message_id,
        language=language,
        chart=chart,
        actions=actions,
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _conversation(user_id: str, conversation_id: str | None) -> ChatConversation:
    user_conversations = _CONVERSATIONS[user_id]
    if conversation_id and conversation_id in user_conversations:
        return user_conversations[conversation_id]

    created_at = _now()
    new_conversation = ChatConversation(
        conversation_id=conversation_id or str(uuid4()),
        created_at=created_at,
        updated_at=created_at,
    )
    user_conversations[new_conversation.conversation_id] = new_conversation
    if len(user_conversations) > _MAX_CONVERSATIONS_PER_USER:
        oldest = min(user_conversations.values(), key=lambda item: item.updated_at)
        del user_conversations[oldest.conversation_id]
    return new_conversation


async def answer_question(body: ChatQuery, user_id: str) -> ChatResponse:
    conversation = _conversation(user_id, body.conversation_id)
    response = await query_data(
        body.question,
        conversation_id=conversation.conversation_id,
        language=body.language,
        history=conversation.messages,
    )
    created_at = _now()
    conversation.messages.extend(
        [
            ChatHistoryMessage(
                message_id=str(uuid4()),
                role="user",
                created_at=created_at,
                question=body.question,
            ),
            ChatHistoryMessage(
                message_id=response.message_id or str(uuid4()),
                role="assistant",
                created_at=created_at,
                response=response,
            ),
        ]
    )
    conversation.messages = conversation.messages[-_MAX_MESSAGES_PER_CONVERSATION:]
    conversation.updated_at = created_at
    return response


def get_history(user_id: str, conversation_id: str | None = None) -> ChatHistoryResponse:
    conversations = _CONVERSATIONS.get(user_id, {})
    if conversation_id:
        item = conversations.get(conversation_id)
        return ChatHistoryResponse(history=[item] if item else [])
    return ChatHistoryResponse(
        history=sorted(
            conversations.values(),
            key=lambda item: item.updated_at,
            reverse=True,
        )
    )


def clear_history(user_id: str, conversation_id: str | None = None) -> None:
    if conversation_id:
        _CONVERSATIONS.get(user_id, {}).pop(conversation_id, None)
    else:
        _CONVERSATIONS.pop(user_id, None)


async def stream_answer_events(
    body: ChatQuery, user_id: str
) -> AsyncIterator[dict[str, Any]]:
    """Yield bounded NDJSON events; errors remain machine-readable mid-stream."""
    conversation = _conversation(user_id, body.conversation_id)
    yield {
        "type": "meta",
        "conversation_id": conversation.conversation_id,
        "language": body.language,
    }
    yield {"type": "status", "message": "Generating read-only SQL from your question"}
    try:
        response = await answer_question(
            body.model_copy(update={"conversation_id": conversation.conversation_id}),
            user_id,
        )
        if response.error:
            yield {"type": "error", "error": response.error}
        elif response.clarification_question:
            yield {
                "type": "clarification",
                "question": response.clarification_question,
            }
        elif response.explanation:
            words = response.explanation.split()
            for index in range(0, len(words), 6):
                chunk = " ".join(words[index : index + 6])
                if index + 6 < len(words):
                    chunk += " "
                yield {"type": "explanation_delta", "delta": chunk}
                await asyncio.sleep(0)
        if not response.error:
            yield {"type": "response", "response": response.model_dump()}
        yield {"type": "done"}
    except Exception as exc:
        logger.exception("Unexpected Chat with Data stream failure")
        yield {
            "type": "error",
            "error": (
                str(exc)
                if isinstance(exc, ChatExecutionError)
                else "The analytics service could not answer this question. Please try again."
            ),
        }
        yield {"type": "done"}
