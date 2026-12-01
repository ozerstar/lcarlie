"""Read-only mobile widget projection. Never returns customer or financial data."""
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

DAILY = ("web_visitors", "trendyol_visitors", "product_views", "favorites", "carts", "instagram_reach", "ad_reach", "new_orders")
CURRENT = ("shipping", "returns")
DAILY += ("hepsiburada_visitors", "idefix_visitors", "n11_visitors", "farmazon_visitors", "instagram_views", "instagram_new_followers", "instagram_profile_visits", "reels_views", "story_views", "instagram_likes", "instagram_saves", "instagram_shares", "instagram_link_clicks", "meta_impressions", "meta_clicks", "google_impressions", "google_clicks", "organic_clicks", "tasks_completed", "new_customer_replies", "creative_views")
CURRENT += ("instagram_followers", "web_live_visitors", "mail_inbox", "mail_unread", "mail_needs_reply", "mail_awaiting_reply", "mail_unsubscribe", "mail_spam_review", "whatsapp_needs_reply", "instagram_dm_pending", "instagram_comments_pending", "marketplace_questions", "orders_preparing", "orders_delayed", "campaign_opportunities", "stock_alerts", "export_opportunities", "distributor_replies", "creative_pending", "security_alerts", "quality_alerts", "tasks_running")
CHANNELS = ("web", "trendyol", "hepsiburada", "idefix", "n11", "farmazon")
DAILY += tuple(f"{channel}_orders" for channel in CHANNELS)
KEYS = DAILY + CURRENT

def authorized(header):
    digest = os.environ.get("JARVIS_WIDGET_TOKEN_SHA256", "")
    return (re.fullmatch(r"[0-9a-f]{64}", digest) is not None and isinstance(header, str)
            and header.startswith("Bearer ") and 32 <= len(header[7:]) <= 256
            and hmac.compare_digest(hashlib.sha256(header[7:].encode()).hexdigest(), digest))

def metric(value=None, status="unavailable", observed_at=None, source=None):
    return {"value": value, "status": status, "observed_at": observed_at, "source": source}

def snapshot(path, active, pending, now=None):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo("Europe/Istanbul")).date().isoformat()
    result = {key: metric() for key in KEYS}
    try:
        p = Path(path)
        if p.stat().st_size > 262144:
            raise ValueError("oversized snapshot")
        with p.open("rb") as stream:
            blob = stream.read(262145)
        if len(blob) > 262144:
            raise ValueError("oversized snapshot")
        raw = json.loads(blob)
        for key in KEYS:
            row = raw.get(key)
            if not isinstance(row, dict):
                continue
            try:
                v = row["value"]
                stamp = datetime.fromisoformat(row["observed_at"])
                age = (now - stamp).total_seconds()
                source = row["source"]
                if type(v) is not int or v < 0 or v > 9007199254740991 or not isinstance(source, str) or not source or age < 0:
                    continue
                fresh = age <= 3600 and (key not in DAILY or row.get("day") == today)
                result[key] = metric(v if fresh else None, "ok" if fresh else "stale", stamp.isoformat(), "verified_collector")
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        pass
    for key, fn, expected in (("active_agents", active, dict), ("pending_approvals", pending, list)):
        try:
            data = fn()
            if not isinstance(data, expected):
                raise ValueError("invalid source")
            result[key] = metric(len(data), "ok", now.isoformat(), "jarvis")
        except Exception:
            result[key] = metric()
    return {"version": 1, "day": today, "generated_at": now.isoformat(), "metrics": result,
            "coverage": {"available": sum(m["status"] == "ok" for m in result.values()),
                         "stale": sum(m["status"] == "stale" for m in result.values()),
                         "total": len(result)}}
