import html
import json
import logging
import random
import time
from pathlib import Path

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import (Application, CallbackQueryHandler, ChatMemberHandler,
                          CommandHandler, ContextTypes, MessageHandler, filters)

# ====== PUT YOUR TOKEN HERE ======
BOT_TOKEN = "8982446764:AAFGc5agbLxXIiLQvlGiJIaVckepVVvWX4U"
# ===============================

COOLDOWN = 30  # seconds between replies to the same user

CONFIG = Path(__file__).with_name("config_es.json")
db = {"users": {}, "groups": {}}  # per-user settings and owner of each group
if CONFIG.exists():
    db.update(json.loads(CONFIG.read_text(encoding="utf-8")))

last_sent = {}


def save():
    CONFIG.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def settings(user_id):
    data = db["users"].setdefault(str(user_id), {})
    defaults = {"replies": ["", "", ""], "link": "", "on": True,
                "w_on": False, "w_text": "👋 Welcome {name} to {group}!",
                "w_photo": "", "w_buttons": [], "w_clean": True,
                "del_join": False, "del_leave": False}
    for key, value in defaults.items():
        data.setdefault(key, value)
    return data


def welcome_panel(data):
    def switch(label, key):
        return Btn(f"{'🟢' if data[key] else '🔴'} {label}", callback_data=f"w:t:{key}")
    return InlineKeyboardMarkup([
        [switch("Welcome", "w_on")],
        [Btn("✏️ Text", callback_data="w:e:wtext"), Btn("🖼 Image", callback_data="w:e:wphoto")],
        [Btn("🔘 Buttons", callback_data="w:e:wbtn"), Btn("👀 Preview", callback_data="w:preview")],
        [switch("Delete previous welcome", "w_clean")],
        [switch("Delete join message", "del_join")],
        [switch("Delete leave message", "del_leave")],
        [Btn("🗑 Remove image", callback_data="w:clear:w_photo"),
         Btn("🗑 Remove buttons", callback_data="w:clear:w_buttons")],
        [Btn("⬅️ Back", callback_data="w:back")]])


async def send_welcome(bot, chat_id, data, user, group):
    text = (html.escape(data["w_text"])
            .replace("{name}", user.mention_html())
            .replace("{group}", html.escape(group)))
    rows = [[Btn(label, url=url)] for label, url in data["w_buttons"]]
    markup = InlineKeyboardMarkup(rows) if rows else None
    if data["w_photo"]:
        return await bot.send_photo(chat_id, data["w_photo"], caption=text,
                                    parse_mode="HTML", reply_markup=markup)
    return await bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)


async def service_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    owner = db["groups"].get(str(msg.chat_id))
    if owner is None:
        return
    data = settings(owner)
    newcomers = [u for u in msg.new_chat_members if not u.is_bot]

    if data["w_on"]:
        for user in newcomers:
            sent = await send_welcome(context.bot, msg.chat_id, data, user, msg.chat.title)
            last = db.setdefault("last", {})
            old = last.get(str(msg.chat_id))
            last[str(msg.chat_id)] = sent.message_id
            save()
            if data["w_clean"] and old:
                try:
                    await context.bot.delete_message(msg.chat_id, old)
                except TelegramError:
                    pass

    if (msg.new_chat_members and data["del_join"]) or (msg.left_chat_member and data["del_leave"]):
        try:
            await msg.delete()
        except TelegramError:
            pass


def panel(data):
    mark = "✅" if data["link"] else "➕"
    return InlineKeyboardMarkup([
        [Btn("💬 Reply settings", callback_data="r:menu")],
        [Btn(f"{mark} Invite link", callback_data="set:link")],
        [Btn("👋 Welcome settings", callback_data="w:menu")]])


def reply_panel(data):
    rows = [[Btn("🟢 Auto reply: ON" if data["on"] else "🔴 Auto reply: OFF",
                 callback_data="toggle")]]
    for i, reply in enumerate(data["replies"]):
        rows.append([Btn(f"{'✏️ Edit' if reply else '➕ Add'} reply {i + 1}", callback_data=f"set:{i}"),
                     Btn("🗑 Delete", callback_data=f"r:del:{i}")])
    rows.append([Btn("👀 Preview", callback_data="preview"),
                 Btn("⬅️ Back", callback_data="w:back")])
    return InlineKeyboardMarkup(rows)


def join_button(link):
    return InlineKeyboardMarkup([[Btn("🔗 Join", url=link)]])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("edit", None)
    if context.args and context.args[0].startswith("g"):
        owner = db["groups"].get(context.args[0][1:])
        link = settings(owner)["link"] if owner else ""
        if link:
            await update.message.reply_text(
                f"🔗 Your invite link:\n{link}", reply_markup=join_button(link))
            return
    name = html.escape(update.effective_user.first_name)
    await update.message.reply_text(
        f"✨ <b>Welcome, {name}!</b> ✨\n"
        "🔵 I am <b>Gojo</b>\n"
        "━━━━━━━━━━━━━━━\n"
        "🤖 <i>Your auto-invite assistant</i>\n\n"
        "💬 Set <b>3 replies</b>\n"
        "🔗 Add your <b>invite link</b>\n"
        "👥 Add me to your <b>group</b>\n"
        "🩺 Send /check in the group to test\n"
        "━━━━━━━━━━━━━━━\n"
        "👇 <b>Start setup below</b>",
        parse_mode="HTML",
        reply_markup=panel(settings(update.effective_user.id)))


async def is_group_admin(update, context):
    member = await context.bot.get_chat_member(update.effective_chat.id, update.effective_user.id)
    return member.status in ("administrator", "creator")


async def activate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_group_admin(update, context):
        await update.message.reply_text("❌ Only a group admin can use /activate (not as anonymous).")
        return
    db["groups"][str(update.effective_chat.id)] = update.effective_user.id
    save()
    await update.message.reply_text("✅ Activated with your settings. Send /check to test.")


async def check(update: Update, context: ContextTypes.DEFAULT_TYPE):
    owner = db["groups"].get(str(update.effective_chat.id))
    if owner is None:
        await update.message.reply_text("❌ Group not linked. A group admin should send /activate")
        return
    data = settings(owner)
    me = await context.bot.get_me()
    member = await context.bot.get_chat_member(update.effective_chat.id, me.id)
    reads = me.can_read_all_group_messages or member.status == "administrator"
    mark = lambda ok: "✅" if ok else "❌"
    await update.message.reply_text(
        f"{mark(reads)} Can read messages (if ❌: BotFather /setprivacy → Disable, then re-add me)\n"
        f"{mark(any(data['replies']))} At least one reply saved\n"
        f"{mark(data['link'])} Invite link saved\n"
        f"{mark(data['on'])} Turned on")


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = settings(q.from_user.id)

    if q.data.startswith("r:"):
        parts = q.data.split(":")
        if parts[1] == "del":
            data["replies"][int(parts[2])] = ""
            save()
            await q.message.reply_text(f"🗑 Reply {int(parts[2]) + 1} deleted")
        else:
            await q.edit_message_reply_markup(reply_panel(data))
    elif q.data.startswith("w:"):
        parts = q.data.split(":")
        action = parts[1]
        if action == "e":
            context.user_data["edit"] = parts[2]
            prompts = {
                "wtext": "Send the text (max 800). You can use {name} and {group}",
                "wphoto": "Send the image (as a photo)",
                "wbtn": "Send one button per line:\nChannel - https://t.me/yourchannel"}
            await q.message.reply_text(prompts[parts[2]])
        elif action == "preview":
            await send_welcome(context.bot, q.message.chat.id, data, q.from_user, "Your group")
        elif action == "back":
            await q.edit_message_reply_markup(panel(data))
        else:
            if action == "t":
                data[parts[2]] = not data[parts[2]]
            elif action == "clear":
                data[parts[2]] = "" if parts[2] == "w_photo" else []
            save()
            if action == "clear":
                await q.message.reply_text("✅ Removed")
            if action != "clear":
                await q.edit_message_reply_markup(welcome_panel(data))
    elif q.data.startswith("set:"):
        key = q.data.split(":")[1]
        context.user_data["edit"] = key
        what = "the invite link" if key == "link" else f"the text for reply {int(key) + 1}"
        await q.message.reply_text(f"Send me {what}:")
    elif q.data == "toggle":
        data["on"] = not data["on"]
        save()
        await q.edit_message_reply_markup(reply_panel(data))
    elif q.data == "preview":
        text = "\n\n".join(f"{i + 1}. {r or '(empty)'}" for i, r in enumerate(data["replies"]))
        await q.message.reply_text(f"{text}\n\nLink: {data['link'] or '(empty)'}")


async def user_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    key = context.user_data.get("edit")
    if key is None:
        return
    data = settings(update.effective_user.id)
    msg = update.message
    if key == "wphoto":
        if not msg.photo:
            await msg.reply_text("Please send a photo.")
            return
        data["w_photo"] = msg.photo[-1].file_id
    elif not msg.text:
        await msg.reply_text("Please send text.")
        return
    text = (msg.text or "").strip()
    if key == "wphoto":
        pass
    elif key == "wtext":
        if len(text) > 800:
            await msg.reply_text("Maximum 800 characters.")
            return
        data["w_text"] = text
    elif key == "wbtn":
        pairs = [line.rsplit(" - ", 1) for line in text.splitlines() if line.strip()]
        if not all(len(x) == 2 and x[1].strip().startswith("https://") for x in pairs):
            await msg.reply_text("Format: Name - https://link")
            return
        data["w_buttons"] = [[a.strip(), b.strip()] for a, b in pairs]
    elif key == "link":
        if not text.startswith("https://t.me/"):
            await update.message.reply_text("The link must start with https://t.me/")
            return
        data["link"] = text
    else:
        data["replies"][int(key)] = text
    save()
    context.user_data.pop("edit")
    await msg.reply_text("✅ Saved", reply_markup=welcome_panel(data) if key.startswith("w")
                         else panel(data) if key == "link" else reply_panel(data))


async def added_to_group(update: Update, context: ContextTypes.DEFAULT_TYPE):
    change = update.my_chat_member
    if change.chat.type not in ("group", "supergroup"):
        return
    was_out = change.old_chat_member.status in ("left", "kicked")
    is_in = change.new_chat_member.status in ("member", "administrator")
    if was_out and is_in:
        db["groups"][str(change.chat.id)] = change.from_user.id
        save()


async def group_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    user = msg.from_user
    owner = db["groups"].get(str(msg.chat_id))
    if owner is None or user is None or user.is_bot or msg.sender_chat:
        return
    data = settings(owner)
    replies = [r for r in data["replies"] if r]
    if not data["on"] or not (replies or data["link"]):
        return

    key = (msg.chat_id, user.id)
    now = time.monotonic()
    if now - last_sent.get(key, float("-inf")) < COOLDOWN:
        return
    last_sent[key] = now

    text = random.choice(replies) if replies else "👋 Hello!"
    markup = None
    if data["link"]:
        try:
            await context.bot.send_message(
                user.id, f"{text}\n\n🔗 {data['link']}", reply_markup=join_button(data["link"]))
            markup = join_button(data["link"])
            text += "\n\n📩 I sent you the link in DM."
        except TelegramError:
            # User has not started the bot yet: button to open DM
            url = f"https://t.me/{context.bot.username}?start=g{msg.chat_id}"
            markup = InlineKeyboardMarkup([[Btn("📩 Get link in DM", url=url)]])
    await msg.reply_text(text, reply_markup=markup)


def main():
    logging.basicConfig(level=logging.WARNING)
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler(["start", "panel"], start, filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(CommandHandler("activate", activate, filters.ChatType.GROUPS))
    app.add_handler(CommandHandler("check", check, filters.ChatType.GROUPS))
    app.add_handler(ChatMemberHandler(added_to_group, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(
        filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE
        & (filters.TEXT | filters.PHOTO) & ~filters.COMMAND, user_input))
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS | filters.StatusUpdate.LEFT_CHAT_MEMBER,
        service_message))
    app.add_handler(MessageHandler(
        filters.UpdateType.MESSAGE & filters.ChatType.GROUPS
        & ~filters.COMMAND & ~filters.StatusUpdate.ALL, group_message))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
