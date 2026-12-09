import aiosqlite
import random
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Asia/Yekaterinburg")


def local_today():
    return datetime.now(LOCAL_TZ).date()

DB_NAME = "laporia.db"


# =========================================================
# ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ
# =========================================================

async def init_db():
    async with aiosqlite.connect(DB_NAME) as db:

        await db.execute("""
            CREATE TABLE IF NOT EXISTS pets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                animal_type TEXT NOT NULL,
                birth_date TEXT,
                approximate_age TEXT,
                gender TEXT,
                breed TEXT,
                weight REAL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor = await db.execute("PRAGMA table_info(pets)")
        columns = [row[1] for row in await cursor.fetchall()]

        if "approximate_age" not in columns:
            await db.execute(
                "ALTER TABLE pets ADD COLUMN approximate_age TEXT"
            )

        # Семьи и совместный доступ
        await db.execute("""
            CREATE TABLE IF NOT EXISTS families (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL DEFAULT 'Моя семья',
                owner_id INTEGER NOT NULL,
                invite_code TEXT UNIQUE NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS family_members (
                family_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL UNIQUE,
                role TEXT NOT NULL DEFAULT 'member',
                joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (family_id, user_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS diary_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                entry_type TEXT NOT NULL DEFAULT 'Заметка',
                text TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS weight_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                weight REAL NOT NULL,
                recorded_on TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                remind_on TEXT NOT NULL,
                notes TEXT,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Успешная доставка напоминаний каждому участнику отдельно.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS reminder_deliveries (
                reminder_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (reminder_id, user_id)
            )
        """)

        cursor = await db.execute("PRAGMA table_info(reminders)")
        reminder_columns = [row[1] for row in await cursor.fetchall()]
        if "notified_at" not in reminder_columns:
            await db.execute("ALTER TABLE reminders ADD COLUMN notified_at TIMESTAMP")
        if "remind_time" not in reminder_columns:
            await db.execute("ALTER TABLE reminders ADD COLUMN remind_time TEXT NOT NULL DEFAULT '09:00'")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS care_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                care_type TEXT NOT NULL,
                notes TEXT,
                logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS task_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                assigned_user_id INTEGER NOT NULL,
                assigned_by INTEGER NOT NULL,
                title TEXT NOT NULL,
                due_on TEXT,
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                family_id INTEGER NOT NULL,
                pet_id INTEGER,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor = await db.execute("PRAGMA table_info(pets)")
        pet_columns = [row[1] for row in await cursor.fetchall()]
        if "family_id" not in pet_columns:
            await db.execute("ALTER TABLE pets ADD COLUMN family_id INTEGER")

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_family_members_user
            ON family_members(user_id)
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_diary_family_pet
            ON diary_entries(family_id, pet_id, created_at)
        """)
        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_reminders_family_date
            ON reminders(family_id, remind_on, completed)
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS owner_progress (
                user_id INTEGER PRIMARY KEY,
                xp INTEGER NOT NULL DEFAULT 0
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS pet_progress (
                pet_id INTEGER PRIMARY KEY,
                xp INTEGER NOT NULL DEFAULT 0
            )
        """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS daily_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL,
                task_date TEXT NOT NULL,
                task_key TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                xp INTEGER NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                completed_at TIMESTAMP,
                UNIQUE(user_id, pet_id, task_date, task_key)
            )
        """)

        cursor = await db.execute("PRAGMA table_info(daily_tasks)")
        task_columns = [row[1] for row in await cursor.fetchall()]

        if "difficulty" not in task_columns:
            await db.execute("""
                ALTER TABLE daily_tasks
                ADD COLUMN difficulty TEXT NOT NULL DEFAULT 'Обычное'
            """)

        if "rarity" not in task_columns:
            await db.execute("""
                ALTER TABLE daily_tasks
                ADD COLUMN rarity TEXT NOT NULL DEFAULT 'Обычное'
            """)

        await db.execute("""
            CREATE TABLE IF NOT EXISTS achievements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                pet_id INTEGER NOT NULL DEFAULT 0,
                achievement_key TEXT NOT NULL,
                title TEXT NOT NULL,
                earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, pet_id, achievement_key)
            )
        """)

        # Старая еженедельная награда за 10 ежедневных заданий.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS weekly_rewards (
                user_id INTEGER NOT NULL,
                week_start TEXT NOT NULL,
                claimed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, week_start)
            )
        """)

        # Пользователи, которым разрешена ежедневная рассылка.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS bot_users (
                user_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        cursor = await db.execute("PRAGMA table_info(bot_users)")
        user_columns = [row[1] for row in await cursor.fetchall()]
        for column in ("first_name", "last_name", "username"):
            if column not in user_columns:
                await db.execute(f"ALTER TABLE bot_users ADD COLUMN {column} TEXT")

        # Защита от повторной ежедневной отправки.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS daily_deliveries (
                user_id INTEGER NOT NULL,
                delivery_date TEXT NOT NULL,
                sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, delivery_date)
            )
        """)

        # Новая система благотворительных заданий.
        await db.execute("""
            CREATE TABLE IF NOT EXISTS weekly_charity_tasks (
                user_id INTEGER NOT NULL,
                week_start TEXT NOT NULL,
                task_key TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                claimed_at TIMESTAMP,
                PRIMARY KEY(user_id, week_start)
            )
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_user_date
            ON daily_tasks(user_id, task_date)
        """)

        await db.execute("""
            CREATE INDEX IF NOT EXISTS idx_tasks_pet_date
            ON daily_tasks(pet_id, task_date)
        """)

        await db.commit()


# =========================================================
# РЕГИСТРАЦИЯ ПОЛЬЗОВАТЕЛЕЙ И ЕЖЕДНЕВНАЯ РАССЫЛКА
# =========================================================

async def register_user(user_id, chat_id, first_name=None, last_name=None, username=None):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT INTO bot_users (
                user_id, chat_id, is_active, first_name, last_name, username
            )
            VALUES (?, ?, 1, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                chat_id = excluded.chat_id,
                is_active = 1,
                first_name = excluded.first_name,
                last_name = excluded.last_name,
                username = excluded.username
        """, (user_id, chat_id, first_name, last_name, username))
        await db.commit()

    # Создаём личную семью при первом запуске и привязываем прежние карточки.
    family_id = await get_or_create_family(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "UPDATE pets SET family_id = ? WHERE user_id = ? AND family_id IS NULL",
            (family_id, user_id)
        )
        await db.commit()


async def get_user_display_name(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "SELECT first_name, last_name, username FROM bot_users WHERE user_id = ?",
            (user_id,)
        )
        row = await cursor.fetchone()
    if not row:
        return None
    full_name = " ".join(part for part in (row[0], row[1]) if part)
    if full_name:
        return full_name
    if row[2]:
        return "@" + row[2]
    return None


async def get_active_users():
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT user_id, chat_id
            FROM bot_users
            WHERE is_active = 1
        """)
        return await cursor.fetchall()


async def was_daily_delivery_sent(user_id, delivery_date):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT 1 FROM daily_deliveries
            WHERE user_id = ? AND delivery_date = ?
        """, (user_id, delivery_date))
        return await cursor.fetchone() is not None


async def mark_daily_delivery_sent(user_id, delivery_date):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            INSERT OR IGNORE INTO daily_deliveries (user_id, delivery_date)
            VALUES (?, ?)
        """, (user_id, delivery_date))
        await db.commit()
        return cursor.rowcount == 1


async def deactivate_user(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            UPDATE bot_users SET is_active = 0 WHERE user_id = ?
        """, (user_id,))
        await db.commit()


# =========================================================
# ПИТОМЦЫ
# =========================================================

async def add_pet(
    user_id,
    name,
    animal_type,
    birth_date=None,
    approximate_age=None,
    gender=None,
    breed=None,
    weight=None
):
    family_id = await get_or_create_family(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            INSERT INTO pets (
                user_id, family_id, name, animal_type, birth_date,
                approximate_age, gender, breed, weight
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id, family_id, name, animal_type, birth_date,
            approximate_age, gender, breed, weight
        ))

        pet_id = cursor.lastrowid

        await db.execute("""
            INSERT OR IGNORE INTO pet_progress (pet_id, xp)
            VALUES (?, 0)
        """, (pet_id,))

        await db.commit()
        return pet_id


async def update_pet_field(user_id, pet_id, field, value):
    allowed_fields = {
        "name", "birth_date", "approximate_age",
        "gender", "breed", "weight"
    }
    if field not in allowed_fields:
        return False

    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await get_family_id(user_id)
        if family_id is None:
            return False
        cursor = await db.execute(
            f"UPDATE pets SET {field} = ? WHERE family_id = ? AND id = ?",
            (value, family_id, pet_id)
        )
        await db.commit()
        return cursor.rowcount == 1


async def get_pets(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT id, name, animal_type, birth_date,
                   approximate_age, gender, breed, weight
            FROM pets
            WHERE family_id = ?
            ORDER BY id DESC
        """, (await get_family_id(user_id),))

        return await cursor.fetchall()


async def get_pet(user_id, pet_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT id, name, animal_type, birth_date,
                   approximate_age, gender, breed, weight
            FROM pets
            WHERE family_id = ? AND id = ?
        """, (await get_family_id(user_id), pet_id))

        return await cursor.fetchone()


# =========================================================
# ЕЖЕДНЕВНЫЕ ЗАДАНИЯ
# =========================================================

# Формат:
# key, title, description, xp, difficulty, rarity

TASKS = {
    "Кошка": [
        (
            "water", "Обновить питьевую воду",
            "Вымойте миску и налейте свежую воду.",
            5, "Лёгкое", "Обычное"
        ),
        (
            "toy_check", "Проверить игрушки",
            "Уберите игрушки с повреждёнными деталями.",
            10, "Лёгкое", "Обычное"
        ),
        (
            "observe", "Понаблюдать за настроением",
            "Отметьте аппетит, активность и поведение питомца.",
            10, "Лёгкое", "Обычное"
        ),
        (
            "play", "Поиграть вместе 10 минут",
            "Устройте короткую игру с безопасной игрушкой.",
            15, "Обычное", "Обычное"
        ),
        (
            "brush", "Уделить время уходу",
            "Аккуратно расчешите питомца, если он к этому привык.",
            20, "Обычное", "Обычное"
        ),
        (
            "sniff", "Организовать игру на поиск",
            "Спрячьте несколько кусочков привычного корма.",
            30, "Среднее", "Обычное"
        ),
        (
            "environment", "Обогатить пространство",
            "Добавьте коробку или безопасное место для наблюдения.",
            35, "Среднее", "Обычное"
        ),
        (
            "training", "Закрепить полезный навык",
            "Проведите короткое позитивное занятие.",
            50, "Сложное", "Обычное"
        ),
    ],

    "Собака": [
        (
            "water", "Обновить питьевую воду",
            "Вымойте миску и налейте свежую воду.",
            5, "Лёгкое", "Обычное"
        ),
        (
            "toy_check", "Проверить игрушки и амуницию",
            "Убедитесь, что игрушки, поводок и застёжки целы.",
            10, "Лёгкое", "Обычное"
        ),
        (
            "paws", "Осмотреть лапы",
            "После прогулки проверьте подушечки лап.",
            10, "Лёгкое", "Обычное"
        ),
        (
            "play", "Поиграть вместе",
            "Выберите подходящую питомцу игру.",
            15, "Обычное", "Обычное"
        ),
        (
            "groom", "Уделить время уходу",
            "Аккуратно расчешите питомца, если он привык.",
            20, "Обычное", "Обычное"
        ),
        (
            "sniff", "Устроить игру на поиск",
            "Предложите найти несколько кусочков привычного корма.",
            30, "Среднее", "Обычное"
        ),
        (
            "walk", "Исследовать новый маршрут",
            "Выберите спокойный и безопасный маршрут для прогулки.",
            35, "Среднее", "Обычное"
        ),
        (
            "training", "Потренировать команду",
            "Повторите знакомую команду с похвалой.",
            50, "Сложное", "Обычное"
        ),
    ],
}


RARE_TASKS = {
    "Кошка": [
        (
            "cat_rare_quest", "Домашний квест",
            "Подготовьте несколько безопасных точек с игрушками и привычным кормом.",
            80, "Особое", "Редкое"
        ),
    ],

    "Собака": [
        (
            "dog_rare_quest", "Большой поисковый квест",
            "Организуйте несколько безопасных этапов поиска привычного лакомства.",
            90, "Особое", "Редкое"
        ),
    ],
}


async def ensure_daily_tasks(user_id, pets):
    today = local_today().isoformat()

    async with aiosqlite.connect(DB_NAME) as db:
        for pet in pets:
            pet_id, name, animal_type = pet[0], pet[1], pet[2]

            if animal_type not in TASKS:
                continue

            # Если задания на сегодня уже созданы, не меняем их.
            cursor = await db.execute("""
                SELECT COUNT(*) FROM daily_tasks
                WHERE user_id = ? AND pet_id = ? AND task_date = ?
            """, (user_id, pet_id, today))
            existing_count = (await cursor.fetchone())[0]
            if existing_count > 0:
                continue

            pool = TASKS[animal_type]
            easy = [task for task in pool if task[4] == "Лёгкое"]
            normal = [task for task in pool if task[4] == "Обычное"]
            challenging = [
                task for task in pool
                if task[4] in ("Среднее", "Сложное")
            ]

            if not easy or not normal or not challenging:
                continue

            selected = [
                random.choice(easy),
                random.choice(normal),
                random.choice(challenging)
            ]

            rare_pool = RARE_TASKS.get(animal_type, [])
            if rare_pool and random.random() < 0.15:
                selected[2] = random.choice(rare_pool)

            for key, title, description, xp, difficulty, rarity in selected:
                await db.execute("""
                    INSERT OR IGNORE INTO daily_tasks (
                        user_id, pet_id, task_date, task_key,
                        title, description, xp, difficulty, rarity
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id, pet_id, today, key,
                    title, description, xp, difficulty, rarity
                ))

        await db.commit()

async def get_daily_tasks(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT t.id, t.pet_id, p.name, t.title,
                   t.description, t.xp, t.completed,
                   t.difficulty, t.rarity
            FROM daily_tasks t
            JOIN pets p ON p.id = t.pet_id
            WHERE t.user_id = ? AND t.task_date = ?
            ORDER BY p.id DESC, t.id
        """, (user_id, local_today().isoformat()))

        return await cursor.fetchall()


async def complete_task(user_id, task_id):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute("""
            SELECT id, pet_id, xp, completed
            FROM daily_tasks
            WHERE id = ? AND user_id = ? AND task_date = ?
        """, (
            task_id,
            user_id,
            local_today().isoformat()
        ))

        task = await cursor.fetchone()

        if not task:
            await db.rollback()
            return {"status": "missing"}

        if task[3]:
            await db.rollback()
            return {"status": "done"}

        _, pet_id, xp, _ = task

        cursor = await db.execute("""
            UPDATE daily_tasks
            SET completed = 1, completed_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ? AND completed = 0
        """, (task_id, user_id))

        if cursor.rowcount != 1:
            await db.rollback()
            return {"status": "done"}

        await db.execute("""
            INSERT OR IGNORE INTO owner_progress (user_id, xp)
            VALUES (?, 0)
        """, (user_id,))

        await db.execute("""
            UPDATE owner_progress
            SET xp = xp + ?
            WHERE user_id = ?
        """, (xp, user_id))

        await db.execute("""
            INSERT OR IGNORE INTO pet_progress (pet_id, xp)
            VALUES (?, 0)
        """, (pet_id,))

        await db.execute("""
            UPDATE pet_progress
            SET xp = xp + ?
            WHERE pet_id = ?
        """, (xp, pet_id))

        await db.commit()

        return {
            "status": "ok",
            "xp": xp,
            "pet_id": pet_id
        }


# =========================================================
# XP И УРОВНИ
# =========================================================

async def get_progress(user_id, pet_id=None):
    async with aiosqlite.connect(DB_NAME) as db:

        if pet_id is None:
            cursor = await db.execute("""
                SELECT xp FROM owner_progress
                WHERE user_id = ?
            """, (user_id,))
        else:
            cursor = await db.execute("""
                SELECT pp.xp
                FROM pet_progress pp
                JOIN pets p ON p.id = pp.pet_id
                WHERE p.user_id = ? AND pp.pet_id = ?
            """, (user_id, pet_id))

        row = await cursor.fetchone()
        return row[0] if row else 0


def level_for_xp(xp):
    return xp // 100 + 1


async def get_stats(user_id, pet_id=None):
    async with aiosqlite.connect(DB_NAME) as db:

        if pet_id is None:
            cursor = await db.execute("""
                SELECT COUNT(*) FROM daily_tasks
                WHERE user_id = ? AND completed = 1
            """, (user_id,))
        else:
            cursor = await db.execute("""
                SELECT COUNT(*) FROM daily_tasks
                WHERE user_id = ? AND pet_id = ? AND completed = 1
            """, (user_id, pet_id))

        completed = (await cursor.fetchone())[0]
        xp = await get_progress(user_id, pet_id)

        return {
            "xp": xp,
            "level": level_for_xp(xp),
            "completed": completed
        }


# =========================================================
# СЕРИЯ ВЫПОЛНЕНИЯ ЗАДАНИЙ
# =========================================================

async def get_streak(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT DISTINCT task_date
            FROM daily_tasks
            WHERE user_id = ? AND completed = 1
            ORDER BY task_date DESC
            LIMIT 60
        """, (user_id,))

        dates = {
            date.fromisoformat(row[0])
            for row in await cursor.fetchall()
        }

    if not dates:
        return 0

    current = local_today()

    if current not in dates:
        current -= timedelta(days=1)

    streak = 0

    while current in dates:
        streak += 1
        current -= timedelta(days=1)

    return streak


# =========================================================
# ДОСТИЖЕНИЯ
# =========================================================

async def award_achievements(user_id, pet_id):
    earned = []

    async with aiosqlite.connect(DB_NAME) as db:

        cursor = await db.execute("""
            SELECT COUNT(*) FROM daily_tasks
            WHERE user_id = ? AND completed = 1
        """, (user_id,))

        owner_count = (await cursor.fetchone())[0]

        cursor = await db.execute("""
            SELECT COUNT(*) FROM daily_tasks
            WHERE user_id = ? AND pet_id = ? AND completed = 1
        """, (user_id, pet_id))

        pet_count = (await cursor.fetchone())[0]

        owner_defs = [
            ("owner_first", "Первый шаг", 1),
            ("owner_10", "Заботливый хозяин", 10),
            ("owner_50", "Настоящий энтузиаст", 50),
        ]

        pet_defs = [
            ("pet_first", "Первое достижение", 1),
            ("pet_10", "Маленькие победы", 10),
            ("pet_25", "Верный друг", 25),
        ]

        for key, title, target in owner_defs:
            if owner_count >= target:
                cursor = await db.execute("""
                    INSERT OR IGNORE INTO achievements (
                        user_id, pet_id, achievement_key, title
                    )
                    VALUES (?, 0, ?, ?)
                """, (user_id, key, title))

                if cursor.rowcount:
                    earned.append(title)

        for key, title, target in pet_defs:
            if pet_count >= target:
                cursor = await db.execute("""
                    INSERT OR IGNORE INTO achievements (
                        user_id, pet_id, achievement_key, title
                    )
                    VALUES (?, ?, ?, ?)
                """, (user_id, pet_id, key, title))

                if cursor.rowcount:
                    earned.append(title)

        await db.commit()

    return earned


async def get_achievements(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT a.title, p.name, a.earned_at
            FROM achievements a
            LEFT JOIN pets p ON p.id = a.pet_id
            WHERE a.user_id = ?
            ORDER BY a.earned_at DESC
        """, (user_id,))

        return await cursor.fetchall()


# =========================================================
# СТАРАЯ ЕЖЕНЕДЕЛЬНАЯ НАГРАДА
# 10 ВЫПОЛНЕННЫХ ЕЖЕДНЕВНЫХ ЗАДАНИЙ = 50 XP
# =========================================================

async def get_weekly_challenge(user_id):
    today = local_today()

    week_start = (
        today - timedelta(days=today.weekday())
    ).isoformat()

    week_end = (
        today + timedelta(days=6 - today.weekday())
    ).isoformat()

    async with aiosqlite.connect(DB_NAME) as db:

        cursor = await db.execute("""
            SELECT COUNT(*) FROM daily_tasks
            WHERE user_id = ?
            AND completed = 1
            AND task_date BETWEEN ? AND ?
        """, (user_id, week_start, week_end))

        progress = (await cursor.fetchone())[0]

        cursor = await db.execute("""
            SELECT 1 FROM weekly_rewards
            WHERE user_id = ? AND week_start = ?
        """, (user_id, week_start))

        claimed = await cursor.fetchone() is not None

    return {
        "progress": progress,
        "target": 10,
        "claimed": claimed,
        "week_start": week_start
    }


async def claim_weekly_reward(user_id):
    challenge = await get_weekly_challenge(user_id)

    if challenge["progress"] < challenge["target"]:
        return False

    if challenge["claimed"]:
        return False

    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute("""
            INSERT OR IGNORE INTO weekly_rewards (
                user_id, week_start
            )
            VALUES (?, ?)
        """, (user_id, challenge["week_start"]))

        if cursor.rowcount:
            await db.execute("""
                INSERT OR IGNORE INTO owner_progress (user_id, xp)
                VALUES (?, 0)
            """, (user_id,))

            await db.execute("""
                UPDATE owner_progress
                SET xp = xp + 50
                WHERE user_id = ?
            """, (user_id,))

            await db.commit()
            return True

        await db.rollback()
        return False


# =========================================================
# ЕЖЕНЕДЕЛЬНАЯ БЛАГОТВОРИТЕЛЬНОСТЬ
# =========================================================

CHARITY_TASKS = [
    (
        "feed_stray",
        "Покормить бездомное животное",
        "Если встретите бездомное животное, помогите ему подходящим кормом. "
        "Не подходите к незнакомому животному, если это небезопасно."
    ),
    (
        "shelter_food",
        "Помочь местному приюту",
        "Передайте корм или необходимые вещи в местный приют для животных."
    ),
    (
        "help_volunteers",
        "Поддержать волонтёров",
        "Узнайте, какая помощь нужна местным волонтёрам, и по возможности помогите."
    ),
    (
        "water_strays",
        "Позаботиться о воде",
        "В безопасном и разрешённом месте оставьте чистую воду для животных."
    ),
    (
        "share_shelter",
        "Рассказать о приюте",
        "Поделитесь проверенной информацией о приюте или животном, которому ищут дом."
    ),
]


def get_current_week_start():
    today = local_today()
    return (
        today - timedelta(days=today.weekday())
    ).isoformat()


async def get_weekly_charity_task(user_id):
    """
    Возвращает одно благотворительное задание на аккаунт.
    Задание сохраняется на всю текущую неделю.
    """

    week_start = get_current_week_start()

    async with aiosqlite.connect(DB_NAME) as db:

        cursor = await db.execute("""
            SELECT task_key, title, description, completed, claimed_at
            FROM weekly_charity_tasks
            WHERE user_id = ? AND week_start = ?
        """, (user_id, week_start))

        task = await cursor.fetchone()

        if task is None:
            selected = random.choice(CHARITY_TASKS)

            await db.execute("""
                INSERT OR IGNORE INTO weekly_charity_tasks (
                    user_id, week_start, task_key,
                    title, description
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                user_id,
                week_start,
                selected[0],
                selected[1],
                selected[2]
            ))

            await db.commit()

            cursor = await db.execute("""
                SELECT task_key, title, description, completed, claimed_at
                FROM weekly_charity_tasks
                WHERE user_id = ? AND week_start = ?
            """, (user_id, week_start))

            task = await cursor.fetchone()

        return {
            "task_key": task[0],
            "title": task[1],
            "description": task[2],
            "completed": bool(task[3]),
            "claimed": task[4] is not None,
            "week_start": week_start,
            "xp": 50
        }


async def complete_weekly_charity_task(user_id):
    """
    Выполняет благотворительное задание.
    Начисляет 50 XP и выдаёт достижение один раз за неделю.
    """

    week_start = get_current_week_start()

    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute("""
            SELECT completed, claimed_at
            FROM weekly_charity_tasks
            WHERE user_id = ? AND week_start = ?
        """, (user_id, week_start))

        task = await cursor.fetchone()

        if task is None:
            await db.rollback()
            return {"status": "missing"}

        if task[1] is not None:
            await db.rollback()
            return {"status": "claimed"}

        if task[0]:
            await db.rollback()
            return {"status": "claimed"}

        await db.execute("""
            UPDATE weekly_charity_tasks
            SET completed = 1,
                claimed_at = CURRENT_TIMESTAMP
            WHERE user_id = ? AND week_start = ?
        """, (user_id, week_start))

        await db.execute("""
            INSERT OR IGNORE INTO owner_progress (user_id, xp)
            VALUES (?, 0)
        """, (user_id,))

        await db.execute("""
            UPDATE owner_progress
            SET xp = xp + 50
            WHERE user_id = ?
        """, (user_id,))

        cursor = await db.execute("""
            INSERT OR IGNORE INTO achievements (
                user_id, pet_id, achievement_key, title
            )
            VALUES (?, 0, 'kind_heart', 'Доброе сердце')
        """, (user_id,))

        achievement_earned = cursor.rowcount == 1

        await db.commit()

        return {
            "status": "ok",
            "xp": 50,
            "achievement_earned": achievement_earned
        }


# =========================================================
# СЕМЬЯ, ДНЕВНИК, ВЕС, НАПОМИНАНИЯ И ЖУРНАЛ
# =========================================================

import secrets
import string


async def get_family_id(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "SELECT family_id FROM family_members WHERE user_id = ?",
            (user_id,)
        )
        row = await cursor.fetchone()
        return row[0] if row else None


async def get_or_create_family(user_id):
    family_id = await get_family_id(user_id)
    if family_id is not None:
        return family_id

    code = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(8))
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT family_id FROM family_members WHERE user_id = ?",
            (user_id,)
        )
        row = await cursor.fetchone()
        if row:
            await db.commit()
            return row[0]

        cursor = await db.execute(
            "INSERT INTO families (name, owner_id, invite_code) VALUES (?, ?, ?)",
            ("Семья Лапории", user_id, code)
        )
        family_id = cursor.lastrowid
        await db.execute(
            "INSERT INTO family_members (family_id, user_id, role) VALUES (?, ?, 'owner')",
            (family_id, user_id)
        )
        await db.commit()
    return family_id


async def get_family_info(user_id):
    family_id = await get_or_create_family(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT f.name, f.invite_code, f.owner_id,
                   (SELECT COUNT(*) FROM family_members m WHERE m.family_id = f.id)
            FROM families f WHERE f.id = ?
        """, (family_id,))
        info = await cursor.fetchone()
        cursor = await db.execute("""
            SELECT m.user_id, m.role, m.joined_at
            FROM family_members m WHERE m.family_id = ?
            ORDER BY CASE m.role WHEN 'owner' THEN 0 ELSE 1 END, m.joined_at
        """, (family_id,))
        members = await cursor.fetchall()
        return {"id": family_id, "name": info[0], "invite_code": info[1],
                "owner_id": info[2], "member_count": info[3], "members": members}


async def transfer_pet_to_family(owner_id, pet_id, invite_code):
    """Переносит питомца и все связанные записи в другую семью одной транзакцией."""
    code = (invite_code or "").strip().upper()
    if len(code) != 8:
        return {"status": "invalid_code"}

    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute(
            "SELECT family_id, role FROM family_members WHERE user_id = ?",
            (owner_id,)
        )
        actor = await cursor.fetchone()
        if not actor or actor[1] != "owner":
            await db.rollback()
            return {"status": "forbidden"}

        source_family_id = actor[0]
        cursor = await db.execute(
            "SELECT id FROM pets WHERE id = ? AND family_id = ?",
            (pet_id, source_family_id)
        )
        if not await cursor.fetchone():
            await db.rollback()
            return {"status": "pet_not_found"}

        cursor = await db.execute(
            "SELECT id FROM families WHERE invite_code = ?",
            (code,)
        )
        target = await cursor.fetchone()
        if not target:
            await db.rollback()
            return {"status": "family_not_found"}

        target_family_id = target[0]
        if target_family_id == source_family_id:
            await db.rollback()
            return {"status": "same_family"}

        # Все таблицы с family_id и pet_id должны переехать вместе с карточкой.
        for table in (
            "diary_entries",
            "weight_history",
            "reminders",
            "care_logs",
            "task_assignments",
            "activity_logs",
        ):
            await db.execute(
                f"UPDATE {table} SET family_id = ? WHERE pet_id = ? AND family_id = ?",
                (target_family_id, pet_id, source_family_id)
            )

        await db.execute(
            "UPDATE pets SET family_id = ? WHERE id = ? AND family_id = ?",
            (target_family_id, pet_id, source_family_id)
        )
        await db.commit()

    return {"status": "ok", "family_id": target_family_id}


async def delete_pet_from_family(owner_id, pet_id):
    """Удаляет карточку и связанные данные только по подтверждению владельца."""
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT family_id, role FROM family_members WHERE user_id = ?",
            (owner_id,)
        )
        actor = await cursor.fetchone()
        if not actor or actor[1] != "owner":
            await db.rollback()
            return {"status": "forbidden"}
        family_id = actor[0]
        cursor = await db.execute(
            "SELECT id FROM pets WHERE id = ? AND family_id = ?",
            (pet_id, family_id)
        )
        if not await cursor.fetchone():
            await db.rollback()
            return {"status": "pet_not_found"}
        cursor = await db.execute(
            "SELECT id FROM reminders WHERE pet_id = ? AND family_id = ?",
            (pet_id, family_id)
        )
        reminder_ids = [row[0] for row in await cursor.fetchall()]
        for reminder_id in reminder_ids:
            await db.execute("DELETE FROM reminder_deliveries WHERE reminder_id = ?", (reminder_id,))
        for table in (
            "diary_entries", "weight_history", "reminders",
            "care_logs", "task_assignments", "activity_logs",
            "daily_tasks", "pet_progress"
        ):
            await db.execute(f"DELETE FROM {table} WHERE pet_id = ?", (pet_id,))
        await db.execute("DELETE FROM achievements WHERE pet_id = ?", (pet_id,))
        await db.execute("DELETE FROM pets WHERE id = ? AND family_id = ?", (pet_id, family_id))
        await db.commit()
    return {"status": "ok"}


async def join_family(user_id, invite_code):
    code = (invite_code or "").strip().upper()
    if len(code) != 8:
        return {"status": "invalid"}
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")
        cursor = await db.execute(
            "SELECT id FROM families WHERE invite_code = ?", (code,)
        )
        family = await cursor.fetchone()
        if not family:
            await db.rollback()
            return {"status": "not_found"}
        family_id = family[0]
        cursor = await db.execute(
            "SELECT family_id, role FROM family_members WHERE user_id = ?", (user_id,)
        )
        existing = await cursor.fetchone()
        if existing:
            if existing[0] == family_id:
                await db.rollback()
                return {"status": "already_member"}
            # Личная семья может переехать целиком вместе со всеми питомцами и их историей.
            cursor = await db.execute(
                "SELECT COUNT(*) FROM family_members WHERE family_id = ?", (existing[0],)
            )
            member_count = (await cursor.fetchone())[0]
            cursor = await db.execute(
                "SELECT owner_id FROM families WHERE id = ?", (existing[0],)
            )
            old_owner = await cursor.fetchone()
            if member_count != 1 or not old_owner or old_owner[0] != user_id or existing[1] != "owner":
                await db.rollback()
                return {"status": "in_other_family"}
            for table in (
                "diary_entries", "weight_history", "reminders",
                "care_logs", "task_assignments", "activity_logs"
            ):
                await db.execute(
                    f"UPDATE {table} SET family_id = ? WHERE family_id = ?",
                    (family_id, existing[0])
                )
            await db.execute(
                "UPDATE pets SET family_id = ? WHERE family_id = ?",
                (family_id, existing[0])
            )
            await db.execute("DELETE FROM family_members WHERE user_id = ?", (user_id,))
            await db.execute("DELETE FROM families WHERE id = ?", (existing[0],))
        await db.execute(
            "INSERT INTO family_members (family_id, user_id, role) VALUES (?, ?, 'member')",
            (family_id, user_id)
        )
        await db.commit()
    return {"status": "ok", "family_id": family_id}


async def leave_or_remove_member(actor_id, member_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute(
            "SELECT family_id, role FROM family_members WHERE user_id = ?", (actor_id,)
        )
        actor = await cursor.fetchone()
        if not actor or actor[1] != "owner":
            return {"status": "forbidden"}
        cursor = await db.execute(
            "SELECT role FROM family_members WHERE family_id = ? AND user_id = ?",
            (actor[0], member_id)
        )
        target = await cursor.fetchone()
        if not target:
            return {"status": "missing"}
        if target[0] == "owner":
            return {"status": "owner"}
        await db.execute(
            "DELETE FROM family_members WHERE family_id = ? AND user_id = ?",
            (actor[0], member_id)
        )
        await db.commit()
    return {"status": "ok"}


async def _family_pet(db, user_id, pet_id):
    cursor = await db.execute(
        "SELECT family_id FROM family_members WHERE user_id = ?", (user_id,)
    )
    row = await cursor.fetchone()
    if not row:
        return None
    cursor = await db.execute(
        "SELECT id FROM pets WHERE id = ? AND family_id = ?", (pet_id, row[0])
    )
    return row[0] if await cursor.fetchone() else None


async def add_diary_entry(user_id, pet_id, text, entry_type="Заметка"):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return False
        cursor = await db.execute(
            "INSERT INTO diary_entries (family_id, pet_id, user_id, entry_type, text) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, entry_type, text.strip())
        )
        await db.execute(
            "INSERT INTO activity_logs (family_id, pet_id, user_id, action, details) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, "Добавлена запись в дневник", text.strip()[:300])
        )
        await db.commit()
        return cursor.lastrowid


async def get_diary_entries(user_id, pet_id, limit=20):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return []
        cursor = await db.execute("""
            SELECT d.entry_type, d.text, d.created_at, d.user_id
            FROM diary_entries d
            WHERE d.family_id = ? AND d.pet_id = ?
            ORDER BY d.id DESC LIMIT ?
        """, (family_id, pet_id, limit))
        return await cursor.fetchall()


async def add_weight_record(user_id, pet_id, weight, recorded_on=None):
    recorded_on = recorded_on or local_today().isoformat()
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return False
        await db.execute(
            "INSERT INTO weight_history (family_id, pet_id, user_id, weight, recorded_on) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, weight, recorded_on)
        )
        await db.execute(
            "UPDATE pets SET weight = ? WHERE id = ? AND family_id = ?",
            (weight, pet_id, family_id)
        )
        await db.execute(
            "INSERT INTO activity_logs (family_id, pet_id, user_id, action, details) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, "Записан вес", f"{weight} кг · {recorded_on}")
        )
        await db.commit()
        return True


async def get_weight_history(user_id, pet_id, limit=20):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return []
        cursor = await db.execute("""
            SELECT weight, recorded_on, user_id FROM weight_history
            WHERE family_id = ? AND pet_id = ?
            ORDER BY recorded_on DESC, id DESC LIMIT ?
        """, (family_id, pet_id, limit))
        return await cursor.fetchall()


async def add_reminder(user_id, pet_id, title, remind_on, remind_time="09:00", notes=None):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return False
        cursor = await db.execute(
            "INSERT INTO reminders (family_id, pet_id, user_id, title, remind_on, remind_time, notes) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, title.strip(), remind_on, remind_time, notes)
        )
        await db.execute(
            "INSERT INTO activity_logs (family_id, pet_id, user_id, action, details) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, "Добавлено напоминание", f"{title.strip()} · {remind_on} {remind_time}")
        )
        await db.commit()
        return cursor.lastrowid


async def get_reminders(user_id, include_completed=False):
    family_id = await get_or_create_family(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        query = """
            SELECT r.id, p.name, r.title, r.remind_on, r.remind_time, r.notes, r.completed
            FROM reminders r JOIN pets p ON p.id = r.pet_id
            WHERE r.family_id = ?
        """
        if not include_completed:
            query += " AND r.completed = 0"
        query += " ORDER BY r.remind_on, r.remind_time, r.id LIMIT 50"
        cursor = await db.execute(query, (family_id,))
        return await cursor.fetchall()


async def complete_reminder(user_id, reminder_id):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await get_family_id(user_id)
        if family_id is None:
            return False
        cursor = await db.execute(
            "UPDATE reminders SET completed = 1 WHERE id = ? AND family_id = ? AND completed = 0",
            (reminder_id, family_id)
        )
        await db.commit()
        return cursor.rowcount == 1


async def add_care_log(user_id, pet_id, care_type, notes=None):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return False
        await db.execute(
            "INSERT INTO care_logs (family_id, pet_id, user_id, care_type, notes) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, care_type, notes)
        )
        await db.execute(
            "INSERT INTO activity_logs (family_id, pet_id, user_id, action, details) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, care_type, notes or "Отметка ухода")
        )
        await db.commit()
        return True


async def assign_task(user_id, pet_id, assigned_user_id, title, due_on=None):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await _family_pet(db, user_id, pet_id)
        if family_id is None:
            return False
        cursor = await db.execute(
            "SELECT 1 FROM family_members WHERE family_id = ? AND user_id = ?",
            (family_id, assigned_user_id)
        )
        if not await cursor.fetchone():
            return False
        await db.execute(
            "INSERT INTO task_assignments (family_id, pet_id, assigned_user_id, assigned_by, title, due_on) VALUES (?, ?, ?, ?, ?, ?)",
            (family_id, pet_id, assigned_user_id, user_id, title.strip(), due_on)
        )
        await db.execute(
            "INSERT INTO activity_logs (family_id, pet_id, user_id, action, details) VALUES (?, ?, ?, ?, ?)",
            (family_id, pet_id, user_id, "Назначена задача", f"{title.strip()} · участник {assigned_user_id}")
        )
        await db.commit()
        return True


async def get_activity_log(user_id, limit=30):
    family_id = await get_or_create_family(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT user_id, action, details, created_at
            FROM activity_logs WHERE family_id = ?
            ORDER BY id DESC LIMIT ?
        """, (family_id, limit))
        return await cursor.fetchall()


async def get_due_reminders(now_date, now_time):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT r.id, r.family_id, p.name, r.title,
                   r.remind_on, r.remind_time, r.notes
            FROM reminders r JOIN pets p ON p.id = r.pet_id
            WHERE (
                r.remind_on < ?
                OR (r.remind_on = ? AND r.remind_time <= ?)
            )
              AND r.completed = 0
              AND r.notified_at IS NULL
            ORDER BY r.remind_on, r.remind_time, r.id
        """, (now_date, now_date, now_time))
        return await cursor.fetchall()


async def get_pending_reminder_chats(reminder_id, family_id):
    """Получает только участников, которым это напоминание ещё не доставлено."""
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT u.user_id, u.chat_id
            FROM family_members m
            JOIN bot_users u ON u.user_id = m.user_id AND u.is_active = 1
            LEFT JOIN reminder_deliveries rd
                ON rd.reminder_id = ? AND rd.user_id = m.user_id
            WHERE m.family_id = ? AND rd.user_id IS NULL
        """, (reminder_id, family_id))
        return await cursor.fetchall()


async def mark_reminder_recipient_sent(reminder_id, user_id):
    """Фиксирует успешную доставку конкретному участнику."""
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT OR IGNORE INTO reminder_deliveries (reminder_id, user_id)
            VALUES (?, ?)
        """, (reminder_id, user_id))
        await db.commit()


async def mark_reminder_notified(reminder_id):
    """Закрывает рассылку только после успешной доставки всем активным участникам."""
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            UPDATE reminders
            SET notified_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND notified_at IS NULL
              AND NOT EXISTS (
                  SELECT 1
                  FROM family_members m
                  JOIN bot_users u ON u.user_id = m.user_id AND u.is_active = 1
                  LEFT JOIN reminder_deliveries rd
                    ON rd.reminder_id = reminders.id AND rd.user_id = m.user_id
                  WHERE m.family_id = reminders.family_id AND rd.user_id IS NULL
              )
        """, (reminder_id,))
        await db.commit()


async def get_family_assignments(user_id, include_completed=False):
    family_id = await get_or_create_family(user_id)
    async with aiosqlite.connect(DB_NAME) as db:
        query = """
            SELECT a.id, p.name, a.title, a.assigned_user_id,
                   a.assigned_by, a.due_on, a.completed
            FROM task_assignments a JOIN pets p ON p.id = a.pet_id
            WHERE a.family_id = ?
        """
        if not include_completed:
            query += " AND a.completed = 0"
        query += " ORDER BY a.completed, a.due_on, a.id"
        cursor = await db.execute(query, (family_id,))
        return await cursor.fetchall()


async def complete_family_assignment(user_id, assignment_id):
    async with aiosqlite.connect(DB_NAME) as db:
        family_id = await get_family_id(user_id)
        if family_id is None:
            return False
        cursor = await db.execute("""
            UPDATE task_assignments SET completed = 1
            WHERE id = ? AND family_id = ? AND completed = 0
        """, (assignment_id, family_id))
        if cursor.rowcount:
            await db.execute("""
                INSERT INTO activity_logs (family_id, user_id, action, details)
                VALUES (?, ?, 'Выполнено поручение', ?)
            """, (family_id, user_id, f"Поручение №{assignment_id}"))
        await db.commit()
        return cursor.rowcount == 1
