"""Publishes ARK's channels, their section and the boss channels of one Discord server as feed.json, for the ARK reminder app.

Only channels meant for it are read: the five that follow ARK's own, every other channel of the section they stand in,
and those with "boss" in their name.
A channel that not every member of the server may see is never published.
The bot's key comes from the secret DISCORD_BOT_TOKEN and is never written anywhere.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("DISCORD_API", "https://discord.com/api/v10")
KEY = re.sub(r"(?i)^bot\s+", "", os.environ.get("DISCORD_BOT_TOKEN", "").strip())
# The first of the bot's servers, unless one is named here.
SERVER = os.environ.get("DISCORD_SERVER", "").strip()
MESSAGES = 15


def get(path):
    for attempt in range(4):
        request = urllib.request.Request(BASE + path, headers={
            "Authorization": "Bot " + KEY, "User-Agent": "DiscordBot (https://discord.com, 1.0)"})
        try:
            with urllib.request.urlopen(request, timeout=20) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < 3:
                time.sleep(min(30, float(error.headers.get("Retry-After") or 5)) + 1)
                continue
            raise


def kind(name):
    """Which of ARK's five channels a channel repeats, "boss" for a boss channel, None for any other."""
    n = name.lower()
    if any(w in n for w in ("boss", "بوس")):
        return None if any(w in n for w in ("chat", "wiki")) else "boss"
    # "xp-announcement" is the server's own, beside ARK's "announcements".
    if re.search(r"\bxp|xp\b|dino|creature|give|gift|event|party|trade|shop", n):
        return None
    for word, key in (("status", "status-updates"), ("patch", "patch-notes"), ("rates", "server-rates"), ("announcement", "announcements"), ("news", "news")):
        if word in n:
            return key
    return None


def hidden(channel, server):
    """Whether the server keeps the channel from its ordinary members."""
    return any(o["id"] == server and int(o.get("deny") or 0) & 1024 for o in channel.get("permission_overwrites") or [])


def text(message):
    parts = [message.get("content") or ""]
    for e in message.get("embeds") or []:
        # A link's own preview says nothing the message does not.
        if e.get("type", "rich") == "rich":
            parts += [e.get("title") or "", e.get("description") or ""]
            parts += [f"{f.get('name')}: {f.get('value')}" for f in e.get("fields") or []]
    for sent in message.get("message_snapshots") or []:
        parts.append(text(sent.get("message") or {}))
    return "\n".join(p for p in parts if p.strip()).strip()


def picture(message):
    """The message's first picture, as Discord's own address."""
    for a in message.get("attachments") or []:
        if (a.get("content_type") or "").startswith("image/"):
            return a["url"]
    for e in message.get("embeds") or []:
        for k in ("image", "thumbnail"):
            if (e.get(k) or {}).get("proxy_url"):
                return e[k]["proxy_url"]
    for sent in message.get("message_snapshots") or []:
        return picture(sent.get("message") or {})
    return ""


def section(channels):
    """The section that holds most of ARK's channels, None when they stand in none."""
    of = [c["parent_id"] for c in channels if c.get("type") in (0, 5) and c.get("parent_id") and kind(c["name"]) not in (None, "boss")]
    return max(set(of), key=of.count) if of else None


def main():
    if not KEY:
        sys.exit("The secret DISCORD_BOT_TOKEN is missing.")
    servers = get("/users/@me/guilds")
    server = next((s for s in servers if not SERVER or SERVER in (s["id"], s["name"])), None)
    if server is None:
        sys.exit("The bot is not a member of the server yet.")
    rooms, taken, unread = [], set(), []
    channels = get(f"/guilds/{server['id']}/channels")
    home = section(channels)
    for c in sorted(channels, key=lambda c: c.get("position", 0)):
        if c.get("type") not in (0, 5) or hidden(c, server["id"]):
            continue
        k, inside = kind(c.get("name", "")), home is not None and c.get("parent_id") == home
        if k is None and not inside:
            continue
        try:
            messages = get(f"/channels/{c['id']}/messages?limit={MESSAGES}")
        except urllib.error.HTTPError as error:
            unread.append(f"{c['name']} ({error.code})")
            continue
        # Discord's own lines ("X follows this channel", "X pinned a message") and what was deleted at its source are no news.
        messages = [m for m in messages if m.get("type", 0) in (0, 19, 20, 23) and text(m) != "[Original Message Deleted]"]
        # A channel of the server's own with a like name is not ARK's.
        ark = k not in (None, "boss") and k not in taken and (not messages or any(m["author"]["username"].startswith("ARK") for m in messages))
        if not ark and k != "boss" and not inside:
            continue
        if ark:
            taken.add(k)
        said = [{"id": m["id"], "who": m["author"]["username"], "t": text(m) or "🖼 صورة", "img": picture(m)} for m in messages if text(m) or picture(m)]
        rooms.append({"key": k if ark else c["id"], "name": c["name"], "messages": said})
    if not rooms:
        sys.exit("No channel could be read: " + (", ".join(unread) or "none has a fitting name"))
    if not any(r["messages"] for r in rooms):
        sys.exit("The messages came without text: turn on Message Content Intent for the bot.")
    with open("feed.json", "w", encoding="utf-8") as f:
        json.dump({"v": 1, "server": server["name"], "rooms": rooms}, f, ensure_ascii=False, indent=1)
    print("Published:", ", ".join(f"{r['name']} {len(r['messages'])}" for r in rooms), "| not readable:", ", ".join(unread) or "none")


main()
