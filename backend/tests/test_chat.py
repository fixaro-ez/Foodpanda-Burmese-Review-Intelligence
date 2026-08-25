from __future__ import annotations

import unittest
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.models.chat import ChatHistoryMessage, ChatQuery, ChatResponse
from app.services import chat


class ReadOnlySQLTests(unittest.TestCase):
    def test_allows_select_and_read_only_cte(self):
        self.assertEqual(
            chat.validate_readonly_sql("SELECT * FROM v_entity_sentiment_overview;"),
            "SELECT * FROM v_entity_sentiment_overview",
        )
        self.assertEqual(
            chat.validate_readonly_sql(
                "WITH totals AS (SELECT count(*) AS n FROM dim_entities) "
                "SELECT n FROM totals"
            ),
            (
                "WITH totals AS (SELECT count(*) AS n FROM dim_entities) "
                "SELECT n FROM totals"
            ),
        )

    def test_rejects_writes_multi_statement_comments_and_row_locks(self):
        unsafe_queries = [
            "DELETE FROM dim_entities",
            "WITH changed AS (UPDATE dim_entities SET entity_name='x' RETURNING *) "
            "SELECT * FROM changed",
            "SELECT 1; DROP TABLE dim_entities",
            "SELECT * INTO copied_entities FROM dim_entities",
            "SELECT * FROM dim_entities FOR UPDATE",
            "/* hidden */ UPDATE dim_entities SET entity_name='x'",
            "SELECT pg_read_file('/etc/passwd')",
        ]
        for sql in unsafe_queries:
            with self.subTest(sql=sql), self.assertRaises(chat.UnsafeSQL):
                chat.validate_readonly_sql(sql)

    def test_rejects_truncated_sql_with_unbalanced_parentheses(self):
        with self.assertRaises(chat.UnsafeSQL):
            chat.validate_readonly_sql(
                "SELECT * FROM dim_entities WHERE entity_id IN (SELECT entity_id "
                "FROM fact_review_absa_results"
            )

    def test_keywords_inside_string_literals_do_not_become_statements(self):
        sql = "SELECT 'drop table dim_entities' AS harmless"
        self.assertEqual(chat.validate_readonly_sql(sql), sql)

    def test_rejects_relations_outside_the_analytics_allowlist(self):
        with self.assertRaises(chat.UnsafeSQL):
            chat.validate_readonly_sql("SELECT * FROM pg_catalog.pg_user")

    def test_branch_scope_rejects_unfiltered_generated_sql(self):
        question = "what branch of kfc has the most positive reviews"
        with self.assertRaises(chat.QueryScopeMismatch):
            chat.validate_question_scope(
                question,
                "SELECT * FROM v_entity_sentiment_overview",
            )

    def test_branch_scope_accepts_brand_bridge_query(self):
        chat.validate_question_scope(
            "what branch of kfc has the most positive reviews",
            "SELECT overview.* FROM v_entity_sentiment_overview overview "
            "JOIN bridge_brand_branches bridge "
            "ON bridge.entity_id = overview.entity_id "
            "JOIN dim_brands brand ON brand.brand_id = bridge.brand_id "
            "WHERE LOWER(brand.brand_name) = 'kfc'",
        )


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        chat._CONVERSATIONS.clear()

    async def _events(self, generator):
        return [event async for event in generator]

    async def test_stream_emits_layers_and_done(self):
        response = ChatResponse(
            question="show trends",
            explanation="Daily trend explanation",
            results=[{"date": "2026-07-31", "negative_count": 2}],
            sql="SELECT 1",
        )
        with patch.object(chat, "answer_question", new=AsyncMock(return_value=response)):
            events = await self._events(
                chat.stream_answer_events(
                    ChatQuery(question="show trends"), "user-1"
                )
            )

        event_types = [event["type"] for event in events]
        self.assertEqual(event_types[:2], ["meta", "status"])
        self.assertIn("explanation_delta", event_types)
        self.assertIn("response", event_types)
        self.assertEqual(event_types[-1], "done")

    async def test_stream_turns_backend_failure_into_error_event(self):
        with patch.object(
            chat,
            "answer_question",
            new=AsyncMock(side_effect=RuntimeError("database unavailable")),
        ):
            events = await self._events(
                chat.stream_answer_events(
                    ChatQuery(question="show trends"), "user-1"
                )
            )

        self.assertEqual(events[-2]["type"], "error")
        self.assertNotIn("database unavailable", events[-2]["error"])
        self.assertIn("could not answer", events[-2]["error"])
        self.assertEqual(events[-1], {"type": "done"})

    async def test_stream_surfaces_query_planner_error_instead_of_empty_result(self):
        response = ChatResponse(
            question="what is the current schema",
            error="The AI query planner is unavailable",
        )
        with patch.object(chat, "answer_question", new=AsyncMock(return_value=response)):
            events = await self._events(
                chat.stream_answer_events(
                    ChatQuery(question="what is the current schema"), "user-1"
                )
            )

        self.assertEqual(events[-2], {
            "type": "error",
            "error": "The AI query planner is unavailable",
        })
        self.assertNotIn("response", [event["type"] for event in events])
        self.assertEqual(events[-1], {"type": "done"})


class KeywordRouteTests(unittest.TestCase):
    def test_matches_known_patterns(self):
        result = chat._keyword_route("show me the aspect breakdown", "en")
        self.assertIsNotNone(result)
        sql, _, chart = result
        self.assertIn("v_aspect_breakdown", sql)
        self.assertEqual(chart.type, "bar")

        result = chat._keyword_route("what is the trend over time", "en")
        self.assertIsNotNone(result)
        self.assertIn("v_sentiment_daily_trends", result[0])

        result = chat._keyword_route("which entities have the most negative reviews", "en")
        self.assertIsNotNone(result)
        self.assertIn("negative_ratio", result[0])

        result = chat._keyword_route("show me the best positive entities", "en")
        self.assertIsNotNone(result)
        self.assertIn("positive_ratio", result[0])

        result = chat._keyword_route(
            "what branch of kfc has the most positive reviews", "en"
        )
        self.assertIsNotNone(result)
        self.assertIn("bridge_brand_branches", result[0])
        self.assertIn("LOWER('kfc')", result[0])
        self.assertIn("KFC branches", result[1])

        result = chat._keyword_route("how many reviews are there", "en")
        self.assertIsNotNone(result)
        self.assertIn("COUNT(DISTINCT", result[0])

        result = chat._keyword_route("compare entities", "en")
        self.assertIsNotNone(result)
        self.assertIn("v_entity_sentiment_overview", result[0])

        result = chat._keyword_route("how do you know the db schema", "en")
        self.assertIsNotNone(result)
        self.assertIn("information_schema.columns", result[0])

    def test_routes_starter_prompts_without_the_external_planner(self):
        performance = chat._keyword_route(
            "which eligible branches perform best and worst?", "en"
        )
        self.assertIsNotNone(performance)
        self.assertIn("COUNT(DISTINCT r.feedback_id)", performance[0])
        self.assertIn("net_sentiment", performance[0])
        self.assertNotIn("dim_brands", performance[0])

        scoped_performance = chat._keyword_route(
            "which kfc branches have the worst sentiment?", "en"
        )
        self.assertIsNotNone(scoped_performance)
        self.assertIn("bridge_brand_branches", scoped_performance[0])
        self.assertIn("LOWER('kfc')", scoped_performance[0])

        overview = chat._keyword_route("compare all branches", "en")
        self.assertIsNotNone(overview)
        self.assertIn("v_entity_sentiment_overview", overview[0])

    def test_routes_executive_branch_improvement_question(self):
        result = chat._keyword_route(
            "which branches have improved the most compared with the previous three months?",
            "en",
        )
        self.assertIsNotNone(result)
        sql, explanation, chart = result
        self.assertIn("sentiment_improvement", sql)
        self.assertIn("recent_review_count >= 10", sql)
        self.assertIn("previous_review_count >= 10", sql)
        self.assertIn("preceding three months", explanation)
        self.assertEqual(chart.y_keys, ["sentiment_improvement"])
        chat.validate_readonly_sql(sql)

    def test_routes_high_volume_below_average_question_in_both_languages(self):
        questions = (
            (
                "which branches receive many reviews but still have below-average "
                "customer sentiment?",
                "en",
            ),
            (
                "review အများကြီးရပေမယ့် customer sentiment က ပျမ်းမျှအောက်ရောက်နေတဲ့ "
                "ဆိုင်ခွဲတွေက ဘယ်ဆိုင်ခွဲတွေလဲ။",
                "my",
            ),
        )
        for question, language in questions:
            with self.subTest(language=language):
                result = chat._keyword_route(question, language)
                self.assertIsNotNone(result)
                sql, explanation, chart = result
                self.assertIn("benchmark_review_volume", sql)
                self.assertIn("benchmark_net_sentiment", sql)
                self.assertEqual(chart.y_keys, ["net_sentiment"])
                self.assertTrue(explanation)
                chat.validate_readonly_sql(sql)

    def test_generic_branch_words_are_not_misread_as_brand_names(self):
        for question in (
            "which eligible branches perform best and worst?",
            "show the reviews supporting a branch result",
            "which branches perform best?",
            "compare all branches",
        ):
            with self.subTest(question=question):
                self.assertIsNone(chat._branch_brand_filter(question))
        self.assertEqual(
            chat._branch_brand_filter("which kfc branches perform worst?"), "kfc"
        )

    def test_starter_drilldowns_request_the_missing_scope(self):
        self.assertIn(
            "Which brand",
            chat._clarification(
                "where are the largest aspect gaps within a brand?", False, "en"
            ),
        )
        self.assertIn(
            "Which exact branch",
            chat._clarification(
                "show the reviews supporting a branch result", False, "en"
            ),
        )

    def test_returns_none_for_unmatched(self):
        self.assertIsNone(chat._keyword_route("hello", "en"))
        self.assertIsNone(chat._keyword_route("show me raw reviews for KFC", "en"))

    def test_translate_for_burmese(self):
        result = chat._keyword_route("show aspect data", "my")
        self.assertIsNotNone(result)
        self.assertNotEqual(result[1], "Here are the most frequently detected aspect and sentiment pairs.")

    def test_provider_errors_are_safe_for_display(self):
        error = RuntimeError(
            "400 INVALID_ARGUMENT: Manually set deadline 6s is too short"
        )
        public = chat._public_llm_error(error)
        self.assertIn("timed out", public)
        self.assertNotIn("INVALID_ARGUMENT", public)

        class ReadTimeout(Exception):
            pass

        class ReadError(Exception):
            pass

        self.assertIn("timed out", chat._public_llm_error(ReadTimeout()))
        self.assertIn("interrupted", chat._public_llm_error(ReadError()))
        self.assertTrue(chat._retryable_planner_error(ReadError()))
        self.assertIn(
            "incomplete",
            chat._public_llm_error(chat.PlannerOutputError("MAX_TOKENS")),
        )

    def test_branch_brand_filter_escapes_quotes(self):
        result = chat._keyword_route(
            "what branch of kfc' OR 1=1 -- has the most positive reviews", "en"
        )
        self.assertIsNotNone(result)
        self.assertIn("LOWER('kfc'' OR 1=1')", result[0])
        chat.validate_readonly_sql(result[0])


class QueryDataFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        chat._CONVERSATIONS.clear()
        chat._QUERY_CACHE.clear()
        chat._PLAN_CACHE.clear()
        chat._LAST_LLM_ERROR.set(None)

    async def test_deterministic_route_precedes_llm_planner(self):
        planned = ("SELECT 1 AS planned", "generated", None)
        with (
            patch.object(chat, "_llm_query_plan", new=AsyncMock(return_value=planned)) as planner,
            patch.object(chat, "_execute_readonly", new=AsyncMock(return_value=[])),
        ):
            response = await chat.query_data("show aspect breakdown")
        planner.assert_not_awaited()
        self.assertIn("v_aspect_breakdown", response.sql)
        self.assertIsNone(response.error)

    async def test_executive_improvement_question_does_not_depend_on_provider(self):
        question = (
            "Which branches have improved the most compared with the previous "
            "three months?"
        )
        with (
            patch.object(chat, "_llm_query_plan", new=AsyncMock()) as planner,
            patch.object(chat, "_execute_readonly", new=AsyncMock(return_value=[])),
        ):
            response = await chat.query_data(question)
        planner.assert_not_awaited()
        self.assertIn("sentiment_improvement", response.sql)
        self.assertIsNone(response.error)

    async def test_high_volume_question_does_not_depend_on_provider(self):
        questions = (
            (
                "Which branches receive many reviews but still have below-average "
                "customer sentiment?",
                "en",
            ),
            (
                "Review အများကြီးရပေမယ့် customer sentiment က ပျမ်းမျှအောက်ရောက်နေတဲ့ "
                "ဆိုင်ခွဲတွေက ဘယ်ဆိုင်ခွဲတွေလဲ။",
                "my",
            ),
        )
        for question, language in questions:
            with (
                self.subTest(language=language),
                patch.object(chat, "_llm_query_plan", new=AsyncMock()) as planner,
                patch.object(chat, "_execute_readonly", new=AsyncMock(return_value=[])),
            ):
                response = await chat.query_data(question, language=language)
            planner.assert_not_awaited()
            self.assertIn("benchmark_net_sentiment", response.sql)
            self.assertIsNone(response.error)

    async def test_error_when_no_api_key_and_no_keyword_match(self):
        with (
            patch.object(chat.settings, "GOOGLE_API_KEY", ""),
            patch.object(chat.settings, "CHAT_TEMPLATE_FALLBACK", False),
        ):
            response = await chat.query_data("find the median review confidence")
        self.assertIsNone(response.sql)
        self.assertIsNotNone(response.error)
        self.assertIn("GOOGLE_API_KEY", response.error)

    async def test_known_route_works_without_api_key_or_fallback_flag(self):
        with (
            patch.object(chat.settings, "GOOGLE_API_KEY", ""),
            patch.object(chat.settings, "CHAT_TEMPLATE_FALLBACK", False),
            patch.object(chat, "_llm_query_plan", new=AsyncMock()) as planner,
            patch.object(chat, "_execute_readonly", new=AsyncMock(return_value=[])),
        ):
            response = await chat.query_data("how many brands are there")
        self.assertIn("dim_brands", response.sql)
        planner.assert_not_awaited()

    async def test_clarification_followup_preserves_supplied_brand(self):
        history = [
            ChatHistoryMessage(
                message_id="user-1",
                role="user",
                created_at="2026-08-24T00:00:00Z",
                question="Where are the largest aspect gaps within a brand?",
            ),
            ChatHistoryMessage(
                message_id="assistant-1",
                role="assistant",
                created_at="2026-08-24T00:00:01Z",
                response=ChatResponse(
                    question="Where are the largest aspect gaps within a brand?",
                    clarification_question="Which brand?",
                ),
            ),
        ]
        with (
            patch.object(chat, "_llm_query_plan", new=AsyncMock()) as planner,
            patch.object(chat, "_execute_readonly", new=AsyncMock(return_value=[])),
        ):
            response = await chat.query_data("KFC", history=history)
        self.assertIn("lower('kfc')", response.sql.lower())
        self.assertIn("sentiment_gap", response.sql)
        planner.assert_not_awaited()

    def test_text_to_sql_prompt_requires_brand_branch_scope(self):
        prompt = chat._build_system_prompt()
        self.assertIn("bridge_brand_branches", prompt)
        self.assertIn("Do not rank unrelated entities", prompt)
        self.assertIn("Never silently drop a requested filter", prompt)

    async def test_llm_fallback_returns_sql_on_success(self):
        fake_result = ("SELECT count(*) FROM dim_entities", "results", None)
        with (
            patch.object(chat.settings, "GOOGLE_API_KEY", "fake-key"),
            patch.object(chat, "_llm_query_plan", new=AsyncMock(return_value=fake_result)),
            patch.object(chat, "_execute_readonly", new=AsyncMock(return_value=[{"count": 42}])),
        ):
            response = await chat.query_data("find the median review confidence")
        self.assertEqual(response.sql, "SELECT count(*) FROM dim_entities")
        self.assertEqual(response.results, [{"count": 42}])
        self.assertIsNone(response.error)

    async def test_readonly_query_uses_fresh_cache_entry(self):
        chat._QUERY_CACHE["SELECT 1 AS value"] = (
            time.monotonic() + 10,
            ({"value": 1},),
        )
        with patch.object(chat, "get_pool", new=AsyncMock()) as get_pool:
            rows = await chat._execute_readonly("SELECT 1 AS value")
        self.assertEqual(rows, [{"value": 1}])
        get_pool.assert_not_awaited()

    async def test_readonly_query_is_server_capped(self):
        recorded: dict[str, str] = {}

        class AsyncContext:
            def __init__(self, value=None):
                self.value = value

            async def __aenter__(self):
                return self.value

            async def __aexit__(self, exc_type, exc, traceback):
                return False

        class Connection:
            def transaction(self, *, readonly):
                self.readonly = readonly
                return AsyncContext()

            async def fetch(self, sql, *, timeout):
                recorded["sql"] = sql
                recorded["timeout"] = str(timeout)
                return [{"value": 1}]

        connection = Connection()

        class Pool:
            def acquire(self):
                return AsyncContext(connection)

        with patch.object(chat, "get_pool", new=AsyncMock(return_value=Pool())):
            rows = await chat._execute_readonly("SELECT 1 AS value")
        self.assertEqual(rows, [{"value": 1}])
        self.assertTrue(recorded["sql"].startswith("SELECT * FROM (SELECT 1"))
        self.assertTrue(recorded["sql"].endswith("LIMIT 100"))
        self.assertTrue(connection.readonly)

    async def test_database_errors_return_safe_chat_response(self):
        with patch.object(
            chat,
            "_execute_readonly",
            new=AsyncMock(
                side_effect=chat.ChatExecutionError(
                    "The analytics database could not complete the query. Please try again."
                )
            ),
        ):
            response = await chat.query_data("how many brands are there")
        self.assertIsNone(response.sql)
        self.assertIn("analytics database", response.error)

    async def test_invalid_llm_sql_is_repaired_once(self):
        initial = ("SELECT missing_column FROM dim_entities", "initial", None)
        repaired = ("SELECT entity_id FROM dim_entities LIMIT 5", "repaired", None)
        execution_error = chat.ChatExecutionError(
            "The analytics database could not complete the query. Please try again.",
            internal_reason="UndefinedColumnError: column missing_column does not exist",
            recoverable_plan_error=True,
        )
        with (
            patch.object(
                chat,
                "_llm_query_plan",
                new=AsyncMock(side_effect=[initial, repaired]),
            ) as planner,
            patch.object(
                chat,
                "_execute_readonly",
                new=AsyncMock(side_effect=[execution_error, [{"entity_id": 26}]]),
            ) as execute,
        ):
            response = await chat.query_data("find an unusual branch metric")

        self.assertEqual(planner.await_count, 2)
        self.assertEqual(execute.await_count, 2)
        self.assertEqual(response.sql, repaired[0])
        self.assertEqual(response.results, [{"entity_id": 26}])
        self.assertIsNone(response.error)

    async def test_llm_plan_uses_fresh_cache_entry(self):
        key = ("find the median review confidence", "en")
        cached = ("SELECT 1", "cached result", None)
        chat._PLAN_CACHE[key] = (time.monotonic() + 10, cached)
        with patch.object(chat.settings, "GOOGLE_API_KEY", "fake-key"):
            result = await chat._llm_query_plan(*key)
        self.assertEqual(result, cached)

    async def test_planner_transport_retry_uses_a_fresh_client(self):
        clients = []
        requested_models = []

        class FakeAsyncClient:
            def __init__(self, call_number):
                self.call_number = call_number
                self.models = self
                self.closed = False

            async def generate_content(self, **kwargs):
                requested_models.append(kwargs["model"])
                if self.call_number == 1:
                    raise RuntimeError("Server disconnected without sending a response")
                return SimpleNamespace(
                    text="SELECT entity_id FROM dim_entities LIMIT 1",
                    candidates=[SimpleNamespace(finish_reason="STOP")],
                )

            async def aclose(self):
                self.closed = True

        class FakeClient:
            def __init__(self, **kwargs):
                self.aio = FakeAsyncClient(len(clients) + 1)
                clients.append(self)

        with (
            patch.object(chat.settings, "GOOGLE_API_KEY", "fake-key"),
            patch.object(chat.settings, "GOOGLE_RETRY_ATTEMPTS", 2),
            patch.object(
                chat.settings,
                "GOOGLE_FALLBACK_MODELS",
                "gemini-3.1-flash-lite",
            ),
            patch("google.genai.Client", side_effect=FakeClient),
            patch.object(chat.asyncio, "sleep", new=AsyncMock()),
        ):
            result = await chat._llm_query_plan("find a branch anomaly", "en")

        self.assertIsNotNone(result)
        self.assertEqual(len(clients), 2)
        self.assertIsNot(clients[0], clients[1])
        self.assertTrue(all(client.aio.closed for client in clients))
        self.assertEqual(
            requested_models,
            [chat.settings.GOOGLE_MODEL, "gemini-3.1-flash-lite"],
        )

    async def test_planner_cooldown_returns_an_actionable_error(self):
        with (
            patch.object(chat.settings, "GOOGLE_API_KEY", "fake-key"),
            patch.object(chat, "_LLM_UNAVAILABLE_UNTIL", time.monotonic() + 10),
        ):
            response = await chat.query_data("find the median review confidence")
        self.assertIsNone(response.sql)
        self.assertIn("temporarily unavailable", response.error)
        self.assertNotIn("configure GOOGLE_API_KEY", response.error)


if __name__ == "__main__":
    unittest.main()
