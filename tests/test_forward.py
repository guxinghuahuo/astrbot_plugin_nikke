import asyncio
import base64
import json
import logging
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from nikke.config import Settings, Subscription
from nikke.feed import Entry, FeedError
from nikke.forward import NODE, PUBLISHED, ForwardBatch, OneBotForward, logical_parts
from nikke.service import Service
from nikke.store import Store

TARGET = "qq:GroupMessage:333_123456"
IMAGES = ("https://example.test/one.png", "https://example.test/two.png")


class Bot:
    def __init__(self):
        self.account = 987654
        self.sent = []
        self.cards = []
        self.calls = []
        self.fail_forward = False
        self.fail_private = False

    async def call_action(self, action, **kwargs):
        self.calls.append((action, kwargs))
        if action == "get_login_info":
            return {"user_id": self.account}
        if action == "send_private_msg":
            assert kwargs["user_id"] == self.account
            if self.fail_private:
                return {}
            mid = -100 - len(self.sent)
            self.sent.append((mid, kwargs["message"]))
            return {"message_id": mid}
        assert action == "send_group_forward_msg"
        assert kwargs["group_id"] == 123456
        ids = [int(n["data"]["id"]) for n in kwargs["messages"]]
        assert all(n["type"] == "node" and set(n["data"]) == {"id"}
                   for n in kwargs["messages"])
        assert all(mid in {m[0] for m in self.sent} for mid in ids)
        if self.fail_forward:
            raise RuntimeError("forward rejected")
        self.cards.append(ids)
        return {"message_id": 123}


def make_factory(bot):
    async def factory(target):
        return await OneBotForward.open(SimpleNamespace(get_client=lambda: bot), target, 2)
    return factory


def post(images=IMAGES, ident="new"):
    return Entry(ident, "更新", "官方正文", "https://t.bilibili.com/1", "官方", 101, images)


def service_fixture(tmp_path, *, forward=True, target=TARGET, images=IMAGES):
    sub = Subscription("官方", "1", "http://rss/bilibili/user/dynamic/1", (target,))
    config = Settings(True, 300, True, (sub,), group_forward_enabled=forward)
    db = Store(tmp_path / "state.db")
    db.sync((sub,))
    db.ingest(sub, [], 100, 300)
    db.ingest(sub, [post(images)], 200, 300)
    now = [200.0]
    sender, client = AsyncMock(), AsyncMock()
    client.image.side_effect = lambda url: url.encode()
    bot = Bot()
    service = Service(config, db, client, sender, logging.getLogger("forward-test"),
                      clock=lambda: now[0], forward_factory=make_factory(bot))
    return service, db, sub, now, bot, sender, client


def test_config_switch_is_opt_in_and_validated():
    schema = json.loads(Path("_conf_schema.json").read_text(encoding="utf-8"))
    assert not schema["base"]["items"]["group_forward_enabled"]["default"]
    assert not Settings.from_dict({}).group_forward_enabled
    assert Settings.from_dict({"base": {"group_forward_enabled": True}}).group_forward_enabled
    with pytest.raises(ValueError, match="合并转发"):
        Settings.from_dict({"base": {"group_forward_enabled": "true"}})


@pytest.mark.parametrize("images", [(), IMAGES])
def test_real_self_message_ids_then_one_group_card(tmp_path, images):
    async def scenario():
        service, db, sub, _, bot, sender, client = service_fixture(tmp_path, images=images)
        try:
            await service.deliver_once()
            assert len(bot.sent) == 1 + len(images)
            assert bot.sent[0][1][0]["data"]["text"].endswith(post().link)
            for index, url in enumerate(images, 1):
                data = bot.sent[index][1][0]["data"]["file"]
                assert base64.b64decode(data.removeprefix("base64://")) == url.encode()
            assert bot.cards == [[mid for mid, _ in bot.sent]]
            assert bot.calls[-1][0] == "send_group_forward_msg"
            sender.assert_not_awaited()
            assert db.status(sub.key)["pending"] == 0
            await service.deliver_once()
            assert len(bot.cards) == 1
        finally:
            await service.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("forward,target", [(False, TARGET), (True, "qq:FriendMessage:123456")])
def test_default_and_private_delivery_unchanged(tmp_path, forward, target):
    async def scenario():
        service, _, _, _, bot, sender, _ = service_fixture(tmp_path, forward=forward, target=target)
        try:
            await service.deliver_once()
            assert sender.await_count == 3 and not bot.calls
        finally:
            await service.close()
    asyncio.run(scenario())


def test_forward_retries_saved_ids_after_restart_and_switch_off(tmp_path):
    async def scenario():
        service, db, sub, now, bot, sender, client = service_fixture(tmp_path)
        config = service.settings
        bot.fail_forward = True
        await service.deliver_once()
        assert len(bot.sent) == 3 and not bot.cards
        item = db.due(now[0] + 3600)[0]
        parts = set(json.loads(item["sent_parts"]))
        assert sum(p.startswith(NODE) for p in parts) == 3
        assert "text" not in parts and "text" in logical_parts(parts) and PUBLISHED not in parts
        await service.close()
        bot.fail_forward = False
        now[0] += 3600
        client = AsyncMock()
        new_db = Store(tmp_path / "state.db")
        restarted = Service(replace(config, group_forward_enabled=False), new_db, client, sender,
                            logging.getLogger("forward-test"), clock=lambda: now[0],
                            forward_factory=make_factory(bot))
        try:
            await restarted.deliver_once()
            assert len(bot.sent) == 3 and bot.cards == [[-100, -101, -102]]
            client.image.assert_not_awaited()
            sender.assert_not_awaited()
            assert new_db.status(sub.key)["pending"] == 0
        finally:
            await restarted.close()
    asyncio.run(scenario())


def test_partial_download_preserves_order_and_only_retries_unstaged_parts(tmp_path):
    async def scenario():
        service, db, sub, now, bot, sender, client = service_fixture(tmp_path)
        try:
            client.image.side_effect = [FeedError("missing"), b"second"]
            await service.deliver_once()
            assert len(bot.sent) == 1 and not bot.cards
            assert db.status(sub.key)["pending"] == 1
            client.image.side_effect = [b"first", b"second"]
            now[0] += 3600
            await service.deliver_once()
            assert bot.cards == [[-100, -101, -102]]
            for (_, segments), data in zip(bot.sent[1:], (b"first", b"second")):
                assert segments[0]["data"]["file"] == "base64://" + base64.b64encode(data).decode()
            sender.assert_not_awaited()
        finally:
            await service.close()
    asyncio.run(scenario())


def test_missing_message_id_never_publishes_or_marks_delivery(tmp_path):
    async def scenario():
        service, db, sub, _, bot, sender, _ = service_fixture(tmp_path)
        try:
            bot.fail_private = True
            await service.deliver_once()
            assert not bot.cards and db.status(sub.key)["pending"] == 1
            sender.assert_not_awaited()
        finally:
            await service.close()
    asyncio.run(scenario())


def test_old_partial_direct_delivery_does_not_switch_mode(tmp_path):
    async def scenario():
        service, db, _, now, bot, sender, _ = service_fixture(tmp_path)
        try:
            item = db.due(now[0])[0]
            db.part_sent(item["queue_id"], "text")
            await service.deliver_once()
            assert sender.await_count == 2 and all(not c.args[1] for c in sender.await_args_list)
            assert not bot.calls
        finally:
            await service.close()
    asyncio.run(scenario())


def test_account_change_rejects_old_ids(tmp_path):
    async def scenario():
        service, db, sub, now, bot, sender, _ = service_fixture(tmp_path)
        try:
            bot.fail_forward = True
            await service.deliver_once()
            bot.fail_forward = False
            bot.account += 1
            now[0] += 3600
            await service.deliver_once()
            assert len(bot.sent) == 3 and not bot.cards
            assert db.status(sub.key)["pending"] == 1
            sender.assert_not_awaited()
        finally:
            await service.close()
    asyncio.run(scenario())


def test_published_marker_skips_remote_send_when_db_completion_fails(tmp_path):
    async def scenario():
        service, db, sub, now, bot, _, _ = service_fixture(tmp_path)
        complete = db.delivered
        try:
            def fail(_):
                raise OSError("database busy")
            db.delivered = fail
            with pytest.raises(OSError):
                await service.deliver_once()
            assert len(bot.cards) == 1
            item = db.due(now[0] + 3600)[0]
            assert PUBLISHED in json.loads(item["sent_parts"])
            db.delivered = complete
            now[0] += 3600
            await service.deliver_once()
            assert len(bot.cards) == 1 and db.status(sub.key)["pending"] == 0
        finally:
            await service.close()
    asyncio.run(scenario())


def test_forward_batch_keeps_cancellation_and_does_not_publish(tmp_path):
    async def scenario():
        parts = set()
        bot = Bot()
        persist = AsyncMock()
        batch = ForwardBatch(parts, persist, make_factory(bot), TARGET)
        async def cancel(*args, **kwargs):
            raise asyncio.CancelledError
        bot.call_action = cancel
        with pytest.raises(asyncio.CancelledError):
            await batch.stage("text", "test", [])
        assert not parts and not bot.cards
        persist.assert_not_awaited()
    asyncio.run(scenario())


def test_blabla_all_images_fail_then_one_supplement_card(tmp_path):
    async def scenario():
        cfg = Settings.from_dict({
            "base": {"enabled": True, "group_forward_enabled": True},
            "image_fallback": {"enabled": True, "provider": "model"},
            "subscriptions": [{
                "__template_key": "blablalink", "enabled": True, "name": "国际服",
                "language": "zh-TW", "targets": [TARGET],
            }],
        })
        sub = cfg.subscriptions[0]
        item = replace(post(), link="https://www.blablalink.com/post/detail?post_uuid=1")
        db = Store(tmp_path / "state.db")
        db.sync((sub,))
        db.ingest(sub, [], 100, 300)
        db.ingest(sub, [item], 200, 300)
        now = [200.0]
        bot, sender, client = Bot(), AsyncMock(), AsyncMock()
        client.image.side_effect = FeedError("unavailable")
        client.fetch.return_value = [replace(post(ident="candidate"), published=102,
                                             images=("https://i0.hdslb.com/x.png",))]
        matcher = AsyncMock(side_effect=lambda sub, entry, candidates, target: candidates[0])
        service = Service(cfg, db, client, sender, logging.getLogger("forward-test"),
                          clock=lambda: now[0], image_matcher=matcher,
                          forward_factory=make_factory(bot))
        try:
            await service.deliver_once()
            assert len(bot.cards) == 1 and db.image_job_count() == 1
            assert len(bot.cards[0]) >= 2  # Body and original image links.
            now[0] += 4
            client.image.side_effect = None
            client.image.return_value = b"image"
            await service.image_fallback.deliver_once()
            assert len(bot.cards) == 2 and len(bot.cards[1]) == 2
            assert "补充配图" in bot.sent[-2][1][0]["data"]["text"]
            assert db.image_job_count() == 0 and db.status(sub.key)["pending"] == 0
            sender.assert_not_awaited()
        finally:
            await service.close()
    asyncio.run(scenario())

def test_manual_preview_and_disabled_image_option_use_one_forward_card(tmp_path):
    async def scenario():
        service, db, sub, _, bot, sender, client = service_fixture(tmp_path)
        try:
            service.settings = replace(service.settings, send_images=False)
            await service.send_entry(sub, post(), TARGET)
            assert len(bot.sent) == 1 and bot.cards == [[-100]]
            sender.assert_not_awaited()
            client.image.assert_not_awaited()
            assert db.status(sub.key)["pending"] == 1  # Preview leaves automatic queue alone.
        finally:
            await service.close()
    asyncio.run(scenario())
