"""get_public_message: a post of a public channel the account has not joined."""

import pytest
from telethon.errors import ChannelPrivateError, UsernameInvalidError
from telethon.tl import types as tl

from tests.telegram.test_client import settings, wrapper  # noqa: F401  (fixtures)
from tests.telegram.test_mapping import tl_channel, tl_msg, tl_user
from tg_bridge.errors import MessageNotFoundError, TelegramRefusedError


async def connected(wrapper, entity, messages=None):
    tg, fake = wrapper
    fake.entities = {"farchan": entity}
    fake.messages_by_id = messages or {}
    await tg.connect()
    return tg, fake


async def test_reads_one_post_without_joining(wrapper):
    channel = tl_channel(broadcast=True, username="farchan", left=True)
    post = tl_msg(id=5, text="long post", peer_id=tl.PeerChannel(10))
    tg, fake = await connected(wrapper, channel, {5: post})

    chat, message = await tg.get_public_message("farchan", 5)

    assert (chat.id, chat.kind, chat.username) == (-1000000000010, "channel", "farchan")
    assert (message.id, message.chat_id, message.text) == (5, chat.id, "long post")
    assert fake.requests == []  # no join, no other raw request


async def test_missing_post(wrapper):
    tg, _ = await connected(wrapper, tl_channel(broadcast=True, username="farchan"))
    with pytest.raises(MessageNotFoundError):
        await tg.get_public_message("farchan", 5)


@pytest.mark.parametrize(
    "entity", [None, tl_user(username="farchan"), tl_channel(broadcast=True, username=None), UsernameInvalidError(request=None)]
)
async def test_people_private_channels_and_free_names_are_none(wrapper, entity):
    tg, fake = await connected(wrapper, entity, {5: tl_msg(id=5, text="secret")})

    assert await tg.get_public_message("farchan", 5) is None
    assert fake.get_messages_calls == []


async def test_other_refusals_stay_readable_errors(wrapper):
    tg, _ = await connected(wrapper, ChannelPrivateError(request=None))
    with pytest.raises(TelegramRefusedError):
        await tg.get_public_message("farchan", 5)
