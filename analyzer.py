import json
import logging
from collections import defaultdict, Counter
from datetime import datetime, timedelta, timezone

import httpx

from config import config
from database import (
    get_unclassified, update_classifications,
    get_messages_since, get_last_report_date, save_report,
)

logger = logging.getLogger(__name__)

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "{model}:generateContent?key={key}"
)


async def _gemini(prompt: str, system: str, max_tokens: int = 3000) -> str:
    url = GEMINI_URL.format(model=config.GEMINI_MODEL, key=config.GEMINI_API_KEY)
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.2},
    }
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(url, json=payload)
        resp.raise_for_status()
    return resp.json()["candidates"][0]["content"]["parts"][0]["text"]


# ── Classify ──────────────────────────────────────────────────────────────────

CLASSIFY_SYSTEM = """Ты — классификатор сообщений службы поддержки.
Для каждого сообщения верни JSON с полями:
- "id": число
- "category": "bug" | "question" | "complaint" | "feature" | "offtopic" | "other"
- "priority": "high" | "medium" | "low"

Категории:
- bug: ошибка, сбой, что-то не работает
- question: как сделать, как пользоваться
- complaint: жалоба на сервис, не технический баг
- feature: запрос новой функции или улучшения
- offtopic: не относится к поддержке
- other: всё остальное

Приоритет:
- high: критично, сервис недоступен, потеря данных
- medium: мешает работе, есть обходное решение
- low: пожелание, косметика, вопрос

Верни ТОЛЬКО JSON-массив, без markdown и пояснений."""


async def classify_pending() -> int:
    messages = await get_unclassified(limit=200)
    if not messages:
        return 0
    payload = [{"id": m["id"], "text": m["text"][:400]} for m in messages]
    prompt = f"Классифицируй:\n{json.dumps(payload, ensure_ascii=False)}"
    try:
        raw = await _gemini(prompt, CLASSIFY_SYSTEM, max_tokens=2000)
        raw = raw.strip()
        if "```" in raw:
            parts = raw.split("```")
            raw = parts[1] if len(parts) > 1 else parts[0]
            if raw.startswith("json"):
                raw = raw[4:]
        items = json.loads(raw.strip())
        await update_classifications(items)
        logger.info("Classified %d messages", len(items))
        return len(items)
    except Exception as e:
        logger.error("Classify error: %s", e)
        return 0


# ── Report ────────────────────────────────────────────────────────────────────

REPORT_SYSTEM = """Ты — аналитик службы поддержки. Составь отчёт на русском языке.

Структура:
1. 📊 <b>Общая сводка</b> — период, кол-во по категориям, из каких чатов
2. 👾 <b>Баги</b> — сколько, топ-3 с кратким описанием
3. ❓ <b>Вопросы</b> — сколько, частые темы
4. 💢 <b>Жалобы</b> — сколько, основные претензии
5. 💡 <b>Запросы фич</b> — сколько, что просят
6. 🔥 <b>Критические проблемы</b> — high priority список
7. 📈 <b>Выводы и рекомендации</b>

Используй HTML для Telegram: <b>жирный</b>, <i>курсив</i>. Без markdown."""


async def generate_report(period_days: int | None = None) -> str | None:
    await classify_pending()

    if period_days:
        since = (datetime.now(timezone.utc) - timedelta(days=period_days)).isoformat()
    else:
        last_date = await get_last_report_date()
        if last_date:
            since = last_date
        else:
            since = "2000-01-01T00:00:00" 

    messages = await get_messages_since(since)
    if not messages:
        return None

    period_from = messages[0]["date"][:10]
    period_to   = messages[-1]["date"][:10]

    cat_counts  = Counter(m["category"] for m in messages)
    pri_counts  = Counter(m["priority"] for m in messages)
    chats       = list({m.get("chat_title") or str(m["chat_id"]) for m in messages})

    stats = (
        f"Период: {period_from} — {period_to}\n"
        f"Всего: {len(messages)}\n"
        f"Категории: {dict(cat_counts)}\n"
        f"Приоритеты: {dict(pri_counts)}\n"
        f"Чаты: {chats}\n"
    )

    by_cat: dict[str, list] = defaultdict(list)
    for m in messages:
        by_cat[m["category"]].append(m)

    samples = ""
    for cat, msgs in by_cat.items():
        samples += f"\n## {cat.upper()} ({len(msgs)})\n"
        for m in msgs[:12]:
            samples += (
                f"[{m['date'][:10]}][{m.get('chat_title','')}]"
                f" {m.get('sender_name','?')}: {m['text'][:250]}\n---\n"
            )

    try:
        text = await _gemini(f"Статистика:\n{stats}\nПримеры:\n{samples}", REPORT_SYSTEM)
        await save_report(period_from, period_to, text)
        return text
    except Exception as e:
        logger.error("Report error: %s", e)
        return None
