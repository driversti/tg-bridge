"""get_message: one message in full, by t.me link or by chat and id."""

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from tests.fakes import FakeSource, make_chat, make_message, make_user_chat
from tests.test_config import CREDS
from tg_bridge import tools
from tg_bridge.config import load_settings
from tg_bridge.resolve import MessageLink, parse_message_link
from tg_bridge.source.allowlist import Allowlist
from tg_bridge.source.scoped import ScopedSource

NEWS = make_chat(id=-1001000000001, kind="channel", title="News", username="newschan")
CLUB = make_chat(id=-1001234567890, kind="supergroup", title="Club", username=None)
FAR = make_chat(id=-1001000000777, kind="channel", title="Not Joined", username="farchan")
LONG = "word " * 800 + "the very end"


@pytest.fixture
def settings(tmp_path):
    return load_settings(env=CREDS, config_file=tmp_path / "c")


@pytest.fixture
def source():
    messages = {c.id: [make_message(id=i, chat_id=c.id, text=f"{c.title} {i} {LONG}") for i in (4, 7)] for c in (NEWS, CLUB, FAR)}
    return FakeSource(dialogs=[NEWS, CLUB], public=[NEWS, FAR], messages=messages)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://t.me/newschan/7", MessageLink("newschan", None, 7, False)),
        (" t.me/newschan/7/ ", MessageLink("newschan", None, 7, False)),
        ("https://telegram.me/newschan/7?single", MessageLink("newschan", None, 7, False)),
        ("https://t.me/s/newschan/7", MessageLink("newschan", None, 7, False)),
        ("https://t.me/newschan/3/7", MessageLink("newschan", None, 7, False)),  # forum topic in the middle
        ("https://t.me/c/1234567890/7", MessageLink(None, -1001234567890, 7, False)),
        ("https://t.me/c/1234567890/3/7?thread=3", MessageLink(None, -1001234567890, 7, False)),
        ("https://t.me/newschan/7?comment=99", MessageLink("newschan", None, 7, True)),
        ("https://t.me/newschan", None),
        ("https://t.me/c/1234567890", None),
        ("https://t.me/+AbCdEf", None),
        ("https://example.com/t.me/newschan/7", None),
        ("https://evil.example/?u=https://t.me/newschan/7", None),
    ],
)
def test_parse_message_link(raw, expected):
    assert parse_message_link(raw) == expected


@pytest.mark.parametrize("link", ["https://t.me/newschan/7", "https://t.me/c/1234567890/7"])
async def test_link_to_own_chat_gives_whole_text(source, settings, link):
    out = await tools.get_message(source, settings, link)

    assert LONG in out and "#7 " in out and "#4 " not in out
    assert out.endswith("This is the whole message.")
    assert source.public_lookups == []


async def test_link_to_public_channel_not_joined(source, settings):
    out = await tools.get_message(source, settings, "https://t.me/farchan/4")

    assert "Chat: Not Joined" in out and "Links: https://t.me/farchan/<id>" in out and LONG in out


async def test_chat_and_id(source, settings):
    assert "News 4 " in await tools.get_message(source, settings, chat="news", message_id=4)


@pytest.mark.parametrize("link", ["https://t.me/newschan/5", "https://t.me/farchan/5"])
async def test_missing_message_is_an_error_not_its_neighbour(source, settings, link):
    with pytest.raises(ToolError, match="#5 not found"):
        await tools.get_message(source, settings, link)


async def test_unknown_chat(source, settings):
    with pytest.raises(ToolError, match="nobody"):
        await tools.get_message(source, settings, "https://t.me/nobody/5")


async def test_link_to_hidden_person_is_not_found(settings, tmp_path):
    person = make_user_chat()
    inner = FakeSource(dialogs=[person], messages={person.id: [make_message(id=7, chat_id=person.id, text="private words")]})
    scoped = ScopedSource(inner, Allowlist(tmp_path / "a.json"))

    with pytest.raises(ToolError) as e:
        await tools.get_message(scoped, settings, f"https://t.me/{person.username}/7")

    assert "private words" not in str(e.value) and inner.message_queries == []


async def test_comment_link_points_to_get_comments(source, settings):
    with pytest.raises(ToolError, match=r'get_comments\(chat="@newschan", post=7\)'):
        await tools.get_message(source, settings, "https://t.me/newschan/7?comment=99")


@pytest.mark.parametrize(
    "kwargs", [{}, {"chat": "news"}, {"message_id": 7}, {"link": "https://t.me/newschan/7", "chat": "news"}, {"link": "hello"}]
)
async def test_bad_arguments(source, settings, kwargs):
    with pytest.raises(ToolError):
        await tools.get_message(source, settings, **kwargs)


async def test_hidden_links_are_listed_after_the_text(settings):
    links = (("here", "https://example.com/a"), ("the whole\narticle", "https://example.com/a"), ("repo", "https://example.com/b"))
    source = FakeSource(dialogs=[NEWS], messages={NEWS.id: [make_message(id=7, chat_id=NEWS.id, text="look here", links=links)]})

    out = await tools.get_message(source, settings, "https://t.me/newschan/7")

    assert "\nLinks hidden under words:\n- the whole ⏎ article: https://example.com/a\n- repo: https://example.com/b\n" in out
    assert out.count("https://example.com/a") == 1
    assert out.endswith("This is the whole message.")


async def test_no_hidden_links_no_heading(source, settings):
    assert "hidden" not in await tools.get_message(source, settings, "https://t.me/newschan/7")


async def test_many_hidden_links_are_capped(settings):
    links = tuple((f"w{i}", f"https://example.com/{i}") for i in range(33))
    source = FakeSource(dialogs=[NEWS], messages={NEWS.id: [make_message(id=7, chat_id=NEWS.id, links=links)]})

    out = await tools.get_message(source, settings, "https://t.me/newschan/7")

    assert "https://example.com/29\n(+3 more)" in out and "https://example.com/30" not in out
