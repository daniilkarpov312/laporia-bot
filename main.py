
import asyncio
import os

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton

TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в переменных окружения")

bot = Bot(token=TOKEN)
dp = Dispatcher()

main_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🐾 Мои питомцы")],
        [KeyboardButton(text="📅 Ежедневные задания")],
        [KeyboardButton(text="📖 Дневник")],
        [KeyboardButton(text="⚖️ История веса")],
        [KeyboardButton(text="🗓 Календарь и напоминания")],
        [KeyboardButton(text="🏆 Достижения")],
        [KeyboardButton(text="ℹ️ Помощь")]
    ],
    resize_keyboard=True
)


@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "Привет! 🐾\n\n"
        "Добро пожаловать в «Лапорию»!\n"
        "Здесь ты сможешь вести профили своих питомцев, "
        "выполнять задания, записывать важные события "
        "и следить за достижениями.\n\n"
        "Выбери нужный раздел в меню ниже ❤️",
        reply_markup=main_menu
    )


@dp.message(Command("help"))
@dp.message(F.text == "ℹ️ Помощь")
async def help_message(message: Message):
    await message.answer(
        "🐾 Лапория — помощник для владельцев кошек и собак.\n\n"
        "Используй меню, чтобы перейти к нужному разделу.\n"
        "Если возникнут вопросы, напиши нам."
    )


@dp.message()
async def menu_handler(message: Message):
    sections = {
        "🐾 Мои питомцы": "Здесь будут профили твоих питомцев.",
        "📅 Ежедневные задания": "Здесь будут ежедневные задания и активности.",
        "📖 Дневник": "Здесь можно будет вести дневник питомца.",
        "⚖️ История веса": "Здесь будет сохраняться история веса.",
        "🗓 Календарь и напоминания": "Здесь будут календарь и твои напоминания.",
        "🏆 Достижения": "Здесь будут уровни, XP и достижения."
    }

    text = sections.get(message.text)

    if text:
        await message.answer(text, reply_markup=main_menu)
    else:
        await message.answer(
            "Выбери раздел с помощью кнопок меню 🐾",
            reply_markup=main_menu
        )


async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
