import asyncio
import base64
import json
import logging
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from nikke.classifier import Decision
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


@pytest.mark.parametrize("retry_bytes", [False, True])
def test_blabla_all_images_fail_then_one_supplement_card(tmp_path, retry_bytes):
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
            if retry_bytes:
                bot = RejectFast()
                service.forward_factory = make_factory(bot)
            await service.image_fallback.deliver_once()
            if retry_bytes:
                assert len(bot.batches) == 2 and not bot.plain
                assert bot.batches[1][0] == {"id": "-100"}
                image = bot.batches[1][1]["content"][0]
                assert image["data"]["file"] == "base64://aW1hZ2U="
                assert client.image.await_args.args == ("https://i0.hdslb.com/x.png",)
            else:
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


FAST_ERROR = "image fast-upload not available (server requires bytes)"


class ActionFailed(RuntimeError):
    def __init__(self, wording):
        self.result = {"status": "failed", "retcode": 100, "wording": wording}
        super().__init__(f"<ActionFailed status='failed', retcode=100, wording={wording!r}>")


class RejectFast(Bot):
    def __init__(self, inline_error=None):
        super().__init__()
        self.inline_error = inline_error
        self.batches = []
        self.plain = []
        self.fail_at = None

    async def call_action(self, action, **kwargs):
        if action == "send_group_forward_msg":
            assert kwargs["group_id"] == 123456
            nodes = [node["data"] for node in kwargs["messages"]]
            self.batches.append(nodes)
            if all("id" in node for node in nodes):
                raise ActionFailed(FAST_ERROR)
            if self.inline_error:
                raise self.inline_error
            return {"message_id": 123}
        if action == "send_group_msg":
            assert kwargs["group_id"] == 123456
            if len(self.plain) == self.fail_at:
                raise ActionFailed("send failed")
            self.plain.append(kwargs["message"][0])
            return {"message_id": 200 + len(self.plain)}
        return await super().call_action(action, **kwargs)


@pytest.mark.parametrize("plain", [False, True])
def test_legacy_translated_image_retry_after_upgrade(tmp_path, caplog, plain):
    async def scenario():
        service, db, sub, now, _, sender, client = service_fixture(tmp_path)
        row = db.due(now[0])[0]["queue_id"]
        url = "https://example.test/translated.png"
        db.set_translation_media(row, [url])
        for order, part in enumerate(["text", "image:" + url]):
            db.part_sent(row, NODE + json.dumps([part, 987654, -10 - order, order]))
        with db.db:
            db.db.execute("DELETE FROM archive_meta WHERE key='forward_bytes_retry_v1'")
            db.db.execute(
                "UPDATE deliveries SET attempts=68,next_try=3800,"
                "last_error='群消息投递失败：ActionFailed' WHERE rowid=?", (row,)
            )
        await service.close()
        db = Store(tmp_path / "state.db")
        bot = RejectFast(ActionFailed("unsupported node") if plain else None)
        service = Service(
            replace(service.settings, group_forward_enabled=False), db, client, sender,
            logging.getLogger("forward-test"), clock=lambda: now[0],
            forward_factory=make_factory(bot), translator=AsyncMock(),
        )
        try:
            assert db.due(now[0])[0]["attempts"] == 68
            service.translator.return_value = SimpleNamespace(
                entry=replace(post(), text="缓存的中文译文")
            )
            await service.deliver_once()
            assert not bot.sent
            assert bot.batches[0] == [{"id": "-10"}, {"id": "-11"}]
            text, image = bot.batches[1]
            assert text == {"id": "-10"} and "id" not in image
            assert image["user_id"] == str(bot.account)
            assert image["content"][0]["type"] == "image"
            data = image["content"][0]["data"]["file"]
            assert data == "base64://" + base64.b64encode(url.encode()).decode()
            client.image.assert_awaited_once_with(url)
            if plain:
                service.translator.assert_awaited_once()
                assert "缓存的中文译文" in bot.plain[0]["data"]["text"]
                assert bot.plain[1] == image["content"][0]
            else:
                service.translator.assert_not_awaited()
                assert not bot.plain
            assert db.status(sub.key)["pending"] == 0
            assert caplog.text.count("图片秒传不可用") == 1
            assert "base64://" not in caplog.text
        finally:
            await service.close()
    asyncio.run(scenario())


def test_plain_fallback_resumes_after_restart_without_repeating_text_or_image(tmp_path, caplog):
    async def scenario():
        service, db, sub, now, _, sender, client = service_fixture(tmp_path)
        bot = RejectFast(ActionFailed("unsupported node"))
        bot.fail_at = 2
        service.forward_factory = make_factory(bot)
        await service.deliver_once()
        assert len(bot.batches) == 2 and len(bot.plain) == 2
        assert bot.plain == [m[1][0] for m in bot.sent[:2]]
        assert client.image.await_count == 4
        state = db.due(now[0] + 60)[0]["sent_parts"]
        assert "forward_sent:1" in state and "base64://" not in state
        await service.close()
        db = Store(tmp_path / "state.db")
        now[0] += 60
        bot.fail_at = None
        client.image.reset_mock()
        service = Service(
            service.settings, db, client, sender, logging.getLogger("forward-test"),
            clock=lambda: now[0], forward_factory=make_factory(bot),
        )
        try:
            await service.deliver_once()
            assert bot.plain == [m[1][0] for m in bot.sent]
            assert len(bot.batches) == 2 and len(bot.sent) == 3
            client.image.assert_awaited_once_with(IMAGES[1])
            assert db.status(sub.key)["pending"] == 0
            assert caplog.text.count("回退到普通图文") == 1
        finally:
            await service.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("error", [asyncio.TimeoutError(), ActionFailed("send reply timed out")])
def test_uncertain_inline_send_does_not_fall_through_to_plain(tmp_path, error):
    async def scenario():
        service, db, sub, now, _, _, _ = service_fixture(tmp_path)
        bot = RejectFast(error)
        service.forward_factory = make_factory(bot)
        try:
            await service.deliver_once()
            assert not bot.plain and db.status(sub.key)["pending"] == 1
            bot.inline_error = None
            now[0] += 60
            await service.deliver_once()
            assert len(bot.batches) == 3 and bot.batches[1] == bot.batches[2]
            assert not bot.plain and db.status(sub.key)["pending"] == 0
        finally:
            await service.close()
    asyncio.run(scenario())


def test_preview_large_inline_batch_uses_plain_without_changing_queue(tmp_path, monkeypatch):
    async def scenario():
        service, db, sub, _, _, _, _ = service_fixture(tmp_path)
        bot = RejectFast()
        service.forward_factory = make_factory(bot)
        monkeypatch.setattr("nikke.forward.INLINE_BYTES", len(IMAGES[0]))
        try:
            await service.send_entry(sub, post(), TARGET)
            assert len(bot.batches) == 1
            assert bot.plain == [m[1][0] for m in bot.sent]
            assert db.status(sub.key)["pending"] == 1
        finally:
            await service.close()
    asyncio.run(scenario())


def test_three_failures_only_unblock_later_posts_until_retry_is_due(tmp_path):
    db = Store(tmp_path / "state.db")
    sub = Subscription("test", "1", "http://rss/test", (TARGET,))
    try:
        db.sync((sub,))
        db.ingest(sub, [], 100, 300)
        db.ingest(sub, [post(), replace(post(ident="later"), published=102)], 200, 300)
        now = 200
        row = db.due(now)[0]["queue_id"]
        db.part_sent(row, NODE + json.dumps(["text", 987654, -123, 0]))
        for delay in [60, 120, 240]:
            db.delivery_failed(row, now, "群消息投递失败：ActionFailed")
            assert [r["entry_id"] for r in db.due(now + 1)] == (
                ["later"] if delay == 240 else []
            )
            now += delay
            assert [r["queue_id"] for r in db.due(now)] == [row]
        assert db.status(sub.key)["pending"] == 2
    finally:
        db.close()


def add_backlog(db, sub, count, images=IMAGES):
    entries = [
        replace(post(images, f"extra-{i}"), text=f"正文 {i}", published=102+i)
        for i in range(count)
    ]
    db.ingest(sub, list(reversed(entries)), 200, 300)


@pytest.mark.parametrize("count", [6, 25])
def test_same_target_backlog_in_one_card_with_existing_nodes(tmp_path, count):
    async def scenario():
        service, db, sub, now, bot, sender, client = service_fixture(tmp_path)
        try:
            bot.fail_forward = True
            await service.deliver_once()
            assert len(bot.sent) == 3
            add_backlog(db, sub, count - 1, IMAGES[:1])
            await service.deliver_once()
            assert not bot.cards
            now[0] += 60
            bot.fail_forward = False
            await service.deliver_once()
            assert bot.cards == [[mid for mid, _ in bot.sent]]
            assert len(bot.sent) == 3 + (count - 1) * 2
            assert client.image.await_count == count + 1
            for i, (_, message) in enumerate(bot.sent[3::2]):
                assert f"正文 {i}\n" in message[0]["data"]["text"]
            assert db.status(sub.key)["pending"] == 0
            now[0] += 5
            await service.deliver_once()
            assert len(bot.cards) == 1
            sender.assert_not_awaited()
        finally:
            await service.close()
    asyncio.run(scenario())


def test_backlog_inline_fallback_keeps_each_image_next_to_its_post(tmp_path):
    async def scenario():
        service, db, sub, _, _, _, _ = service_fixture(tmp_path)
        bot = RejectFast()
        service.forward_factory = make_factory(bot)
        add_backlog(db, sub, 5, IMAGES[:1])
        try:
            await service.deliver_once()
            assert len(bot.batches) == 2 and not bot.plain
            assert len(bot.batches[1]) == 13
            for (mid, message), data in zip(bot.sent, bot.batches[1]):
                if message[0]["type"] == "image":
                    assert data["content"] == message
                else:
                    assert data == {"id": str(mid)}
            assert db.status(sub.key)["pending"] == 0
        finally:
            await service.close()
    asyncio.run(scenario())


def test_oversized_backlog_stays_one_card_with_post_links(tmp_path, monkeypatch):
    async def scenario():
        service, db, sub, _, _, _, _ = service_fixture(tmp_path)
        bot = RejectFast()
        service.forward_factory = make_factory(bot)
        monkeypatch.setattr("nikke.forward.INLINE_BYTES", 1)
        add_backlog(db, sub, 2)
        try:
            await service.deliver_once()
            assert len(bot.batches) == 3 and not bot.plain
            assert len(bot.batches[-1]) == 3
            for node in bot.batches[-1]:
                assert node["content"][0]["data"]["text"].endswith(post().link)
            assert db.status(sub.key)["pending"] == 0
        finally:
            await service.close()
    asyncio.run(scenario())


def test_backlog_failed_publish_retries_only_saved_ids(tmp_path):
    async def scenario():
        service, db, sub, now, bot, sender, client = service_fixture(tmp_path)
        with db.db:
            db.db.execute("UPDATE deliveries SET attempts=68 WHERE status='pending'")
        add_backlog(db, sub, 2)
        bot.fail_forward = True
        await service.deliver_once()
        assert not bot.cards and len(bot.sent) == 9
        assert db.status(sub.key)["pending"] == 3
        assert db.forward_backlog(TARGET, now[0] + 59) == []
        await service.close()
        db = Store(tmp_path / "state.db")
        now[0] += 60
        bot.fail_forward = False
        client.image.reset_mock()
        service = Service(
            service.settings, db, client, sender, logging.getLogger("forward-test"),
            clock=lambda: now[0], forward_factory=make_factory(bot),
        )
        try:
            await service.deliver_once()
            assert len(bot.sent) == 9
            assert bot.cards == [[mid for mid, _ in bot.sent]]
            assert db.status(sub.key)["pending"] == 0
            client.image.assert_not_awaited()
        finally:
            await service.close()
    asyncio.run(scenario())


def test_backlog_acknowledged_together_before_local_cleanup(tmp_path):
    async def scenario():
        service, db, sub, now, bot, _, _ = service_fixture(tmp_path, images=())
        add_backlog(db, sub, 1, ())
        complete = db.delivered

        def fail(_):
            raise OSError("db busy")

        try:
            db.delivered = fail
            with pytest.raises(OSError):
                await service.deliver_once()
            rows = db.forward_backlog(TARGET, now[0])
            assert len(rows) == 2
            assert all(PUBLISHED in json.loads(r["sent_parts"]) for r in rows)
            db.delivered = complete
            for _ in range(2):
                now[0] += 4
                await service.deliver_once()
            assert len(bot.cards) == 1 and db.status(sub.key)["pending"] == 0
        finally:
            await service.close()
    asyncio.run(scenario())


def test_backlog_scoped_to_group_with_filtering_translation_and_independent_errors(tmp_path):
    async def scenario():
        service, db, sub, _, bot, _, _ = service_fixture(tmp_path, images=())
        other = replace(sub, uid="2", url="http://rss/other")
        db.sync((sub, other))
        db.ingest(other, [], 100, 300)
        add_backlog(db, other, 3, ())
        add_backlog(db, sub, 1, ())
        service.settings = replace(
            service.settings, subscriptions=(sub, other), ai_filter_enabled=True
        )

        async def assess(s, entry):
            skip = s == sub and entry.id == "extra-0"
            return Decision("giveaway" if skip else "news", "test")

        async def translate(s, entry, target):
            if entry.id == "extra-1":
                raise FeedError("translation unavailable")
            return SimpleNamespace(entry=replace(entry, text="译文 " + entry.id))

        service.classifier = assess
        service.translator = translate
        try:
            await service.deliver_once()
            assert len(bot.cards) == 1 and len(bot.sent) == 3
            for (_, msg), ident in zip(bot.sent, ["new", "extra-0", "extra-2"]):
                assert "译文 " + ident in msg[0]["data"]["text"]
            assert db.status(sub.key)["filtered"] == 1
            assert db.status(other.key)["pending"] == 1
        finally:
            await service.close()
    asyncio.run(scenario())


def test_backlog_never_crosses_targets_or_includes_private_chats(tmp_path):
    async def scenario():
        service, db, sub, _, bot, sender, _ = service_fixture(tmp_path, images=())
        private = "qq:FriendMessage:123456"
        group = "other:GroupMessage:123456"
        sub = replace(sub, targets=(TARGET, group, private))
        service.set_subscriptions((sub,))
        db.sync((sub,))
        db.ingest(sub, [], 100, 300)
        add_backlog(db, sub, 2, ())
        other_bot = Bot()

        async def factory(target):
            return await make_factory(bot if target == TARGET else other_bot)(target)

        service.forward_factory = factory
        try:
            await service.deliver_once()
            assert list(map(len, bot.cards)) == [3]
            assert list(map(len, other_bot.cards)) == [2]
            assert sender.await_count == 1 and sender.await_args.args[0] == private
            assert db.status(sub.key)["pending"] == 1
        finally:
            await service.close()
    asyncio.run(scenario())
