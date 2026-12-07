"""OneBot forwarding by real message IDs, with durable per-node preparation."""

import asyncio
import base64
import json
import re

NODE = "forward_node:"
PUBLISHED = "forward_published"
DEFERRED = "forward_deferred"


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

    def __init__(self, bot, account, group, timeout):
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
        return cls(bot, int(account), int(group), timeout)

    async def stage(self, text, images):
        if text and not images:
            segment = {"type": "text", "data": {"text": text}}
        elif not text and len(images) == 1:
            encoded = await asyncio.to_thread(base64.b64encode, images[0])
            segment = {
                "type": "image",
                "data": {"file": "base64://" + encoded.decode("ascii")},
            }
        else:
            raise ValueError("合并转发暂存必须为单条正文或单张图片")
        result = await asyncio.wait_for(
            self.bot.call_action("send_private_msg", user_id=self.account, message=[segment]),
            self.timeout,
        )
        return message_id(result)

    async def publish(self, ids):
        result = await asyncio.wait_for(
            self.bot.call_action(
                "send_group_forward_msg", group_id=self.group,
                messages=[{"type": "node", "data": {"id": str(mid)}} for mid in ids],
            ),
            self.timeout,
        )
        message_id(result)


class ForwardBatch:
    """Persist only message IDs and part identifiers (never image bytes)."""

    def __init__(self, parts, persist, factory, target):
        self.parts, self.persist, self.factory, self.target = parts, persist, factory, target
        self.session = None
        self.nodes = sorted(
            (json.loads(part[len(NODE):]) for part in parts if part.startswith(NODE)),
            key=lambda node: node[3],
        )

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

    async def publish(self):
        if PUBLISHED in self.parts:
            return
        if not self.nodes:
            raise RuntimeError("没有可合并转发的消息")
        session = await self.connect()
        await session.publish([node[2] for node in self.nodes])
        await self.mark(PUBLISHED)
