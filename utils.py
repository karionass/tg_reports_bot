from aiogram import Bot


async def send_long(bot: Bot, chat_id: int, text: str, parse_mode: str = "HTML", limit: int = 4096):
    if len(text) <= limit:
        await bot.send_message(chat_id, text, parse_mode=parse_mode)
        return
    chunks, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > limit:
            if current:
                chunks.append(current)
            current = line
        else:
            current = (current + "\n" + line).lstrip("\n")
    if current:
        chunks.append(current)
    for chunk in chunks:
        await bot.send_message(chat_id, chunk, parse_mode=parse_mode)
