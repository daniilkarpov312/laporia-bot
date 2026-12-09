
import asyncio
import os
from datetime import datetime, date
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardRemove
)
from aiogram import BaseMiddleware

import database


TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise RuntimeError("Не задан BOT_TOKEN в переменных окружения")

bot = Bot(token=TOKEN)
dp = Dispatcher()


class DeletePrivateUserMessagesMiddleware(BaseMiddleware):
    """Удаляет входящие сообщения пользователя после обработки в личном чате."""
    async def __call__(self, handler, event, data):
        try:
            return await handler(event, data)
        finally:
            if getattr(event, "chat", None) and event.chat.type == "private":
                try:
                    await event.delete()
                except Exception as error:
                    print(f"Не удалось удалить сообщение пользователя: {error}")


dp.message.middleware(DeletePrivateUserMessagesMiddleware())

# Последнее навигационное сообщение бота в каждом чате.
# Если Telegram не позволяет его отредактировать, создаём новое и обновляем ID.
NAV_MESSAGES = {}


def normalize_navigation_keyboard(reply_markup):
    """Приводит кнопки навигации к одному виду и не создаёт дубликаты."""
    if reply_markup is None:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")]
        ])

    if not isinstance(reply_markup, InlineKeyboardMarkup):
        return reply_markup

    rows = []
    home_added = False
    is_main_menu = bool(reply_markup.inline_keyboard) and all(
        button.callback_data and button.callback_data.startswith("menu_")
        for row in reply_markup.inline_keyboard
        for button in row
    )

    for row in reply_markup.inline_keyboard:
        new_row = []
        for button in row:
            if button.callback_data == "back_main":
                if home_added:
                    continue
                new_row.append(InlineKeyboardButton(
                    text="🏠 В меню",
                    callback_data="back_main"
                ))
                home_added = True
            else:
                new_row.append(button)
        if new_row:
            rows.append(new_row)

    if not is_main_menu and not home_added:
        rows.append([
            InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")
        ])

    return InlineKeyboardMarkup(inline_keyboard=rows)


async def render_screen(message: Message, text: str, reply_markup=None):
    chat_id = message.chat.id
    reply_markup = normalize_navigation_keyboard(reply_markup)
    message_id = NAV_MESSAGES.get(chat_id)
    if message_id:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup
            )
            return
        except Exception:
            pass
    sent = await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=reply_markup
    )
    NAV_MESSAGES[chat_id] = sent.message_id


async def edit_callback_screen(callback: CallbackQuery, text: str, reply_markup=None):
    chat_id = callback.message.chat.id
    reply_markup = normalize_navigation_keyboard(reply_markup)
    await callback.message.edit_text(text, reply_markup=reply_markup)
    NAV_MESSAGES[chat_id] = callback.message.message_id


LOCAL_TZ = ZoneInfo("Asia/Yekaterinburg")


def format_display_datetime(value):
    if not value:
        return "—"
    raw = str(value).strip()
    if len(raw) == 10:
        try:
            return datetime.strptime(raw, "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            pass
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo("UTC"))
        return parsed.astimezone(LOCAL_TZ).strftime("%d.%m.%Y · %H:%M")
    except ValueError:
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            return raw


DAILY_SEND_HOUR = 9
DAILY_SEND_MINUTE = 0


# =========================================================
# ГЛАВНОЕ МЕНЮ
# =========================================================

async def get_member_display_name(user_id: int) -> str:
    """Берёт сохранённое имя участника; Telegram API — только запасной вариант."""
    saved_name = await database.get_user_display_name(user_id)
    if saved_name:
        return saved_name
    try:
        chat = await bot.get_chat(user_id)
        full_name = " ".join(part for part in [chat.first_name, chat.last_name] if part)
        if full_name:
            return full_name
        if chat.username:
            return "@" + chat.username
    except Exception as error:
        print(f"Не удалось получить имя пользователя {user_id}: {error}")
    return f"Участник {user_id}"


main_menu = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="🐾 Мои питомцы", callback_data="menu_pets"),
     InlineKeyboardButton(text="📅 Мой день", callback_data="menu_tasks")],
    [InlineKeyboardButton(text="📖 Дневник", callback_data="menu_diary"),
     InlineKeyboardButton(text="⚖️ История веса", callback_data="menu_weight")],
    [InlineKeyboardButton(text="🗓 Календарь", callback_data="menu_calendar"),
     InlineKeyboardButton(text="🏆 Достижения", callback_data="menu_achievements")],
    [InlineKeyboardButton(text="👨‍👩‍👧‍👦 Семья", callback_data="menu_family"),
     InlineKeyboardButton(text="📰 Лента семьи", callback_data="menu_activity")],
    [InlineKeyboardButton(text="🍽 Уход и поручения", callback_data="menu_care"),
     InlineKeyboardButton(text="ℹ️ Помощь", callback_data="menu_help")]
])


# =========================================================
# СОСТОЯНИЯ ДОБАВЛЕНИЯ ПИТОМЦА
# =========================================================

class AddPet(StatesGroup):
    animal_type = State()
    name = State()
    age_type = State()
    birth_date = State()
    approximate_age = State()
    gender = State()
    breed = State()
    weight = State()


class EditPet(StatesGroup):
    value = State()

class FamilyJoin(StatesGroup):
    invite_code = State()

class PetTransferFlow(StatesGroup):
    invite_code = State()

class DiaryFlow(StatesGroup):
    text = State()


class WeightFlow(StatesGroup):
    value = State()


class ReminderFlow(StatesGroup):
    title = State()
    date = State()
    time = State()


class AssignmentFlow(StatesGroup):
    pet_id = State()
    assigned_user_id = State()
    title = State()
    due_on = State()


# =========================================================
# СТАРТ
# =========================================================

@dp.message(Command("start"))
async def start(message: Message, state: FSMContext):
    await state.clear()
    await database.register_user(
        message.from_user.id, message.chat.id,
        message.from_user.first_name, message.from_user.last_name,
        message.from_user.username
    )
    try:
        # Не удаляем сразу сообщение с ReplyKeyboardRemove:
        # Telegram-клиент должен успеть применить команду скрытия старой клавиатуры.
        await message.answer(
            " ",
            reply_markup=ReplyKeyboardRemove()
        )
    except Exception as error:
        print(f"Не удалось убрать старую клавиатуру: {error}")

    await render_screen(
        message,
        "Привет! 🐾\n\n"
        "Добро пожаловать в «Лапорию»!\n\n"
        "Здесь ты сможешь вести профили своих питомцев, "
        "выполнять задания, записывать важные события "
        "и следить за достижениями.\n\n"
        "Выбери нужный раздел ❤️",
        reply_markup=main_menu
    )


# =========================================================
# ОТМЕНА
# =========================================================

@dp.message(F.text == "❌ Отмена")
async def cancel_add(message: Message, state: FSMContext):
    await state.clear()

    await render_screen(message, "Действие отменено. Ты вернулся в главное меню.", reply_markup=main_menu)


# =========================================================
# МОИ ПИТОМЦЫ
# =========================================================

@dp.message(Command("pets"))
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
                    text="📋 Мои питомцы",
                    callback_data="list_pets"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⬅️ В меню",
                    callback_data="back_main"
                )
            ]
        ]
    )

    await render_screen(
        message,
        "🐾 Мои питомцы\n\n"
        "Здесь можно добавлять животных и "
        "просматривать их личные карточки.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Добавить питомца", callback_data="add_pet")],
            [InlineKeyboardButton(text="📋 Мои питомцы", callback_data="list_pets")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )


# =========================================================
# ДОБАВЛЕНИЕ ПИТОМЦА
# =========================================================

@dp.callback_query(F.data == "add_pet")
async def add_pet_start(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(AddPet.animal_type)

    await edit_callback_screen(callback,
        "Шаг 1 из 7.\n\nКого будем добавлять? Используй кнопки ниже.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🐱 Кошка", callback_data="pet_type_cat")],
            [InlineKeyboardButton(text="🐶 Собака", callback_data="pet_type_dog")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ])
    )

    await callback.answer()


@dp.callback_query(F.data.in_({"pet_type_cat", "pet_type_dog"}))
async def choose_animal(callback: CallbackQuery, state: FSMContext):
    animal_type = "Кошка" if callback.data == "pet_type_cat" else "Собака"
    await state.update_data(animal_type=animal_type)
    await state.set_state(AddPet.name)
    await edit_callback_screen(callback,"Шаг 2 из 7.\n\nКак зовут питомца? Отправь кличку следующим сообщением.")
    await callback.answer()


@dp.message(AddPet.name)
async def enter_name(message: Message, state: FSMContext):
    name = (message.text or "").strip()

    if not name or len(name) > 40:
        await render_screen(message, "Введи кличку длиной до 40 символов.")
        return

    await state.update_data(name=name)
    await state.set_state(AddPet.age_type)

    await render_screen(
        message,
        "Шаг 3 из 7.\n\nКак укажем возраст питомца?",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📅 Точная дата рождения", callback_data="pet_age_birth")],
            [InlineKeyboardButton(text="🐾 Примерный возраст", callback_data="pet_age_approx")],
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="pet_age_skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ])
    )


@dp.callback_query(F.data.in_({"pet_age_birth", "pet_age_approx", "pet_age_skip"}))
async def choose_age_type(callback: CallbackQuery, state: FSMContext):
    if callback.data == "pet_age_birth":
        await state.set_state(AddPet.birth_date)
        prompt = "Введи дату рождения в формате ДД.ММ.ГГГГ.\nНапример: 15.08.2026"
    elif callback.data == "pet_age_approx":
        await state.set_state(AddPet.approximate_age)
        prompt = "Укажи примерный возраст. Например: 2 месяца, 1 год или около 3 лет."
    else:
        await state.update_data(birth_date=None, approximate_age=None)
        await state.set_state(AddPet.gender)
        prompt = "Шаг 4 из 7. Укажи пол питомца."
        await edit_callback_screen(callback,prompt, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="♂️ Мальчик", callback_data="pet_gender_male")],
            [InlineKeyboardButton(text="♀️ Девочка", callback_data="pet_gender_female")],
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="pet_gender_skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ]))
        await callback.answer()
        return
    await edit_callback_screen(callback,prompt)
    await callback.answer()


@dp.message(AddPet.birth_date)
async def enter_birth_date(message: Message, state: FSMContext):
    try:
        birth_date = datetime.strptime(
            message.text.strip(), "%d.%m.%Y"
        )

        if birth_date.date() > datetime.now().date():
            await render_screen(message, "Дата рождения не может быть в будущем.")
            return

    except (ValueError, AttributeError):
        await render_screen(message, "Не удалось распознать дату.\nИспользуй формат ДД.ММ.ГГГГ, например 15.08.2026.")
        return

    await state.update_data(
        birth_date=birth_date.strftime("%Y-%m-%d"),
        approximate_age=None
    )

    await ask_gender(message, state)


@dp.message(AddPet.approximate_age)
async def enter_approximate_age(message: Message, state: FSMContext):
    age = (message.text or "").strip()

    if not age or len(age) > 50:
        await render_screen(message, "Укажи возраст коротко, например: 2 месяца.")
        return

    await state.update_data(
        birth_date=None,
        approximate_age=age
    )

    await ask_gender(message, state)


async def ask_gender(message: Message, state: FSMContext):
    await state.set_state(AddPet.gender)

    await render_screen(
        message,
        "Шаг 4 из 7.\n\nУкажи пол питомца.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="♂️ Мальчик", callback_data="pet_gender_male")],
            [InlineKeyboardButton(text="♀️ Девочка", callback_data="pet_gender_female")],
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="pet_gender_skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ])
    )


@dp.callback_query(F.data.in_({"pet_gender_male", "pet_gender_female", "pet_gender_skip"}))
async def enter_gender(callback: CallbackQuery, state: FSMContext):
    options = {"pet_gender_male": "Мальчик", "pet_gender_female": "Девочка", "pet_gender_skip": None}
    await state.update_data(gender=options[callback.data])
    await state.set_state(AddPet.breed)
    await edit_callback_screen(callback,"Шаг 5 из 7.\n\nУкажи породу питомца следующим сообщением или нажми кнопку «Пропустить».",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="pet_breed_skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ]))
    await callback.answer()


@dp.callback_query(F.data == "pet_breed_skip")
async def skip_pet_breed(callback: CallbackQuery, state: FSMContext):
    await state.update_data(breed=None)
    await state.set_state(AddPet.weight)
    await edit_callback_screen(callback,
        "Шаг 6 из 7.\n\nУкажи вес питомца в килограммах. Например: 3.5",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="pet_weight_skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ])
    )
    await callback.answer()


@dp.callback_query(F.data == "pet_weight_skip")
async def skip_pet_weight(callback: CallbackQuery, state: FSMContext):
    await state.update_data(weight=None)
    data = await state.get_data()
    await database.add_pet(
        user_id=callback.from_user.id,
        name=data["name"],
        animal_type=data["animal_type"],
        birth_date=data.get("birth_date"),
        approximate_age=data.get("approximate_age"),
        gender=data.get("gender"),
        breed=data.get("breed"),
        weight=None
    )
    await state.clear()
    await edit_callback_screen(callback,
        "🎉 Питомец успешно добавлен!\n\n"
        f"🐾 Кличка: {data['name']}\n"
        f"Вид: {data['animal_type']}\n"
        f"Возраст: {data.get('approximate_age') or data.get('birth_date') or 'Не указан'}\n"
        f"Пол: {data.get('gender') or 'Не указан'}\n"
        f"Порода: {data.get('breed') or 'Не указана'}\n"
        "Вес: Не указан",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🐾 Мои питомцы", callback_data="list_pets")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )
    await callback.answer()


@dp.message(AddPet.breed)
async def enter_breed(message: Message, state: FSMContext):
    breed = (message.text or "").strip()

    if breed == "⏭ Пропустить":
        breed = None
    elif not breed or len(breed) > 60:
        await render_screen(message, "Укажи породу до 60 символов или пропусти.")
        return

    await state.update_data(breed=breed)
    await state.set_state(AddPet.weight)

    await render_screen(
        message,
        "Шаг 6 из 7.\n\nУкажи вес питомца в килограммах. Например: 3.5",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="pet_weight_skip")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ])
    )


@dp.message(AddPet.weight)
async def enter_weight(message: Message, state: FSMContext):
    value = (message.text or "").strip()

    if value == "⏭ Пропустить":
        weight = None
    else:
        try:
            weight = float(value.replace(",", "."))

            if not 0 < weight <= 200:
                await render_screen(message, "Введи вес от 0 до 200 кг или нажми «Пропустить».")
                return

        except ValueError:
            await render_screen(message, "Введи вес числом, например 3.5, или нажми «Пропустить».")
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

    await render_screen(
        message,
        "🎉 Питомец успешно добавлен!\n\n"
        f"🐾 Кличка: {data['name']}\n"
        f"Вид: {data['animal_type']}\n"
        f"Возраст: {data.get('approximate_age') or data.get('birth_date') or 'Не указан'}\n"
        f"Пол: {data.get('gender') or 'Не указан'}\n"
        f"Порода: {data.get('breed') or 'Не указана'}\n"
        f"Вес: {str(data.get('weight')) + ' кг' if data.get('weight') else 'Не указан'}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🐾 Мои питомцы", callback_data="list_pets")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )


# =========================================================
# СПИСОК И КАРТОЧКИ ПИТОМЦЕВ
# =========================================================

@dp.callback_query(F.data == "list_pets")
async def list_pets(callback: CallbackQuery):
    pets = await database.get_pets(callback.from_user.id)

    if not pets:
        await edit_callback_screen(callback,
            "Пока питомцев нет. Добавь первого через раздел «Мои питомцы».",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="➕ Добавить питомца", callback_data="add_pet")],
                [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
            ])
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

    await edit_callback_screen(callback,
        "📋 Твои питомцы.\n\nВыбери карточку:",
        reply_markup=keyboard
    )

    await callback.answer()


@dp.callback_query(F.data.startswith("pet_"))
async def show_pet(callback: CallbackQuery):
    try:
        pet_id = int(callback.data.split("_")[1])
    except (ValueError, IndexError):
        await callback.answer(
            "Некорректная карточка.",
            show_alert=True
        )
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
        born = datetime.strptime(birth_date, "%Y-%m-%d").date()
        today = datetime.now(LOCAL_TZ).date()
        months = (today.year - born.year) * 12 + today.month - born.month
        if today.day < born.day:
            months -= 1
        if months < 1:
            age = f"{max((today - born).days, 0)} дн."
        elif months < 24:
            age = f"{months} мес."
        else:
            years, remaining_months = divmod(months, 12)
            age = f"{years} г." + (f" {remaining_months} мес." if remaining_months else "")
    else:
        age = "Не указан"

    xp = await database.get_progress(
        callback.from_user.id,
        pet_id
    )

    level = database.level_for_xp(xp)

    await edit_callback_screen(callback,
        f"🐾 Карточка питомца\n\n"
        f"Кличка: {name}\n"
        f"Вид: {animal_type}\n"
        f"Возраст: {age}\n"
        f"Пол: {gender or 'Не указан'}\n"
        f"Порода: {breed or 'Не указана'}\n"
        f"Вес: {str(weight) + ' кг' if weight else 'Не указан'}\n\n"
        f"⭐ Опыт: {xp} XP\n"
        f"🏅 Уровень: {level}\n"
        f"До следующего уровня: {100 - xp % 100} XP",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Редактировать карточку", callback_data=f"edit_pet_{pet_id}")],
            [InlineKeyboardButton(text="🗑 Удалить карточку", callback_data=f"delete_pet_start_{pet_id}")],
            [InlineKeyboardButton(text="⬅️ К списку питомцев", callback_data="list_pets")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )

    await callback.answer()


# =========================================================
# РЕДАКТИРОВАНИЕ КАРТОЧКИ ПИТОМЦА
# =========================================================

@dp.callback_query(F.data.startswith("delete_pet_start_"))
async def delete_pet_start(callback: CallbackQuery):
    try:
        pet_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Не удалось определить питомца.", show_alert=True)
        return
    pet = await database.get_pet(callback.from_user.id, pet_id)
    if not pet:
        await callback.answer("Питомец не найден.", show_alert=True)
        return
    info = await database.get_family_info(callback.from_user.id)
    if info["owner_id"] != callback.from_user.id:
        await callback.answer("Удалять карточки может только владелец семьи.", show_alert=True)
        return
    await edit_callback_screen(callback,
        f"⚠️ Удалить карточку питомца «{pet[1]}»?\n\n"
        "Будут удалены связанные записи дневника, история веса, напоминания, уход и задания.\\n"
        "Восстановить данные будет нельзя.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🗑 Да, удалить", callback_data=f"delete_pet_confirm_{pet_id}")],
            [InlineKeyboardButton(text="↩️ Отмена", callback_data=f"pet_{pet_id}")]
        ])
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("delete_pet_confirm_"))
async def delete_pet_confirm(callback: CallbackQuery):
    try:
        pet_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Не удалось определить питомца.", show_alert=True)
        return
    result = await database.delete_pet_from_family(callback.from_user.id, pet_id)
    if result["status"] != "ok":
        await callback.answer("Удаление недоступно: карточка не найдена или нет прав.", show_alert=True)
        return
    await edit_callback_screen(callback,
        "🗑 Карточка питомца и связанные данные удалены.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📋 К списку питомцев", callback_data="list_pets")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )
    await callback.answer("Карточка удалена.")


@dp.callback_query(F.data == "menu_pets")
async def menu_pets(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await pets_menu(callback.message, state)
    await callback.answer()


@dp.callback_query(F.data == "menu_tasks")
async def menu_tasks(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_tasks(callback.message, callback.from_user.id)
    await callback.answer()


@dp.callback_query(F.data == "menu_diary")
async def menu_diary(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    pets = await database.get_pets(callback.from_user.id)
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"diary_{p[0]}")] for p in pets]
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await edit_callback_screen(callback,"📖 Выбери питомца для дневника:" if pets else "Сначала добавь питомца.", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons) if pets else main_menu)
    await callback.answer()


@dp.callback_query(F.data == "menu_weight")
async def menu_weight(callback: CallbackQuery):
    pets = await database.get_pets(callback.from_user.id)
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"weight_{p[0]}")] for p in pets]
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await edit_callback_screen(callback,"⚖️ Выбери питомца:" if pets else "Сначала добавь питомца.", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons) if pets else main_menu)
    await callback.answer()


@dp.callback_query(F.data == "menu_calendar")
async def menu_calendar(callback: CallbackQuery):
    rows = await database.get_reminders(callback.from_user.id)
    lines = ["🗓 Напоминания семьи", ""]
    lines += [f"• {datetime.strptime(due, '%Y-%m-%d').strftime('%d.%m.%Y')} в {remind_time} — {pet}: {title}" for _, pet, title, due, remind_time, notes, done in rows]
    if not rows:
        lines.append("Активных напоминаний пока нет.")
    buttons = [[InlineKeyboardButton(text=f"✅ Готово: {title[:28]}", callback_data=f"reminder_done_{rid}")] for rid, pet, title, due, remind_time, notes, done in rows]
    buttons.extend([[InlineKeyboardButton(text="➕ Добавить напоминание", callback_data="reminder_add")],[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]])
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data == "menu_achievements")
async def menu_achievements(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await show_achievements(callback.message, callback.from_user.id)
    await callback.answer()


@dp.callback_query(F.data == "menu_family")
async def menu_family(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.clear()
    info = await database.get_family_info(callback.from_user.id)
    lines = ["👨‍👩‍👧‍👦 Семья Лапории", "", f"Участников: {info['member_count']}", f"Код приглашения: {info['invite_code']}", "", "Отправь этот код близкому человеку — пусть он откроет бота и введёт /join.", "", "Участники:"]
    member_buttons = []
    for user_id, role, joined_at in info["members"]:
        display_name = await get_member_display_name(user_id)
        lines.append(f"• {display_name} — {'Владелец' if role == 'owner' else 'Участник'}")
        if info["owner_id"] == callback.from_user.id and role != "owner":
            member_buttons.append([InlineKeyboardButton(text=f"Убрать: {display_name[:24]}", callback_data=f"family_remove_{user_id}")])
    if info["owner_id"] == callback.from_user.id:
        member_buttons.append([InlineKeyboardButton(text="📦 Перенести питомца в другую семью", callback_data="pet_transfer_start")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="➕ Вступить по коду", callback_data="family_join")], *member_buttons, [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]])
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(F.data == "menu_activity")
async def menu_activity(callback: CallbackQuery):
    rows = await database.get_activity_log(callback.from_user.id)
    lines = ["📰 Последние события семьи", ""]
    for user_id, action, details, created_at in rows:
        lines.append(f"• {action}: {details}\n  {await get_member_display_name(user_id)} · {format_display_datetime(created_at)}")
    if not rows:
        lines.append("Пока событий нет.")
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))
    await callback.answer()


@dp.callback_query(F.data == "menu_care")
async def menu_care(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.clear()
    pets = await database.get_pets(callback.from_user.id)
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"carepet_{p[0]}")] for p in pets]
    buttons.append([InlineKeyboardButton(text="📋 Семейные поручения", callback_data="assignments")])
    await edit_callback_screen(callback,"🍽 Выбери питомца, чтобы отметить уход или посмотреть поручения:" if pets else "Сначала добавь питомца.", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons) if pets else main_menu)
    await callback.answer()


@dp.callback_query(F.data == "menu_help")
async def menu_help(callback: CallbackQuery):
    await help_message(callback.message)
    await callback.answer()



@dp.callback_query(F.data == "back_previous")
async def back_previous(callback: CallbackQuery, state: FSMContext):
    # Совместимость со старыми сообщениями: прежняя кнопка «Назад»
    # больше не использует ненадёжную историю экранов.
    await back_main(callback, state)


@dp.callback_query(F.data == "back_main")
async def back_main(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await render_screen(callback.message, "🏠 Главное меню\n\nВыбери нужный раздел ❤️", reply_markup=main_menu)
    await callback.answer()


@dp.callback_query(F.data.startswith("edit_pet_"))
async def edit_pet_menu(callback: CallbackQuery, state: FSMContext):
    try:
        pet_id = int(callback.data.replace("edit_pet_", ""))
    except ValueError:
        await callback.answer("Не удалось определить питомца.", show_alert=True)
        return

    pet = await database.get_pet(callback.from_user.id, pet_id)
    if not pet:
        await callback.answer("Питомец не найден.", show_alert=True)
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Кличка", callback_data=f"editfield_{pet_id}_name")],
        [InlineKeyboardButton(text="Возраст / дата рождения", callback_data=f"editfield_{pet_id}_age")],
        [InlineKeyboardButton(text="Пол", callback_data=f"editfield_{pet_id}_gender")],
        [InlineKeyboardButton(text="Порода", callback_data=f"editfield_{pet_id}_breed")],
        [InlineKeyboardButton(text="Вес", callback_data=f"editfield_{pet_id}_weight")],
        [InlineKeyboardButton(text="⬅️ К карточке", callback_data=f"pet_{pet_id}")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
    ])
    await edit_callback_screen(callback,
        f"✏️ Что изменить в карточке «{pet[1]}»?\n\n"
        "Выбери одно поле. Остальные данные и прогресс питомца сохранятся.",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("editfield_"))
async def edit_pet_field_start(callback: CallbackQuery, state: FSMContext):
    try:
        _, pet_id, field = callback.data.split("_", 2)
        pet_id = int(pet_id)
    except (ValueError, TypeError):
        await callback.answer("Некорректный запрос.", show_alert=True)
        return

    pet = await database.get_pet(callback.from_user.id, pet_id)
    if not pet:
        await callback.answer("Питомец не найден.", show_alert=True)
        return

    prompts = {
        "name": "Введи новую кличку (до 40 символов).",
        "age": "Введи возраст (например, «2 месяца») или дату рождения в формате ДД.ММ.ГГГГ. Чтобы очистить возраст, отправь «Не указан».",
        "gender": "Укажи пол: «Мальчик», «Девочка» или «Не указан».",
        "breed": "Введи породу или отправь «Не указана».",
        "weight": "Введи вес в килограммах (например, 4.2) или «Не указан»."
    }
    if field not in prompts:
        await callback.answer("Это поле нельзя изменить.", show_alert=True)
        return

    await state.clear()
    await state.update_data(edit_pet_id=pet_id, edit_field=field)
    await state.set_state(EditPet.value)
    await edit_callback_screen(callback,
        prompts[field] + "\n\nДля выхода нажми «❌ Отмена».",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]
        ])
    )
    await callback.answer()


@dp.message(EditPet.value)
async def edit_pet_field_save(message: Message, state: FSMContext):
    value = (message.text or "").strip()
    data = await state.get_data()
    pet_id = data.get("edit_pet_id")
    field = data.get("edit_field")

    if not value:
        await render_screen(message, "Сообщение пустое. Введи значение или нажми «❌ Отмена».")
        return

    db_field = field
    if field == "age":
        if value.lower() in ("не указан", "не указана", "нет"):
            updates = [
                ("birth_date", None),
                ("approximate_age", None)
            ]
        else:
            try:
                parsed = datetime.strptime(value, "%d.%m.%Y")
                if parsed.date() > datetime.now(LOCAL_TZ).date():
                    await render_screen(message, "Дата рождения не может быть в будущем.")
                    return
                updates = [
                    ("birth_date", parsed.strftime("%Y-%m-%d")),
                    ("approximate_age", None)
                ]
            except ValueError:
                if len(value) > 50:
                    await render_screen(message, "Слишком длинное значение. Укажи возраст короче.")
                    return
                updates = [
                    ("birth_date", None),
                    ("approximate_age", value)
                ]
    elif field == "name":
        if len(value) > 40:
            await render_screen(message, "Кличка должна быть не длиннее 40 символов.")
            return
        updates = [("name", value)]
    elif field == "gender":
        normalized = {
            "мальчик": "Мальчик",
            "девочка": "Девочка",
            "не указан": None
        }
        if value.lower() not in normalized:
            await render_screen(message, "Введи «Мальчик», «Девочка» или «Не указан».")
            return
        updates = [("gender", normalized[value.lower()])]
    elif field == "breed":
        if value.lower() in ("не указана", "не указан", "нет"):
            value = None
        elif len(value) > 60:
            await render_screen(message, "Порода должна быть не длиннее 60 символов.")
            return
        updates = [("breed", value)]
    elif field == "weight":
        if value.lower() in ("не указан", "не указана", "нет"):
            value = None
        else:
            try:
                value = float(value.replace(",", "."))
                if not 0 < value <= 200:
                    await render_screen(message, "Вес должен быть больше 0 и не больше 200 кг.")
                    return
            except ValueError:
                await render_screen(message, "Введи вес числом, например 4.2, или «Не указан».")
                return
        updates = [("weight", value)]
    else:
        await render_screen(message, "Не удалось определить поле для изменения.")
        return

    for field_name, field_value in updates:
        await database.update_pet_field(
            message.from_user.id, pet_id, field_name, field_value
        )

    await state.clear()
    await render_screen(
        message,
        "✅ Карточка обновлена! Остальные данные, задания и достижения сохранены.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🐾 Мои питомцы", callback_data="list_pets")],
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )


# =========================================================
# ЕЖЕДНЕВНЫЕ ЗАДАНИЯ
# =========================================================

async def show_tasks(message: Message, user_id: int):
    pets = await database.get_pets(user_id)

    if not pets:
        await render_screen(
            message,
            "🐾 Сначала добавь питомца.\n\n"
            "Задания будут подбираться отдельно для каждой кошки или собаки.",
            reply_markup=main_menu
        )
        return

    await database.ensure_daily_tasks(user_id, pets)

    tasks = await database.get_daily_tasks(user_id)

    if not tasks:
        await render_screen(message, "Сегодня задания пока не удалось сформировать. Попробуй немного позже.", reply_markup=main_menu)
        return

    text = "📅 ЕЖЕДНЕВНЫЕ ЗАДАНИЯ\n\n"
    buttons = []
    current_pet_id = None

    for task in tasks:
        (
            task_id,
            pet_id,
            pet_name,
            title,
            description,
            xp,
            completed,
            difficulty,
            rarity
        ) = task

        if pet_id != current_pet_id:
            current_pet_id = pet_id
            text += f"\n🐾 {pet_name}\n"

        status = "✅ Выполнено" if completed else "⏳ Не выполнено"
        rarity_text = " ✨ Редкое" if rarity == "Редкое" else ""

        text += (
            f"\n{title}{rarity_text}\n"
            f"{description}\n"
            f"Сложность: {difficulty}\n"
            f"Награда: {xp} XP\n"
            f"{status}\n"
        )

        if not completed:
            buttons.append([
                InlineKeyboardButton(
                    text=f"✅ Выполнить: {title[:35]}",
                    callback_data=f"task_confirm_{task_id}"
                )
            ])

    # Недельный челлендж
    challenge = await database.get_weekly_challenge(user_id)

    text += (
        "\n\n🏆 НЕДЕЛЬНЫЙ ЧЕЛЛЕНДЖ\n"
        f"Выполнено заданий: {challenge['progress']} из "
        f"{challenge['target']}\n"
        "Награда: 50 XP\n"
    )

    if challenge["claimed"]:
        text += "Статус: награда уже получена ✅\n"
    elif challenge["progress"] >= challenge["target"]:
        text += "Статус: награда готова к получению 🎉\n"
        buttons.append([
            InlineKeyboardButton(
                text="🏆 Получить недельные 50 XP",
                callback_data="claim_weekly"
            )
        ])

    # Благотворительное задание
    charity = await database.get_weekly_charity_task(user_id)

    text += (
        "\n\n💚 ДОБРОЕ ДЕЛО НЕДЕЛИ\n"
        f"{charity['title']}\n"
        f"{charity['description']}\n"
        "Награда: 50 XP\n"
    )

    if charity["claimed"]:
        text += "Статус: выполнено, награда получена ✅\n"
    else:
        text += "Статус: ждёт выполнения\n"
        buttons.append([
            InlineKeyboardButton(
                text="💚 Выполнить доброе дело",
                callback_data="complete_charity"
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            text="⬅️ В меню",
            callback_data="back_main"
        )
    ])

    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)

    await render_screen(message, text, reply_markup=keyboard)


@dp.message(Command("tasks"))
async def tasks_menu(message: Message, state: FSMContext):
    await state.clear()
    await show_tasks(message, message.from_user.id)


@dp.callback_query(F.data.startswith("task_confirm_"))
async def task_confirm(callback: CallbackQuery):
    task_id = int(callback.data.rsplit("_", 1)[1])
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да, выполнить", callback_data=f"task_confirm_{task_id}")],
        [InlineKeyboardButton(text="↩️ Отмена", callback_data="task_cancel")]
    ])
    await edit_callback_screen(callback,
        "Подтвердить выполнение задания? Прогресс и XP обновятся только после подтверждения.",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.callback_query(F.data == "task_cancel")
async def task_cancel(callback: CallbackQuery):
    await edit_callback_screen(callback,"Выполнение отменено. Прогресс не изменён.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📅 Вернуться к заданиям", callback_data="menu_tasks")],[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))
    await callback.answer("Отменено")


@dp.callback_query(F.data.startswith("task_done_"))
async def task_done(callback: CallbackQuery):
    try:
        task_id = int(callback.data.replace("task_done_", ""))
    except ValueError:
        await callback.answer(
            "Не удалось определить задание.",
            show_alert=True
        )
        return

    result = await database.complete_task(
        callback.from_user.id,
        task_id
    )

    if result["status"] == "missing":
        await callback.answer(
            "Задание не найдено или уже неактуально.",
            show_alert=True
        )
        return

    if result["status"] == "done":
        await callback.answer(
            "Это задание уже выполнено.",
            show_alert=True
        )
        return

    earned = await database.award_achievements(
        callback.from_user.id,
        result["pet_id"]
    )

    await callback.answer(
        f"+{result['xp']} XP! 🎉",
        show_alert=True
    )

    response = (
        "🎉 Задание выполнено!\n\n"
        f"⭐ Получено: {result['xp']} XP"
    )

    if earned:
        response += "\n\n🏅 Новые достижения:\n"
        response += "\n".join(f"• {item}" for item in earned)

    await show_tasks(
        callback.message,
        callback.from_user.id
    )


# =========================================================
# НЕДЕЛЬНАЯ НАГРАДА
# =========================================================

@dp.callback_query(F.data == "claim_weekly")
async def claim_weekly(callback: CallbackQuery):
    claimed = await database.claim_weekly_reward(
        callback.from_user.id
    )

    if claimed:
        await callback.answer(
            "Получено +50 XP! 🎉",
            show_alert=True
        )
    else:
        await callback.answer(
            "Награда пока недоступна или уже получена.",
            show_alert=True
        )

    owner_stats = await database.get_stats(
        callback.from_user.id
    )

    await edit_callback_screen(callback,
        "🏆 Твой прогресс обновлён!\n\n"
        f"Уровень: {owner_stats['level']}\n"
        f"Опыт: {owner_stats['xp']} XP"
    )

    await show_tasks(
        callback.message,
        callback.from_user.id
    )


# =========================================================
# БЛАГОТВОРИТЕЛЬНОСТЬ
# =========================================================

@dp.callback_query(F.data == "complete_charity")
async def complete_charity(callback: CallbackQuery):
    result = await database.complete_weekly_charity_task(
        callback.from_user.id
    )

    if result["status"] == "missing":
        await callback.answer(
            "Сначала открой задания, чтобы получить задание недели.",
            show_alert=True
        )
        return

    if result["status"] == "claimed":
        await callback.answer(
            "Награда за это доброе дело уже получена.",
            show_alert=True
        )
        return

    response = (
        "💚 Спасибо за доброе дело!\n\n"
        "Ты сделал мир немного лучше.\n\n"
        f"⭐ Получено: +{result['xp']} XP"
    )

    if result["achievement_earned"]:
        response += "\n\n🏅 Новое достижение: «Доброе сердце»!"

    await callback.answer(
        "Доброе дело засчитано! ❤️",
        show_alert=True
    )

    await edit_callback_screen(callback,response, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📅 К заданиям", callback_data="back_main")]]))

    await show_tasks(
        callback.message,
        callback.from_user.id
    )


# =========================================================
# ДОСТИЖЕНИЯ
# =========================================================

async def show_achievements(message: Message, user_id: int):
    achievements = await database.get_achievements(user_id)
    stats = await database.get_stats(user_id)
    streak = await database.get_streak(user_id)

    text = (
        "🏆 МОИ ДОСТИЖЕНИЯ\n\n"
        f"⭐ Опыт аккаунта: {stats['xp']} XP\n"
        f"🏅 Уровень: {stats['level']}\n"
        f"✅ Выполнено заданий: {stats['completed']}\n"
        f"🔥 Серия: {streak} {('день' if streak % 10 == 1 and streak % 100 != 11 else 'дня' if 2 <= streak % 10 <= 4 and not 12 <= streak % 100 <= 14 else 'дней')}\n\n"
    )

    if not achievements:
        text += (
            "Пока достижений нет.\n"
            "Выполняй задания, чтобы получить первые награды!"
        )
    else:
        text += "Полученные достижения:\n\n"

    earned_titles = set()
    for title, pet_name, earned_at in achievements:
        earned_titles.add(title)
        if pet_name:
            text += f"🐾 {pet_name}: "
        else:
            text += "🌟 "
        text += f"{title}\n"

    owner_definitions = [
        ("Первый шаг", 1),
        ("Заботливый хозяин", 10),
        ("Настоящий энтузиаст", 50),
    ]
    pet_definitions = [
        ("Первое достижение", 1),
        ("Маленькие победы", 10),
        ("Верный друг", 25),
    ]
    text += "\n🔒 ЕЩЁ МОЖНО ОТКРЫТЬ\n"
    for title, target in owner_definitions:
        if title in earned_titles:
            continue
        progress = min(stats["completed"], target)
        text += f"🌟 {title}: {progress}/{target} заданий\n"

    pets = await database.get_pets(user_id)
    for pet in pets:
        pet_id, pet_name = pet[0], pet[1]
        pet_stats = await database.get_stats(user_id, pet_id)
        pet_earned = {
            earned_title for earned_title, earned_pet, _ in achievements
            if earned_pet == pet_name
        }
        for title, target in pet_definitions:
            if title in pet_earned:
                continue
            progress = min(pet_stats["completed"], target)
            text += f"🐾 {pet_name} — {title}: {progress}/{target} заданий\n"

    await render_screen(
        message,
        text,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )


@dp.message(Command("achievements"))
async def achievements_menu(message: Message, state: FSMContext):
    await state.clear()
    await show_achievements(message, message.from_user.id)


# =========================================================
# СЕМЕЙНЫЙ ДОСТУП
# =========================================================

@dp.message(Command("family"))
async def family_menu(message: Message, state: FSMContext):
    await state.clear()
    info = await database.get_family_info(message.from_user.id)
    lines = [
        "👨‍👩‍👧‍👦 Семья Лапории",
        "",
        f"Участников: {info['member_count']}",
        f"Код приглашения: {info['invite_code']}",
        "",
        "Отправь этот код близкому человеку — пусть он откроет бота и введёт /join.",
        "",
        "Участники:"
    ]
    member_buttons = []
    for user_id, role, joined_at in info["members"]:
        label = "Владелец" if role == "owner" else "Участник"
        display_name = await get_member_display_name(user_id)
        lines.append(f"• {display_name} — {label}")
        if info["owner_id"] == message.from_user.id and role != "owner":
            member_buttons.append([InlineKeyboardButton(text=f"Убрать: {display_name[:24]}", callback_data=f"family_remove_{user_id}")])
    if info["owner_id"] == message.from_user.id:
        member_buttons.append([InlineKeyboardButton(text="📦 Перенести питомца в другую семью", callback_data="pet_transfer_start")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Вступить по коду", callback_data="family_join")],
        *member_buttons,
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
    ])
    await render_screen(message, "\n".join(lines), reply_markup=keyboard)


@dp.callback_query(F.data == "pet_transfer_start")
async def pet_transfer_start(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    info = await database.get_family_info(callback.from_user.id)
    if info["owner_id"] != callback.from_user.id:
        await callback.answer("Перенос доступен только владельцу семьи.", show_alert=True)
        return
    pets = await database.get_pets(callback.from_user.id)
    if not pets:
        await callback.answer("В семье пока нет питомцев.", show_alert=True)
        return
    buttons = [[InlineKeyboardButton(text=f"🐾 {pet[1]}", callback_data=f"pet_transfer_{pet[0]}")] for pet in pets]
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="family_back")])
    await edit_callback_screen(callback,
        "Выбери питомца, которого нужно перенести. Его дневник, вес, напоминания и история ухода переедут вместе с ним.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@dp.callback_query(F.data == "family_back")
async def family_back(callback: CallbackQuery):
    info = await database.get_family_info(callback.from_user.id)
    lines = ["👨‍👩‍👧‍👦 Семья Лапории", "", f"Участников: {info['member_count']}", f"Код приглашения: {info['invite_code']}", "", "Участники:"]
    buttons = []
    for user_id, role, joined_at in info["members"]:
        display_name = await get_member_display_name(user_id)
        lines.append(f"• {display_name} — {'Владелец' if role == 'owner' else 'Участник'}")
        if info["owner_id"] == callback.from_user.id and role != "owner":
            buttons.append([InlineKeyboardButton(text=f"Убрать: {display_name[:24]}", callback_data=f"family_remove_{user_id}")])
    if info["owner_id"] == callback.from_user.id:
        buttons.append([InlineKeyboardButton(text="📦 Перенести питомца в другую семью", callback_data="pet_transfer_start")])
    buttons.append([InlineKeyboardButton(text="➕ Вступить по коду", callback_data="family_join")])
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("pet_transfer_"))
async def pet_transfer_choose(callback: CallbackQuery, state: FSMContext):
    try:
        pet_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный питомец.", show_alert=True)
        return
    info = await database.get_family_info(callback.from_user.id)
    if info["owner_id"] != callback.from_user.id:
        await callback.answer("Перенос доступен только владельцу семьи.", show_alert=True)
        return
    pet = await database.get_pet(callback.from_user.id, pet_id)
    if not pet:
        await callback.answer("Питомец не найден.", show_alert=True)
        return
    await state.clear()
    await state.update_data(transfer_pet_id=pet_id)
    await state.set_state(PetTransferFlow.invite_code)
    await edit_callback_screen(callback,
        f"Перенос питомца «{pet[1]}». Введи код семьи, в которую нужно перенести карточку.\n\nВсе связанные записи будут сохранены."
    )
    await callback.answer()


@dp.message(PetTransferFlow.invite_code)
async def pet_transfer_finish(message: Message, state: FSMContext):
    data = await state.get_data()
    pet_id = data.get("transfer_pet_id")
    result = await database.transfer_pet_to_family(message.from_user.id, pet_id, message.text or "")
    await state.clear()
    messages = {
        "ok": "✅ Питомец и связанные записи перенесены в выбранную семью.",
        "invalid_code": "Код должен состоять из 8 символов.",
        "forbidden": "Перенос доступен только владельцу семьи.",
        "pet_not_found": "Не удалось найти питомца в вашей семье.",
        "family_not_found": "Семья с таким кодом не найдена. Проверь код и попробуй снова.",
        "same_family": "Этот питомец уже находится в этой семье."
    }
    await render_screen(
        message,
        messages.get(result["status"], "Не удалось перенести питомца."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="👨‍👩‍👧‍👦 К семье", callback_data="family_back")]])
    )


@dp.callback_query(F.data == "family_join")
@dp.message(Command("join"))
async def family_join_start(event, state: FSMContext):
    await state.clear()
    await state.set_state(FamilyJoin.invite_code)
    if isinstance(event, CallbackQuery):
        await event.message.edit_text("Введи 8-значный код приглашения:\n\nОтправь код следующим сообщением.")
        await event.answer()
    else:
        await event.answer("Введи 8-значный код приглашения:")


@dp.message(FamilyJoin.invite_code)
async def family_join_finish(message: Message, state: FSMContext):
    result = await database.join_family(message.from_user.id, message.text or "")
    await state.clear()
    messages = {
        "ok": "🎉 Ты присоединился к семье! Все твои питомцы из личной семьи и их история перенесены в новое семейное пространство.",
        "invalid": "Код должен состоять из 8 символов. Попробуй ещё раз через /join.",
        "not_found": "Такого кода не найдено. Проверь его у владельца семьи.",
        "already_member": "Ты уже состоишь в этой семье.",
        "in_other_family": "У тебя уже есть семейное пространство. Один аккаунт может состоять только в одной семье."
    }
    await render_screen(message, messages[result["status"]], reply_markup=main_menu)


@dp.callback_query(F.data.startswith("family_remove_"))
async def family_remove_member(callback: CallbackQuery):
    try:
        member_id = int(callback.data.rsplit("_", 1)[1])
    except ValueError:
        await callback.answer("Некорректный участник.", show_alert=True)
        return
    result = await database.leave_or_remove_member(callback.from_user.id, member_id)
    if result["status"] == "ok":
        await callback.answer("Участник исключён.")
    elif result["status"] == "owner":
        await callback.answer("Владельца семьи исключить нельзя.", show_alert=True)
    else:
        await callback.answer("Недостаточно прав или участник не найден.", show_alert=True)


# =========================================================
# ДНЕВНИК, ВЕС И КАЛЕНДАРЬ — ПОКА В РАЗРАБОТКЕ
# =========================================================

async def diary_menu(message: Message, state: FSMContext):
    await state.clear()
    pets = await database.get_pets(message.from_user.id)
    if not pets:
        await render_screen(message, "Сначала добавь питомца.", reply_markup=main_menu)
        return
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"diary_{p[0]}")] for p in pets]
    await render_screen(message, "📖 Выбери питомца для дневника:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data == "diary_back")
async def diary_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    pets = await database.get_pets(callback.from_user.id)
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"diary_{p[0]}")] for p in pets]
    await edit_callback_screen(callback,
        "📖 Выбери питомца для дневника:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^diary_\d+$"))
async def diary_select(callback: CallbackQuery, state: FSMContext):
    pet_id = int(callback.data.split("_")[1])
    rows = await database.get_diary_entries(callback.from_user.id, pet_id)
    lines = ["📖 Последние записи", ""]
    for kind, entry, created, author in rows:
        author_name = await get_member_display_name(author)
        lines.append(f"• {kind} · {format_display_datetime(created)}\n{entry}\n{author_name}\n")
    if not rows:
        lines.append("Записей пока нет.")
    await state.update_data(pet_id=pet_id)
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить запись", callback_data=f"diary_new_{pet_id}")],
        [InlineKeyboardButton(text="⬅️ К выбору питомца", callback_data="diary_back")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
    ]))
    await callback.answer()


@dp.callback_query(F.data.startswith("diary_new_"))
async def diary_new(callback: CallbackQuery, state: FSMContext):
    pet_id = int(callback.data.rsplit("_", 1)[1])
    await state.update_data(pet_id=pet_id)
    await state.set_state(DiaryFlow.text)
    await edit_callback_screen(callback,"Напиши заметку для дневника (до 2000 символов).\n\nОтправь текст следующим сообщением.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="diary_back")]]))
    await callback.answer()


@dp.message(DiaryFlow.text)
async def diary_save(message: Message, state: FSMContext):
    value = (message.text or "").strip()
    if not value or len(value) > 2000:
        await render_screen(message, "Запись должна быть до 2000 символов.")
        return
    data = await state.get_data()
    ok = await database.add_diary_entry(message.from_user.id, data["pet_id"], value)
    await state.clear()
    await render_screen(message, "✅ Запись добавлена." if ok else "Не удалось сохранить запись.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))


async def weight_menu(message: Message):
    pets = await database.get_pets(message.from_user.id)
    if not pets:
        await render_screen(message, "Сначала добавь питомца.", reply_markup=main_menu)
        return
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"weight_{p[0]}")] for p in pets]
    await render_screen(message, "⚖️ Выбери питомца:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data == "weight_back")
async def weight_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    pets = await database.get_pets(callback.from_user.id)
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"weight_{p[0]}")] for p in pets]
    await edit_callback_screen(callback,
        "⚖️ Выбери питомца:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons)
    )
    await callback.answer()


@dp.callback_query(F.data.regexp(r"^weight_\d+$"))
async def weight_select(callback: CallbackQuery):
    pet_id = int(callback.data.split("_")[1])
    rows = await database.get_weight_history(callback.from_user.id, pet_id)
    lines = ["⚖️ История веса", ""]
    for weight, recorded, author in rows:
        author_name = await get_member_display_name(author)
        lines.append(f"• {weight} кг — {format_display_datetime(recorded)} · {author_name}")
    if not rows:
        lines.append("История пока пустая.")
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Записать вес", callback_data=f"weight_new_{pet_id}")],
        [InlineKeyboardButton(text="⬅️ К выбору питомца", callback_data="weight_back")],
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
    ]))
    await callback.answer()


@dp.callback_query(F.data.startswith("weight_new_"))
async def weight_new(callback: CallbackQuery, state: FSMContext):
    pet_id = int(callback.data.rsplit("_", 1)[1])
    await state.update_data(pet_id=pet_id)
    await state.set_state(WeightFlow.value)
    await edit_callback_screen(callback,"Введи вес в кг, например 4,25.\n\nОтправь значение следующим сообщением.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="weight_back")]]))
    await callback.answer()


@dp.message(WeightFlow.value)
async def weight_save(message: Message, state: FSMContext):
    try:
        value = float((message.text or "").replace(",", ".").strip())
        if not 0 < value <= 200:
            raise ValueError
    except ValueError:
        await render_screen(message, "Введи вес от 0 до 200 кг.")
        return
    data = await state.get_data()
    ok = await database.add_weight_record(message.from_user.id, data["pet_id"], value)
    await state.clear()
    await render_screen(message, "✅ Вес записан." if ok else "Не удалось сохранить вес.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))


async def calendar_menu(message: Message):
    rows = await database.get_reminders(message.from_user.id)
    lines = ["🗓 Напоминания семьи", ""]
    lines += [
        f"• {datetime.strptime(due, '%Y-%m-%d').strftime('%d.%m.%Y')} в {remind_time} — {pet}: {title}"
        for _, pet, title, due, remind_time, notes, done in rows
    ]
    if not rows:
        lines.append("Активных напоминаний пока нет.")
    buttons = [[InlineKeyboardButton(text=f"✅ Готово: {title[:28]}", callback_data=f"reminder_done_{rid}")] for rid, pet, title, due, remind_time, notes, done in rows]
    buttons.append([InlineKeyboardButton(text="➕ Добавить напоминание", callback_data="reminder_add")])
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await render_screen(message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data == "reminder_add")
async def reminder_start(callback: CallbackQuery, state: FSMContext):
    pets = await database.get_pets(callback.from_user.id)
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"remindpet_{p[0]}")] for p in pets]
    if not buttons:
        await callback.answer("Сначала добавь питомца.", show_alert=True)
        return
    buttons.append([InlineKeyboardButton(text="⬅️ К календарю", callback_data="calendar_back")])
    await edit_callback_screen(callback,"Для какого питомца напоминание?", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("remindpet_"))
async def reminder_pet(callback: CallbackQuery, state: FSMContext):
    pet_id = int(callback.data.split("_")[1])
    await state.update_data(pet_id=pet_id)
    await state.set_state(ReminderFlow.title)
    await edit_callback_screen(callback,"Что нужно напомнить?\n\nОтветь следующим сообщением.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="back_main")]]))
    await callback.answer()


@dp.message(ReminderFlow.title)
async def reminder_title(message: Message, state: FSMContext):
    title = (message.text or "").strip()
    if not title or len(title) > 100:
        await render_screen(message, "Название — до 100 символов.")
        return
    await state.update_data(title=title)
    await state.set_state(ReminderFlow.date)
    await render_screen(message, "Введи дату ДД.ММ.ГГГГ.\nНапример: 15.12.2026.")


@dp.message(ReminderFlow.date)
async def reminder_date(message: Message, state: FSMContext):
    try:
        due = datetime.strptime((message.text or "").strip(), "%d.%m.%Y").date()
        if due < datetime.now(LOCAL_TZ).date():
            raise ValueError
    except ValueError:
        await render_screen(message, "Укажи сегодняшнюю или будущую дату ДД.ММ.ГГГГ.")
        return
    await state.update_data(remind_on=due.isoformat())
    await state.set_state(ReminderFlow.time)
    await render_screen(message, "Во сколько напомнить? Введи время в формате ЧЧ:ММ по Екатеринбургу.\nНапример: 09:30.")


@dp.message(ReminderFlow.time)
async def reminder_time(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    try:
        parsed_time = datetime.strptime(raw, "%H:%M").time()
    except ValueError:
        await render_screen(message, "Введи время в формате ЧЧ:ММ, например 09:30.")
        return
    data = await state.get_data()
    ok = await database.add_reminder(
        message.from_user.id, data["pet_id"], data["title"],
        data["remind_on"], parsed_time.strftime("%H:%M")
    )
    await state.clear()
    await render_screen(
        message,
        "✅ Напоминание сохранено.\n"
        f"Дата: {datetime.strptime(data['remind_on'], '%Y-%m-%d').strftime('%d.%m.%Y')}\n"
        f"Время: {parsed_time.strftime('%H:%M')} (Екатеринбург, UTC+5)"
        if ok else "Не удалось сохранить напоминание.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏠 К календарю", callback_data="calendar_back")]])
    )


@dp.callback_query(F.data == "calendar_back")
async def calendar_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = await database.get_reminders(callback.from_user.id)
    lines = ["🗓 Напоминания семьи", ""]
    lines += [
        f"• {datetime.strptime(due, '%Y-%m-%d').strftime('%d.%m.%Y')} в {remind_time} — {pet}: {title}"
        for _, pet, title, due, remind_time, notes, done in rows
    ]
    if not rows:
        lines.append("Активных напоминаний пока нет.")
    buttons = [[InlineKeyboardButton(text=f"✅ Готово: {title[:28]}", callback_data=f"reminder_done_{rid}")] for rid, pet, title, due, remind_time, notes, done in rows]
    buttons.append([InlineKeyboardButton(text="➕ Добавить напоминание", callback_data="reminder_add")])
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


async def care_menu(message: Message, state: FSMContext):
    await state.clear()
    pets = await database.get_pets(message.from_user.id)
    if not pets:
        await render_screen(message, "Сначала добавь питомца.", reply_markup=main_menu)
        return
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"carepet_{p[0]}")] for p in pets]
    buttons.append([InlineKeyboardButton(text="📋 Семейные поручения", callback_data="assignments")])
    await render_screen(message, "🍽 Выбери питомца, чтобы отметить уход или посмотреть поручения:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))


@dp.callback_query(F.data.startswith("carepet_"))
async def care_pet(callback: CallbackQuery):
    pet_id = int(callback.data.rsplit("_", 1)[1])
    pets = await database.get_pets(callback.from_user.id)
    pet = next((p for p in pets if p[0] == pet_id), None)
    if not pet:
        await callback.answer("Питомец не найден.", show_alert=True)
        return
    buttons = [[InlineKeyboardButton(text=label, callback_data=f"carelog_{pet_id}_{kind}")] for kind, label in [
        ("Кормление", "🥣 Покормил(а)"), ("Вода", "💧 Обновил(а) воду"),
        *([("Прогулка", "🦮 Погулял(а)")] if pet[2] == "Собака" else [("Лоток", "🧹 Убрал(а) лоток")]),
        ("Уход", "🪮 Уход / гигиена")
    ]]
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await edit_callback_screen(callback,f"Отметки ухода для {pet[1]}:", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("carelog_"))
async def care_log_save(callback: CallbackQuery):
    parts = callback.data.split("_", 2)
    pet_id, care_type = int(parts[1]), parts[2]
    ok = await database.add_care_log(callback.from_user.id, pet_id, care_type)
    await callback.answer("Отметка сохранена." if ok else "Не удалось сохранить.", show_alert=not ok)
    if ok:
        await edit_callback_screen(callback,f"✅ Отмечено: {care_type}. Семья увидит эту запись в общей ленте.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))


@dp.callback_query(F.data == "assignment_create")
async def assignment_create_start(callback: CallbackQuery, state: FSMContext):
    pets = await database.get_pets(callback.from_user.id)
    if not pets:
        await callback.answer("Сначала добавь питомца.", show_alert=True)
        return
    buttons = [[InlineKeyboardButton(text=f"🐾 {p[1]}", callback_data=f"assignpet_{p[0]}")] for p in pets]
    await state.clear()
    buttons.append([InlineKeyboardButton(text="⬅️ К поручениям", callback_data="assignments")])
    await edit_callback_screen(callback,"Для какого питомца назначить поручение?", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("assignpet_"))
async def assignment_choose_pet(callback: CallbackQuery, state: FSMContext):
    pet_id = int(callback.data.rsplit("_", 1)[1])
    pets = await database.get_pets(callback.from_user.id)
    if not any(p[0] == pet_id for p in pets):
        await callback.answer("Питомец не найден.", show_alert=True)
        return
    info = await database.get_family_info(callback.from_user.id)
    members = [(uid, role) for uid, role, joined in info["members"] if uid != callback.from_user.id]
    if not members:
        await callback.answer("Сначала пригласи участника в семью.", show_alert=True)
        return
    await state.update_data(pet_id=pet_id)
    buttons = []
    for uid, role in members:
        display_name = await get_member_display_name(uid)
        buttons.append([InlineKeyboardButton(text=display_name[:60], callback_data=f"assignmember_{uid}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="assignment_create")])
    await edit_callback_screen(callback,"Кому назначить поручение?", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("assignmember_"))
async def assignment_choose_member(callback: CallbackQuery, state: FSMContext):
    assigned_id = int(callback.data.rsplit("_", 1)[1])
    info = await database.get_family_info(callback.from_user.id)
    if not any(uid == assigned_id for uid, role, joined in info["members"]):
        await callback.answer("Участник больше не состоит в семье.", show_alert=True)
        return
    await state.update_data(assigned_user_id=assigned_id)
    await state.set_state(AssignmentFlow.title)
    await edit_callback_screen(callback,"Напиши, что нужно сделать (до 100 символов).\n\nОтветь следующим сообщением.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="assignments")]]))
    await callback.answer()


@dp.message(AssignmentFlow.title)
async def assignment_enter_title(message: Message, state: FSMContext):
    title = (message.text or "").strip()
    if not title or len(title) > 100:
        await render_screen(message, "Название поручения должно быть до 100 символов.")
        return
    await state.update_data(title=title)
    await state.set_state(AssignmentFlow.due_on)
    await render_screen(message, "Укажи срок ДД.ММ.ГГГГ или отправь «-», если срока нет.")


@dp.message(AssignmentFlow.due_on)
async def assignment_save(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    due_on = None
    if raw != "-":
        try:
            due_on = datetime.strptime(raw, "%d.%m.%Y").date().isoformat()
        except ValueError:
            await render_screen(message, "Введи дату в формате ДД.ММ.ГГГГ или «-».")
            return
    data = await state.get_data()
    ok = await database.assign_task(message.from_user.id, data["pet_id"], data["assigned_user_id"], data["title"], due_on)
    await state.clear()
    await render_screen(message, "✅ Поручение назначено." if ok else "Не удалось назначить поручение.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 К поручениям", callback_data="assignments")],[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))


@dp.callback_query(F.data == "assignments")
async def assignments_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    rows = await database.get_family_assignments(callback.from_user.id)
    lines = ["📋 Семейные поручения", ""]
    buttons = [[InlineKeyboardButton(text="➕ Назначить поручение", callback_data="assignment_create")]]
    for assignment_id, pet_name, title, assigned_to, assigned_by, due_on, completed in rows:
        display_name = await get_member_display_name(assigned_to)
        lines.append(f"• {pet_name}: {title}\n  Ответственный: {display_name}" + (f" · до {due_on}" if due_on else ""))
        if not completed:
            buttons.append([InlineKeyboardButton(text=f"✅ Выполнить: {title[:28]}", callback_data=f"assignment_confirm_{assignment_id}")])
    if not rows:
        lines.append("Пока нет активных поручений. Назначение новых поручений можно добавить из следующего этапа.")
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")])
    await edit_callback_screen(callback,"\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await callback.answer()


@dp.callback_query(F.data.startswith("assignment_confirm_"))
async def assignment_confirm(callback: CallbackQuery):
    assignment_id = int(callback.data.rsplit("_", 1)[1])
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да, выполнить", callback_data=f"assignment_done_{assignment_id}")],
        [InlineKeyboardButton(text="↩️ Отмена", callback_data="assignment_cancel")]
    ])
    await edit_callback_screen(callback,
        "Подтвердить выполнение поручения? Запись появится в семейной ленте.",
        reply_markup=keyboard
    )
    await callback.answer()


@dp.callback_query(F.data == "assignment_cancel")
async def assignment_cancel(callback: CallbackQuery):
    await edit_callback_screen(callback,"Выполнение поручения отменено. Изменений нет.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📋 К поручениям", callback_data="assignments")],[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))
    await callback.answer("Отменено")


@dp.callback_query(F.data.startswith("assignment_done_"))
async def assignment_done(callback: CallbackQuery):
    assignment_id = int(callback.data.rsplit("_", 1)[1])
    ok = await database.complete_family_assignment(callback.from_user.id, assignment_id)
    await callback.answer("Поручение выполнено." if ok else "Не удалось выполнить.", show_alert=not ok)
    if ok:
        await assignments_menu(callback)


@dp.callback_query(F.data.startswith("reminder_done_"))
async def reminder_done(callback: CallbackQuery):
    reminder_id = int(callback.data.rsplit("_", 1)[1])
    ok = await database.complete_reminder(callback.from_user.id, reminder_id)
    await callback.answer("Напоминание закрыто." if ok else "Не удалось обновить.", show_alert=not ok)
    if ok:
        await edit_callback_screen(callback,"✅ Напоминание отмечено выполненным.", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="🏠 К календарю", callback_data="calendar_back")]]))


async def family_activity(message: Message):
    rows = await database.get_activity_log(message.from_user.id)
    if not rows:
        await render_screen(message, "📰 Пока событий нет. Когда семья начнёт вести дневник, отмечать уход и записывать вес, события появятся здесь.", reply_markup=main_menu)
        return
    lines = ["📰 Последние события семьи", ""]
    for user_id, action, details, created_at in rows:
        display_name = await get_member_display_name(user_id)
        lines.append(f"• {action}: {details}\n  {display_name} · {format_display_datetime(created_at)}")
    await render_screen(message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]]))


# =========================================================
# ПОМОЩЬ
# =========================================================

@dp.message(Command("help"))
async def help_message(message: Message):
    await render_screen(
        message,
        "🐾 «Лапория» — помощник для владельцев кошек и собак.\n\n"
        "Доступные разделы:\n"
        "🐾 Мои питомцы — карточки и данные животных.\n"
        "📅 Мой день — ежедневные задания и награды.\n"
        "📖 Дневник — заметки о питомцах.\n"
        "⚖️ История веса — динамика веса.\n"
        "🗓 Календарь — семейные напоминания.\n"
        "🏆 Достижения — опыт и прогресс.\n"
        "👨‍👩‍👧‍👦 Семья — участники и приглашения.\n"
        "📰 Лента семьи — общие события.\n"
        "🍽 Уход и поручения — уход и задачи для семьи.\n\n"
        "Выбирай раздел в главном меню.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ В меню", callback_data="back_main")]
        ])
    )


# =========================================================
# НЕИЗВЕСТНЫЕ СООБЩЕНИЯ
# =========================================================

@dp.message()
async def other_sections(message: Message):
    await render_screen(
        message,
        "Выбери нужный раздел с помощью кнопок меню.",
        reply_markup=main_menu
    )


# =========================================================
# АВТОМАТИЧЕСКАЯ ЕЖЕДНЕВНАЯ ОТПРАВКА В 09:00 ЕКБ
# =========================================================

async def send_daily_tasks_to_user(user_id: int, chat_id: int, today: str):
    pets = await database.get_pets(user_id)
    if not pets:
        return

    await database.ensure_daily_tasks(user_id, pets)
    tasks = await database.get_daily_tasks(user_id)
    if not tasks:
        return

    text = "🌞 ДОБРОЕ УТРО! Твои задания на сегодня\n"
    text += "Выполняй их в удобное время и получай XP.\n\n"
    buttons = []
    current_pet_id = None

    for task in tasks:
        (
            task_id, pet_id, pet_name, title, description,
            xp, completed, difficulty, rarity
        ) = task

        if pet_id != current_pet_id:
            current_pet_id = pet_id
            text += f"\n🐾 {pet_name}\n"

        rarity_text = " ✨ Редкое задание" if rarity == "Редкое" else ""
        status = "✅ Уже выполнено" if completed else "⏳ Ждёт выполнения"
        text += (
            f"\n{title}{rarity_text}\n"
            f"{description}\n"
            f"Сложность: {difficulty} · Награда: {xp} XP\n"
            f"{status}\n"
        )

        if not completed:
            buttons.append([
                InlineKeyboardButton(
                    text=f"✅ Выполнить: {title[:35]}",
                    callback_data=f"task_confirm_{task_id}"
                )
            ])

    text += "\nОткрыть все задания можно также через меню «Ежедневные задания»."
    keyboard = InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None

    await bot.send_message(chat_id, text, reply_markup=keyboard)
    await database.mark_daily_delivery_sent(user_id, today)


async def send_due_reminders():
    now = datetime.now(LOCAL_TZ)
    now_date = now.date().isoformat()
    now_time = now.strftime("%H:%M")
    due = await database.get_due_reminders(now_date, now_time)
    for reminder_id, family_id, pet_name, title, remind_on, remind_time, notes in due:
        pending_chats = await database.get_pending_reminder_chats(reminder_id, family_id)
        for user_id, chat_id in pending_chats:
            try:
                readable_date = datetime.strptime(remind_on, "%Y-%m-%d").strftime("%d.%m.%Y")
                await bot.send_message(
                    chat_id,
                    f"🔔 Напоминание для {pet_name}: {title}\n"
                    f"Дата: {readable_date}\nВремя: {remind_time} (Екатеринбург)"
                    + (f"\n{notes}" if notes else "")
                )
                await database.mark_reminder_recipient_sent(reminder_id, user_id)
            except Exception as error:
                print(f"Не удалось отправить напоминание пользователю {user_id}: {error}")
        await database.mark_reminder_notified(reminder_id)


async def daily_task_scheduler():
    while True:
        now = datetime.now(LOCAL_TZ)
        try:
            await send_due_reminders()
        except Exception as error:
            print(f"Ошибка проверки напоминаний: {error}")
        today = now.date().isoformat()

        if (now.hour, now.minute) >= (DAILY_SEND_HOUR, DAILY_SEND_MINUTE):
            users = await database.get_active_users()

            for user_id, chat_id in users:
                if await database.was_daily_delivery_sent(user_id, today):
                    continue

                try:
                    await send_daily_tasks_to_user(user_id, chat_id, today)
                except Exception as error:
                    # Не останавливаем рассылку остальным пользователям.
                    print(f"Не удалось отправить задания пользователю {user_id}: {error}")

        await asyncio.sleep(30)


# =========================================================
# ЗАПУСК
# =========================================================

async def main():
    await database.init_db()

    scheduler_task = asyncio.create_task(daily_task_scheduler())
    try:
        await dp.start_polling(bot)
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


if __name__ == "__main__":
    asyncio.run(main())
