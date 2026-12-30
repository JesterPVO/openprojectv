import json
import logging
import random
import time
from pathlib import Path

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import (Application, CallbackQueryHandler, ChatMemberHandler,
                          CommandHandler, ContextTypes, MessageHandler, filters)

# ====== PON TU TOKEN AQUÍ ======
BOT_TOKEN = "8982446764:AAGQ8bDH4QTxf3kdY1PAQW6xRlvOQ_YbDN4"
# ===============================

COOLDOWN = 300  # una respuesta por usuario cada 5 minutos

CONFIG = Path(__file__).with_name("config_es.json")
db = {"users": {}, "groups": {}}  # ajustes por usuario y dueño de cada grupo
if CONFIG.exists():
    db.update(json.loads(CONFIG.read_text(encoding="utf-8")))

last_sent = {}


def save():
    CONFIG.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")


def settings(user_id):
    return db["users"].setdefault(str(user_id), {"replies": ["", "", ""], "link": "", "on": True})


def panel(data):
    mark = lambda v: "✅" if v else "➕"
    rows = [[Btn(f"{mark(r)} Respuesta {i + 1}", callback_data=f"set:{i}")]
            for i, r in enumerate(data["replies"])]
    rows.append([Btn(f"{mark(data['link'])} Enlace de invitación", callback_data="set:link")])
    rows.append([Btn("👀 Vista previa", callback_data="preview"),
                 Btn("🟢 Activado" if data["on"] else "🔴 Desactivado", callback_data="toggle")])
    return InlineKeyboardMarkup(rows)


def join_button(link):
    return InlineKeyboardMarkup([[Btn("🔗 Unirme", url=link)]])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("edit", None)
    await update.message.reply_text(
        "⚙️ Panel de ajustes\n\nConfigura tus respuestas y tu enlace, "
        "y después añádeme a tu grupo.",
        reply_markup=panel(settings(update.effective_user.id)))


async def buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = settings(q.from_user.id)

    if q.data.startswith("set:"):
        key = q.data.split(":")[1]
        context.user_data["edit"] = key
        what = "el enlace de invitación" if key == "link" else f"el texto de la respuesta {int(key) + 1}"
        await q.message.reply_text(f"Envíame {what}:")
    elif q.data == "toggle":
        data["on"] = not data["on"]
        save()
        await q.edit_message_reply_markup(panel(data))
    elif q.data == "preview":
        text = "\n\n".join(f"{i + 1}. {r or '(vacío)'}" for i, r in enumerate(data["replies"]))
        await q.message.reply_text(f"{text}\n\nEnlace: {data['link'] or '(vacío)'}")


async def user_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    key = context.user_data.get("edit")
    if key is None:
        return
    data = settings(update.effective_user.id)
    text = update.message.text.strip()
    if key == "link":
        if not text.startswith("https://t.me/"):
            await update.message.reply_text("El enlace debe empezar con https://t.me/")
            return
        data["link"] = text
    else:
        data["replies"][int(key)] = text
    save()
    context.user_data.pop("edit")
    await update.message.reply_text("✅ Guardado", reply_markup=panel(data))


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
    if owner is None or user is None or user.is_bot or user.id == owner or msg.sender_chat:
        return
    data = settings(owner)
    replies = [r for r in data["replies"] if r]
    if not data["on"] or not replies or not data["link"]:
        return

    key = (msg.chat_id, user.id)
    now = time.monotonic()
    if now - last_sent.get(key, float("-inf")) < COOLDOWN:
        return
    last_sent[key] = now

    text = random.choice(replies)
    markup = join_button(data["link"])
    await msg.reply_text(text, reply_markup=markup)

    # El privado solo llega si el usuario ya inició el bot
    try:
        await context.bot.send_message(user.id, text, reply_markup=markup)
    except TelegramError:
        pass


def main():
    logging.basicConfig(level=logging.WARNING)
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler(["start", "panel"], start, filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(buttons))
    app.add_handler(ChatMemberHandler(added_to_group, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(
        filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE
        & filters.TEXT & ~filters.COMMAND, user_input))
    app.add_handler(MessageHandler(
        filters.UpdateType.MESSAGE & filters.ChatType.GROUPS
        & ~filters.COMMAND & ~filters.StatusUpdate.ALL, group_message))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
