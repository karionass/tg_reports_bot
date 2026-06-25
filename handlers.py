import logging
from datetime import datetime, timezone

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery

from config import config
from database import save_message, get_stats, get_last_report, reset_database
from analyzer import generate_report, classify_pending
from utils import send_long


logger = logging.getLogger(__name__)
router = Router()


def is_recipient(message: Message) -> bool:
    return message.from_user and message.from_user.id == config.RECIPIENT_ID


@router.message(F.chat.type.in_({"group", "supergroup"}))
async def on_group_message(message: Message):
    """Silently save every text message from monitored groups."""
    text = message.text or message.caption
    if not text or len(text.strip()) < 3:
        return

    sender = message.from_user
    sender_name = "Unknown"
    if sender:
        parts = [sender.first_name or "", sender.last_name or ""]
        sender_name = " ".join(p for p in parts if p).strip() or f"user_{sender.id}"

    chat = message.chat
    chat_title = chat.title or str(chat.id)
    date = message.date.isoformat() if message.date else datetime.now(timezone.utc).isoformat()

    saved = await save_message(
        message_id=message.message_id,
        chat_id=chat.id,
        chat_title=chat_title,
        sender_id=sender.id if sender else 0,
        sender_name=sender_name,
        text=text.strip(),
        date=date,
    )
    if saved:
        logger.debug("Saved msg %d from [%s]", message.message_id, chat_title)


@router.message(Command("start"), F.chat.type == "private")
async def cmd_start(message: Message):
    if not is_recipient(message):
        await message.answer("⛔ Нет доступа.")
        return
    await message.answer(
        "👋 <b>Support Monitor Bot</b>\n\n"
        "Я слежу за чатами и анализирую обращения.\n\n"
        "<b>Команды:</b>\n"
        "/report — отчёт за весь период\n"
        "/report_days 7 — отчёт за N дней\n"
        "/classify — классифицировать новые сообщения\n"
        "/stats — статистика по категориям\n"
        "/last — последний отчёт\n"
        "/clear_data — очистить базу данных",
        parse_mode="HTML",
    )


@router.message(Command("stats"), F.chat.type == "private")
async def cmd_stats(message: Message):
    if not is_recipient(message):
        return
    s = await get_stats()
    chats_str = "\n".join(f"  • {name}: {cnt}" for name, cnt in s["chats"].items()) or "  (нет данных)"
    text = (
        "📊 <b>Статистика</b>\n\n"
        f"📝 Всего сообщений: <b>{s['total']}</b>\n"
        f"🐛 Баги: <b>{s['bugs']}</b>\n"
        f"❓ Вопросы: <b>{s['questions']}</b>\n"
        f"😤 Жалобы: <b>{s['complaints']}</b>\n"
        f"💡 Фичи: <b>{s['features']}</b>\n"
        f"💬 Оффтоп: <b>{s['offtopic']}</b>\n"
        f"⏳ Не классифицировано: <b>{s['unclassified']}</b>\n\n"
        f"📋 Отчётов создано: <b>{s['reports']}</b>\n\n"
        f"<b>Чаты:</b>\n{chats_str}"
    )
    await message.answer(text, parse_mode="HTML")


@router.message(Command("classify"), F.chat.type == "private")
async def cmd_classify(message: Message):
    if not is_recipient(message):
        return
    wait = await message.answer("🤖 Классифицирую...")
    count = await classify_pending()
    if count:
        await wait.edit_text(f"✅ Классифицировано: <b>{count}</b> сообщений", parse_mode="HTML")
    else:
        await wait.edit_text("✅ Нет новых сообщений для классификации.")


@router.message(Command("report"), F.chat.type == "private")
async def cmd_report(message: Message):
    if not is_recipient(message):
        return
    wait = await message.answer("⏳ Классифицирую и генерирую отчёт...")
    report = await generate_report()
    if not report:
        await wait.edit_text("ℹ️ Нет данных для отчёта. Убедись что бот добавлен в чаты.")
        return
    await wait.delete()
    await send_long(message.bot, message.chat.id, report)


@router.message(Command("report_days"), F.chat.type == "private")
async def cmd_report_days(message: Message):
    if not is_recipient(message):
        return
    parts = (message.text or "").split()
    try:
        days = int(parts[1]) if len(parts) > 1 else 7
        if not 1 <= days <= 365:
            raise ValueError
    except ValueError:
        await message.answer("Использование: /report_days 7")
        return
    wait = await message.answer(f"⏳ Отчёт за последние <b>{days}</b> дн...", parse_mode="HTML")
    report = await generate_report(period_days=days)
    if not report:
        await wait.edit_text("ℹ️ Нет данных за этот период.")
        return
    await wait.delete()
    await send_long(message.bot, message.chat.id, report)


@router.message(Command("last"), F.chat.type == "private")
async def cmd_last(message: Message):
    if not is_recipient(message):
        return
    report = await get_last_report()
    if not report:
        await message.answer("ℹ️ Отчётов пока нет. Используй /report.")
        return
    header = (
        f"📋 <b>Последний отчёт</b>\n"
        f"📅 {report['period_from']} — {report['period_to']}\n"
        f"🕐 {report['created_at'][:16]}\n\n"
    )
    await send_long(message.bot, message.chat.id, header + report["content"])


@router.message(Command("clear_data"), F.chat.type == "private")
async def cmd_clear_data(message: Message):
    if not is_recipient(message):
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Да, удалить всё", callback_data="confirm_clear")],
        [InlineKeyboardButton(text="Отмена", callback_data="cancel_clear")]
    ])
    await message.answer("⚠️ Вы уверены, что хотите удалить ВСЕ сообщения и отчеты из базы данных?", reply_markup=keyboard)


@router.callback_query(F.data.in_({"confirm_clear", "cancel_clear"}))
async def process_clear_callback(callback: CallbackQuery):
    await callback.answer()

    if callback.data == "confirm_clear":
        await reset_database()
        await callback.message.edit_text("База данных успешно очищена.")
    else:
        await callback.message.edit_text("Операция отменена.")