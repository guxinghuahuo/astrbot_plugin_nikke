"""OneBot forwarding by real message IDs, with durable per-node preparation."""

import asyncio
import base64
import json
import re

from .feed import FeedError

NODE = "forward_node:"
PUBLISHED = "forward_published"
DEFERRED = "forward_deferred"
INLINE = "forward_inline"
PLAIN = "forward_plain"
# Limit the combined payload before base64 expansion. Larger batches go one by one.
INLINE_BYTES = 16 * 1024 * 1024
FAST_UPLOAD_ERROR = "image fast-upload not available (server requires bytes)"


def missing_image_bytes(exc):
    detail = str(exc).lower()
    return (
        FAST_UPLOAD_ERROR in detail
        or "historical image metadata is incomplete" in detail
        or "forward node message_id not found" in detail
    )


def rejected(exc):
    """Never switch to separate messages after an uncertain send or an invalid receipt."""
    detail = str(exc).lower()
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError)) or any(
        word in detail for word in ("timeout", "timed out", "超时", "gotresponse=false")
    ):
        return False
    result = getattr(exc, "result", None)
    return missing_image_bytes(exc) or (
        isinstance(result, dict) and result.get("status") == "failed"
    )


async def image_segment(data):
    encoded = await asyncio.to_thread(base64.b64encode, data)
    return {"type": "image", "data": {"file": "base64://" + encoded.decode("ascii")}}


def use_forward(enabled, target, parts):
    if any(part.startswith(NODE) or part == PUBLISHED for part in parts):
        return True  # Finish an already prepared batch even if the switch changes.
    return (
        enabled and ":GroupMessage:" in target
        and not any(not part.startswith("translation_media:") for part in parts)
    )


def logical_parts(parts):
    return {
        json.loads(part[len(NODE):])[0] if part.startswith(NODE) else part
        for part in parts
    }


def message_id(data):
    value = data.get("message_id") if isinstance(data, dict) else None
    # QQ message IDs can be negative signed integers. Zero is not a usable ID.
    if type(value) is int and value:
        return value
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value) and int(value):
        return int(value)
    raise RuntimeError("OneBot 未返回有效的消息 ID")


class OneBotForward:
    """Use the selected AstrBot platform's existing client, never another QQ account."""

    def __init__(self, bot, account, group, timeout, nickname=""):
        self.nickname = nickname or str(account)
        self.bot, self.account, self.group, self.timeout = bot, account, group, timeout

    @classmethod
    async def open(cls, platform, target, timeout):
        _, kind, group = target.split(":", 2)
        group = group.split("_")[-1]  # Same group-session normalization as AstrBot.
        if kind != "GroupMessage" or not group.isascii() or not group.isdigit():
            raise RuntimeError("合并转发仅支持 QQ 群目标")
        bot = platform.get_client()
        info = await asyncio.wait_for(bot.call_action("get_login_info"), timeout)
        account = str(info.get("user_id", "")) if isinstance(info, dict) else ""
        if not account.isascii() or not account.isdigit() or int(account) <= 0:
            raise RuntimeError("无法读取 OneBot 登录账号")
        return cls(bot, int(account), int(group), timeout, info.get("nickname"))

    async def stage(self, text, images):
        if text and not images:
            segment = {"type": "text", "data": {"text": text}}
        elif not text and len(images) == 1:
            segment = await image_segment(images[0])
        else:
            raise ValueError("合并转发暂存必须为单条正文或单张图片")
        result = await asyncio.wait_for(
            self.bot.call_action("send_private_msg", user_id=self.account, message=[segment]),
            self.timeout,
        )
        return message_id(result)

    async def publish(self, ids, segments=None):
        messages = []
        for index, mid in enumerate(ids):
            data = {"id": str(mid)}
            if segments and index in segments:
                data = {
                    "user_id": str(self.account),
                    "nickname": self.nickname,
                    "content": [segments[index]],
                }
            messages.append({"type": "node", "data": data})
        result = await asyncio.wait_for(
            self.bot.call_action(
                "send_group_forward_msg", group_id=self.group, messages=messages
            ),
            self.timeout,
        )
        message_id(result)

    async def send_plain(self, segment):
        result = await asyncio.wait_for(
            self.bot.call_action("send_group_msg", group_id=self.group, message=[segment]),
            self.timeout,
        )
        message_id(result)


class ForwardBatch:
    """Persist only message IDs and part identifiers (never image bytes)."""

    def __init__(self, parts, persist, factory, target):
        self.parts, self.persist, self.factory, self.target = parts, persist, factory, target
        self.session = None
        self.texts = {}
        self.nodes = sorted(
            (json.loads(part[len(NODE):]) for part in parts if part.startswith(NODE)),
            key=lambda node: node[3],
        )

    @property
    def recovering(self):
        return INLINE in self.parts or PLAIN in self.parts

    @property
    def delivery_mode(self):
        return "分条发送" if PLAIN in self.parts else "合并转发"

    async def connect(self):
        if self.session is None:
            if self.factory is None:
                raise RuntimeError("OneBot 合并转发未初始化")
            session = await self.factory(self.target)
            if any(node[1] != session.account for node in self.nodes):
                raise RuntimeError("OneBot 登录账号已变更，不能转发旧账号的消息")
            self.session = session
        return self.session

    async def mark(self, token):
        await self.persist(token)
        self.parts.add(token)

    async def stage(self, part, text, images):
        session = await self.connect()
        mid = await session.stage(text, images)
        node = [part, session.account, mid, len(self.nodes)]
        await self.mark(NODE + json.dumps(node, ensure_ascii=False, separators=(",", ":")))
        self.nodes.append(node)
        if text:
            self.texts[part] = text

    async def publish(self, *, image_for, text_for, logger, entry_id):
        if PUBLISHED in self.parts:
            return
        if not self.nodes:
            raise RuntimeError("没有可合并转发的消息")
        session = await self.connect()
        ids = [node[2] for node in self.nodes]
        if not self.recovering:
            try:
                await session.publish(ids)
            except Exception as exc:
                if not missing_image_bytes(exc) or not any(
                    node[0].startswith("image:") for node in self.nodes
                ):
                    raise
                await self.mark(INLINE)
                logger.warning(
                    "[NIKKE] %s，回退到携带原图数据的合并转发：动态=%s，目标=%s",
                    "图片秒传不可用" if FAST_UPLOAD_ERROR in str(exc).lower()
                    else "历史消息或图片信息缺失",
                    entry_id, self.target,
                )
            else:
                await self.mark(PUBLISHED)
                return

        images = {}
        if PLAIN not in self.parts:
            reason = await inline_card(session, self.nodes, image_for, images)
            if reason is None:
                await self.mark(PUBLISHED)
                return
            await self.mark(PLAIN)
            logger.warning(
                "[NIKKE] %s，回退到普通图文分条发送：动态=%s，目标=%s",
                reason, entry_id, self.target,
            )

        # Staged self-chat IDs are not receipts for the target group.
        for index, (part, _, _, order) in enumerate(self.nodes):
            token = f"forward_sent:{order}"
            if token in self.parts:
                continue
            if part.startswith("image:"):
                segment = images.pop(index, None) or await image_segment(await image_for(part))
            else:
                text = self.texts.get(part) or await text_for(part)
                segment = {"type": "text", "data": {"text": text}}
            await session.send_plain(segment)
            await self.mark(token)
        await self.mark(PUBLISHED)


async def inline_card(session, nodes, image_for, images):
    total = 0
    for index, (part, _, _, _) in enumerate(nodes):
        if part.startswith("image:"):
            data = await image_for(part)
            total += len(data)
            if total > INLINE_BYTES:
                return "合并转发图片总量超过 16 MiB"
            images[index] = await image_segment(data)
            del data
    try:
        await session.publish([node[2] for node in nodes], images)
    except Exception as exc:
        if not rejected(exc):
            raise
        result = getattr(exc, "result", None)
        code = result.get("retcode") if isinstance(result, dict) else None
        detail = f"retcode={code}" if isinstance(code, int) else type(exc).__name__
        return f"原图合并转发被拒绝（{detail}）"
    return None


def can_bundle(parts):
    # Group receipts and partially sent plain messages must finish in their old mode.
    return PUBLISHED not in parts and PLAIN not in parts and all(
        part in (INLINE, DEFERRED) or part.startswith((NODE, "translation_media:"))
        for part in parts
    )


class ForwardBacklog:
    """Collect prepared posts for one group. No node order is shared across posts."""

    def __init__(self, factory, target):
        self.factory, self.target = factory, target
        self.session = None
        self.posts = []

    async def connect(self, target):
        if target != self.target:
            raise RuntimeError("积压动态的目标群不一致")
        if self.session is None:
            self.session = await self.factory(target)
        return self.session

    async def add(self, batch, text_for):
        await batch.connect()  # Check the saved robot identity even for fully staged rows.
        self.posts.append((batch, text_for))

    async def publish(self, download, logger):
        nodes = [node for batch, _ in self.posts for node in batch.nodes]
        ids = [node[2] for node in nodes]
        if not any(INLINE in batch.parts for batch, _ in self.posts):
            try:
                await self.session.publish(ids)
                return len(ids)
            except Exception as exc:
                if not missing_image_bytes(exc):
                    raise
                logger.warning(
                    "[NIKKE] 积压动态引用失败，改用原图合并转发：目标=%s，动态数=%d",
                    self.target, len(self.posts),
                )

        async def image_for(part):
            return await download(part.removeprefix("image:"))

        try:
            reason = await inline_card(self.session, nodes, image_for, {})
        except FeedError:
            # A stale URL in one staged post must not keep the whole group waiting.
            reason = "积压配图重新下载失败"
        if reason is None:
            return len(ids)

        # Keep the backlog in one card even if the adapter cannot carry the images.
        # Each body includes its own original post link. Never send a burst of messages.
        logger.warning(
            "[NIKKE] %s，积压动态改为正文和原帖链接合并转发：目标=%s，动态数=%d",
            reason, self.target, len(self.posts),
        )
        bodies = [
            mid for part, _, mid, _ in nodes if part == "text"
        ]
        if len(bodies) == len(self.posts):
            try:
                await self.session.publish(bodies)
                return len(bodies)
            except Exception as exc:
                if not missing_image_bytes(exc):
                    raise
        texts = {}
        for index, (batch, text_for) in enumerate(self.posts):
            text = batch.texts.get("text") or await text_for("text")
            texts[index] = {"type": "text", "data": {"text": text}}
        await self.session.publish([None] * len(texts), texts)
        return len(texts)
