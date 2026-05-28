import asyncio
import logging

logging.basicConfig(level=logging.INFO)

from bot.instance import bot as max_bot, dp
import bot.handlers_common  # noqa: F401 — регистрирует хендлеры через декораторы

if __name__ == "__main__":
    asyncio.run(dp.start_polling(max_bot))
