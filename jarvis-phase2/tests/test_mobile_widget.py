import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from webconsole import mobile_widget as m

class WidgetTests(unittest.TestCase):
    def test_token(self):
        token = "a" * 48
        with patch.dict("os.environ", {"JARVIS_WIDGET_TOKEN_SHA256": hashlib.sha256(token.encode()).hexdigest()}):
            self.assertTrue(m.authorized("Bearer "+token))
            self.assertFalse(m.authorized("Bearer "+"b"*48))
            self.assertFalse(m.authorized(""))
        with patch.dict("os.environ", {"JARVIS_WIDGET_TOKEN_SHA256": ""}):
            self.assertFalse(m.authorized("Bearer "+token))

    def test_missing_not_zero(self):
        with tempfile.TemporaryDirectory() as d:
            x = m.snapshot(Path(d)/"missing", lambda: {}, lambda: [])["metrics"]
            self.assertIsNone(x["web_visitors"]["value"])
            self.assertEqual(x["active_agents"]["value"], 0)
            self.assertEqual(x["pending_approvals"]["value"], 0)

    def test_fresh_stale_invalid_and_privacy(self):
        now = datetime(2026,12,1,10,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"metrics.json"
            row={"value":0,"observed_at":now.isoformat(),"day":"2026-12-01","source":"test"}
            p.write_text(json.dumps({"web_visitors":row,"trendyol_visitors":dict(row,day="2026-11-30"),"favorites":dict(row,value=True),"customer":"private"}))
            x=m.snapshot(p,lambda: {"private_agent":{}},lambda:[{"secret":"private"}],now)
            self.assertEqual(x["metrics"]["web_visitors"]["value"],0)
            self.assertEqual(x["metrics"]["trendyol_visitors"]["status"],"stale")
            self.assertIsNone(x["metrics"]["favorites"]["value"])
            self.assertNotIn("private",json.dumps(x))

    def test_source_failure(self):
        def fail(): raise RuntimeError("secret")
        with tempfile.TemporaryDirectory() as d:
            x=m.snapshot(Path(d)/"missing",fail,fail)
            self.assertIsNone(x["metrics"]["pending_approvals"]["value"])
            self.assertNotIn("secret",json.dumps(x))
