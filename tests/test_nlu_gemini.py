import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from adapters import nlu_gemini
from contract import llm_cache
from core.types import MenuCandidate, Operation, ParseContext
from contract.llm_cache import CacheMiss


class GeminiAdapterTests(unittest.TestCase):
    def setUp(self):
        self.old_call = nlu_gemini._call_gemini
        self.old_generate = nlu_gemini.generate_json
        self.old_mode = os.environ.get("ORDER_BOT_LLM_CACHE")
        self.old_file = os.environ.get("ORDER_BOT_LLM_CACHE_FILE")
        self.old_interval = os.environ.get("GEMINI_MIN_INTERVAL_SECONDS")
        self.old_last_request_started = nlu_gemini._LAST_REQUEST_STARTED
        llm_cache._loaded.clear()

    def tearDown(self):
        nlu_gemini._call_gemini = self.old_call
        nlu_gemini.generate_json = self.old_generate
        nlu_gemini._LAST_REQUEST_STARTED = self.old_last_request_started
        llm_cache._loaded.clear()
        if self.old_mode is None:
            os.environ.pop("ORDER_BOT_LLM_CACHE", None)
        else:
            os.environ["ORDER_BOT_LLM_CACHE"] = self.old_mode
        if self.old_file is None:
            os.environ.pop("ORDER_BOT_LLM_CACHE_FILE", None)
        else:
            os.environ["ORDER_BOT_LLM_CACHE_FILE"] = self.old_file
        if self.old_interval is None:
            os.environ.pop("GEMINI_MIN_INTERVAL_SECONDS", None)
        else:
            os.environ["GEMINI_MIN_INTERVAL_SECONDS"] = self.old_interval

    def test_live_request_pacer_enforces_configured_start_interval(self):
        clock = [100.0]
        sleeps = []

        def fake_sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        with patch.dict(os.environ, {"GEMINI_MIN_INTERVAL_SECONDS": "4"}):
            with patch.object(nlu_gemini.time, "monotonic", side_effect=lambda: clock[0]):
                with patch.object(nlu_gemini.time, "sleep", side_effect=fake_sleep):
                    nlu_gemini._LAST_REQUEST_STARTED = None
                    nlu_gemini._pace_request()
                    clock[0] = 101.5
                    nlu_gemini._pace_request()

        self.assertEqual(sleeps, [2.5])

    def test_generate_json_passes_payload_and_parses(self):
        seen = {}

        def fake_call(system, payload, model):
            seen.update(system=system, payload=json.loads(payload), model=model)
            return '{"operations": []}'

        nlu_gemini._call_gemini = fake_call
        os.environ["ORDER_BOT_LLM_CACHE"] = "off"
        result = nlu_gemini.generate_json(
            "我要珍奶",
            system_instruction="Return the agreed schema as JSON.",
            context={"recent_order_count": 1},
            menu_candidates=[{"id": "CH02", "name": "珍珠奶茶"}],
            model="test-model",
        )
        self.assertEqual(result, {"operations": []})
        self.assertEqual(seen["payload"]["message"], "我要珍奶")
        self.assertEqual(seen["payload"]["menu_candidates"][0]["id"], "CH02")
        self.assertEqual(seen["model"], "test-model")

    def test_rejects_invalid_or_non_object_json(self):
        os.environ["ORDER_BOT_LLM_CACHE"] = "off"
        for raw in ("not json", "[]", "null", '"text"'):
            with self.subTest(raw=raw):
                nlu_gemini._call_gemini = lambda *_: raw
                with self.assertRaises(nlu_gemini.NLUAdapterError):
                    nlu_gemini.generate_json("message", system_instruction="schema")

    def test_record_and_replay(self):
        calls = []
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_file = Path(temp_dir) / "llm_cache.jsonl"
            os.environ["ORDER_BOT_LLM_CACHE_FILE"] = str(cache_file)
            os.environ["ORDER_BOT_LLM_CACHE"] = "record"
            nlu_gemini._call_gemini = lambda *_: calls.append(1) or '{"ok": true}'
            self.assertEqual(nlu_gemini.generate_json("hi", system_instruction="schema"), {"ok": True})

            os.environ["ORDER_BOT_LLM_CACHE"] = "replay"
            llm_cache._loaded.clear()
            nlu_gemini._call_gemini = lambda *_: self.fail("replay called Gemini")
            self.assertEqual(nlu_gemini.generate_json("hi", system_instruction="schema"), {"ok": True})
            self.assertEqual(len(calls), 1)

    def test_cache_miss_is_not_wrapped(self):
        os.environ["ORDER_BOT_LLM_CACHE"] = "replay"
        with self.assertRaises(CacheMiss):
            nlu_gemini.generate_json("uncached", system_instruction="schema")

    def test_gemini_nlu_implements_port_and_returns_operation(self):
        candidate = MenuCandidate("TE03", "四季春青茶", ("四季春",))
        nlu_gemini.generate_json = lambda *args, **kwargs: {
            "operations": [{
                "type": "add", "person": None, "item_query": "四季春青茶",
                "item_id": "TE03", "size": "L", "sugar": "半糖",
                "ice": "少冰", "qty": 1,
            }]
        }
        operations = nlu_gemini.GeminiNLU().parse_message("大杯四季春", ParseContext(author="Amy"), [candidate])
        self.assertEqual(len(operations), 1)
        self.assertIsInstance(operations[0], Operation)
        self.assertEqual(operations[0].item_id, "TE03")
        self.assertEqual(operations[0].type, "add")

    def test_nlu_rejects_item_outside_menu_candidates(self):
        nlu_gemini.generate_json = lambda *args, **kwargs: {
            "operations": [{"type": "add", "item_id": "FAKE", "size": "L", "qty": 1}]
        }
        self.assertEqual(
            nlu_gemini.GeminiNLU().parse_message("飲料", ParseContext(author="Amy"), [MenuCandidate("TE03", "四季春青茶")]),
            [],
        )

    def test_nlu_returns_empty_for_non_order_or_bad_schema(self):
        nlu_gemini.generate_json = lambda *args, **kwargs: {"unexpected": []}
        self.assertEqual(nlu_gemini.GeminiNLU().parse_message("聊天", ParseContext(author="Amy"), []), [])

    def test_ambiguous_copy_target_is_preserved_for_core_clarification(self):
        nlu_gemini.generate_json = lambda *args, **kwargs: {
            "operations": [{
                "type": "copy", "person": None, "source_person": "Amy",
                "target": None, "qty": 1,
            }]
        }
        ops = nlu_gemini.GeminiNLU().parse_message(
            "跟 Amy 一樣", ParseContext(author="Ben"), [MenuCandidate("TE03", "四季春青茶")]
        )
        self.assertEqual(len(ops), 1)
        self.assertEqual(ops[0].type, "copy")
        self.assertIsNone(ops[0].target)

    def test_update_keeps_only_explicit_fields(self):
        nlu_gemini.generate_json = lambda *args, **kwargs: {
            "operations": [{
                "type": "update", "target": "order-001",
                "fields": {"size": "L"},
            }]
        }
        ops = nlu_gemini.GeminiNLU().parse_message("改大杯", ParseContext(author="Amy"), [])
        self.assertEqual(ops[0].fields, {"size": "L"})

    def test_gemini_adapter_is_wired_through_bot_into_core(self):
        import bot
        from contract import Event

        with patch.dict(os.environ, {"ORDER_BOT_NLU": "gemini", "ORDER_BOT_LLM_CACHE": "off"}):
            with patch.object(nlu_gemini, "generate_json", return_value={
                "operations": [{
                    "type": "add", "person": None, "item_query": "四季春青茶",
                    "item_id": "TE03", "size": "L", "sugar": "半糖",
                    "ice": "少冰", "qty": 1,
                }]
            }):
                state, replies = bot.handle(
                    Event(id="integration-e1", ts="12:00:00", user="Amy", type="text", text="大杯半糖四季春"),
                    bot.new_state(),
                )

        rows = bot.export_table(state)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].item_id, "TE03")
        self.assertEqual(rows[0].size, "L")
        self.assertEqual(rows[0].price, 45)
        self.assertEqual(replies[0].kind, "confirm")
