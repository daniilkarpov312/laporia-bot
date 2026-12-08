
import asyncio
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    Message,
    CallbackQuery,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)

import database


TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в переменных окружения")

bot = Bot(token=TOKEN)
dp = Dispatcher()


# Главное меню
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


# Клавиатура для отмены
cancel_menu = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="❌ Отмена")]
    ],
    resize_keyboard=True
)


# Состояния добавления питомца
class AddPet(StatesGroup):
    animal_type = State()
    name = State()
    age_type = State()
    birth_date = State()
    approximate_age = State()
    gender = State()
    breed = State()
    weight = State()


# Запуск бота
@dp.message(Command("start"))
async def start(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "Привет! 🐾\n\n"
        "Добро пожаловать в «Лапорию»!\n\n"
        "Здесь ты сможешь вести профили своих питомцев, "
        "выполнять задания, записывать важные события "
        "и следить за достижениями.\n\n"
        "Выбери нужный раздел ❤️",
        reply_markup=main_menu
    )


# Отмена заполнения анкеты
@dp.message(F.text == "❌ Отмена")
async def cancel_add(message: Message, state: FSMContext):
    await state.clear()

    await message.answer(
        "Добавление питомца отменено.",
        reply_markup=main_menu
    )


# Раздел Мои питомцы
@dp.message(F.text == "🐾 Мои питомцы")
async def pets_menu(message: Message, state: FSMContext):
    await state.clear()

    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Добавить питомца",
                    callback_data="add_pet"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📋 Мои карточки",
                    callback_data="list_pets"
                )
            ]
        ]
    )

    await message.answer(
        "🐾 Мои питомцы\n\n"
        "Здесь можно добавлять животных и "
        "просматривать их личные карточки.",
        reply_markup=keyboard
    )


# Начало добавления питомца
@dp.callback_query(F.data == "add_pet")
async def add_pet_start(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(AddPet.animal_type)

    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="🐱 Кошка"),
                KeyboardButton(text="🐶 Собака")
            ],
            [KeyboardButton(text="❌ Отмена")]
        ],
        resize_keyboard=True
    )

    await callback.message.answer(
        "Шаг 1 из 7.\n\n"
        "Кого будем добавлять?",
        reply_markup=keyboard
    )
    await callback.answer()


# Выбор вида животного
@dp.message(AddPet.animal_type)
async def choose_animal(message: Message, state: FSMContext):
    if message.text == "🐱 Кошка":
        animal_type = "Кошка"
    elif message.text == "🐶 Собака":
        animal_type = "Собака"
    else:
        await message.answer("Выбери кошку или собаку кнопкой.")
        return

    await state.update_data(animal_type=animal_type)
    await state.set_state(AddPet.name)

    await message.answer(
        "Шаг 2 из 7.\n\n"
        "Как зовут питомца?",
        reply_markup=cancel_menu
    )


# Ввод клички
@dp.message(AddPet.name)
async def enter_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()

    if not name or len(name) > 40:
        await message.answer("Введи кличку длиной до 40 символов.")
        return

    await state.update_data(name=name)
    await state.set_state(AddPet.age_type)

    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📅 Точная дата рождения")],
            [KeyboardButton(text="🐾 Примерный возраст")],
            [KeyboardButton(text="⏭ Пропустить")],
            [KeyboardButton(text="❌ Отмена")]
        ],
        resize_keyboard=True
    )

    await message.answer(
        "Шаг 3 из 7.\n\n"
        "Как укажем возраст питомца?",
        reply_markup=keyboard
    )


# Выбор способа указания возраста
@dp.message(AddPet.age_type)
async def choose_age_type(message: Message, state: FSMContext):
    if message.text == "📅 Точная дата рождения":
        await state.set_state(AddPet.birth_date)

        await message.answer(
            "Введи дату рождения в формате ДД.ММ.ГГГГ.\n"
            "Например: 15.08.2026"
        )

    elif message.text == "🐾 Примерный возраст":
        await state.set_state(AddPet.approximate_age)

        await message.answer(
            "Укажи примерный возраст.\n\n"
            "Например: 2 месяца, 1 год или около 3 лет."
        )

    elif message.text == "⏭ Пропустить":
        await state.update_data(
            birth_date=None,
            approximate_age=None
        )
        await ask_gender(message, state)

    else:
        await message.answer("Выбери один из вариантов кнопкой.")


# Точная дата рождения
@dp.message(AddPet.birth_date)
async def enter_birth_date(message: Message, state: FSMContext):
    try:
        date = datetime.strptime(message.text.strip(), "%d.%m.%Y")

        if date.date() > datetime.now().date():
            await message.answer("Дата рождения не может быть в будущем.")
            return

    except (ValueError, AttributeError):
        await message.answer(
            "Не удалось распознать дату.\n"
            "Используй формат ДД.ММ.ГГГГ, например 15.08.2026."
        )
        return

    await state.update_data(
        birth_date=date.strftime("%Y-%m-%d"),
        approximate_age=None
    )

    await ask_gender(message, state)


# Примерный возраст
@dp.message(AddPet.approximate_age)
async def enter_approximate_age(message: Message, state: FSMContext):
    age = (message.text or "").strip()

    if not age or len(age) > 50:
        await message.answer(
            "Укажи возраст коротко, например: 2 месяца."
        )
        return

    await state.update_data(
        birth_date=None,
        approximate_age=age
    )

    await ask_gender(message, state)


# Выбор пола
async def ask_gender(message: Message, state: FSMContext):
    await state.set_state(AddPet.gender)

    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text="♂️ Мальчик"),
                KeyboardButton(text="♀️ Девочка")
            ],
            [KeyboardButton(text="⏭ Пропустить")],
            [KeyboardButton(text="❌ Отмена")]
        ],
        resize_keyboard=True
    )

    await message.answer(
        "Шаг 4 из 7.\n\n"
        "Укажи пол питомца.",
        reply_markup=keyboard
    )


@dp.message(AddPet.gender)
async def enter_gender(message: Message, state: FSMContext):
    options = {
        "♂️ Мальчик": "Мальчик",
        "♀️ Девочка": "Девочка",
        "⏭ Пропустить": None
    }

    if message.text not in options:
        await message.answer("Выбери вариант кнопкой.")
        return

    await state.update_data(gender=options[message.text])
    await state.set_state(AddPet.breed)

    await message.answer(
        "Шаг 5 из 7.\n\n"
        "Укажи породу питомца или нажми «Пропустить».",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="⏭ Пропустить")],
                [KeyboardButton(text="❌ Отмена")]
            ],
            resize_keyboard=True
        )
    )


# Ввод породы
@dp.message(AddPet.breed)
async def enter_breed(message: Message, state: FSMContext):
    breed = (message.text or "").strip()

    if breed == "⏭ Пропустить":
        breed = None
    elif not breed or len(breed) > 60:
        await message.answer("Укажи породу до 60 символов или пропусти.")
        return

    await state.update_data(breed=breed)
    await state.set_state(AddPet.weight)

    await message.answer(
        "Шаг 6 из 7.\n\n"
        "Укажи вес питомца в килограммах.\n"
        "Например: 3.5\n\n"
        "Если не знаешь вес, нажми «Пропустить»."
    )


# Ввод веса
@dp.message(AddPet.weight)
async def enter_weight(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    if text == "⏭ Пропустить":
        weight = None
    else:
        try:
            weight = float(text.replace(",", "."))

            if not 0 < weight <= 200:
                await message.answer(
                    "Введи вес от 0 до 200 кг или нажми «Пропустить»."
                )
                return

        except ValueError:
            await message.answer(
                "Введи вес числом, например 3.5, или нажми «Пропустить»."
            )
            return

    await state.update_data(weight=weight)
    data = await state.get_data()

    await database.add_pet(
        user_id=message.from_user.id,
        name=data["name"],
        animal_type=data["animal_type"],
        birth_date=data.get("birth_date"),
        approximate_age=data.get("approximate_age"),
        gender=data.get("gender"),
        breed=data.get("breed"),
        weight=data.get("weight")
    )

    await state.clear()

    await message.answer(
        "Шаг 7 из 7.\n\n"
        "🎉 Питомец успешно добавлен!\n\n"
        f"🐾 Кличка: {data['name']}\n"
        f"Вид: {data['animal_type']}\n"
        f"Возраст: {data.get('approximate_age') or data.get('birth_date') or 'Не указан'}\n"
        f"Пол: {data.get('gender') or 'Не указан'}\n"
        f"Порода: {data.get('breed') or 'Не указана'}\n"
        f"Вес: {str(data.get('weight')) + ' кг' if data.get('weight') else 'Не указан'}",
        reply_markup=main_menu
    )


# Список питомцев
@dp.callback_query(F.data == "list_pets")
async def list_pets(callback: CallbackQuery):
    pets = await database.get_pets(callback.from_user.id)

    if not pets:
        await callback.message.answer(
            "Пока питомцев нет. Добавь первого через раздел «Мои питомцы»."
        )
        await callback.answer()
        return

    buttons = []

    for pet in pets:
        pet_id, name = pet[0], pet[1]

        buttons.append([
            InlineKeyboardButton(
                text=f"🐾 {name}",
                callback_data=f"pet_{pet_id}"
            )
        ])

    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

    await callback.message.answer(
        "📋 Твои питомцы.\n\nВыбери карточку:",
        reply_markup=keyboard
    )
    await callback.answer()


# Карточка отдельного питомца
@dp.callback_query(F.data.startswith("pet_"))
async def show_pet(callback: CallbackQuery):
    try:
        pet_id = int(callback.data.split("_")[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректная карточка.", show_alert=True)
        return

    pet = await database.get_pet(callback.from_user.id, pet_id)

    if not pet:
        await callback.answer(
            "Питомец не найден.",
            show_alert=True
        )
        return

    (
        pet_id,
        name,
        animal_type,
        birth_date,
        approximate_age,
        gender,
        breed,
        weight
    ) = pet

    if approximate_age:
        age = approximate_age
    elif birth_date:
        age = datetime.strptime(
            birth_date, "%Y-%m-%d"
        ).strftime("%d.%m.%Y")
    else:
        age = "Не указан"

    await callback.message.answer(
        f"🐾 Карточка питомца\n\n"
        f"Кличка: {name}\n"
        f"Вид: {animal_type}\n"
        f"Возраст: {age}\n"
        f"Пол: {gender or 'Не указан'}\n"
        f"Порода: {breed or 'Не указана'}\n"
        f"Вес: {str(weight) + ' кг' if weight else 'Не указан'}"
    )

    await callback.answer()


# Помощь
@dp.message(Command("help"))
@dp.message(F.text == "ℹ️ Помощь")
async def help_message(message: Message):
    await message.answer(
        "🐾 «Лапория» — помощник для владельцев кошек и собак.\n\n"
        "Используй главное меню для перехода по разделам."
    )


# Остальные разделы пока в разработке
@dp.message()
async def other_sections(message: Message):
    sections = {
        "📅 Ежедневные задания": "Ежедневные задания появятся в следующем обновлении.",
        "📖 Дневник": "Дневник питомца появится в следующем обновлении.",
        "⚖️ История веса": "История веса появится в следующем обновлении.",
        "🗓 Календарь и напоминания": "Календарь появится в следующем обновлении.",
        "🏆 Достижения": "Система достижений появится в следующем обновлении."
    }

    response = sections.get(message.text)

    if response:
        await message.answer(response, reply_markup=main_menu)
    else:
        await message.answer(
            "Выбери нужный раздел с помощью кнопок меню.",
            reply_markup=main_menu
        )


# Запуск
async def main():
    await database.init_db()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
