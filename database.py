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

async def register_user(user_id, chat_id):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT INTO bot_users (user_id, chat_id, is_active)
            VALUES (?, ?, 1)
            ON CONFLICT(user_id) DO UPDATE SET
                chat_id = excluded.chat_id,
                is_active = 1
        """, (user_id, chat_id))
        await db.commit()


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
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            INSERT INTO pets (
                user_id, name, animal_type, birth_date,
                approximate_age, gender, breed, weight
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id, name, animal_type, birth_date,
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
        cursor = await db.execute(
            f"UPDATE pets SET {field} = ? WHERE user_id = ? AND id = ?",
            (value, user_id, pet_id)
        )
        await db.commit()
        return cursor.rowcount == 1


async def get_pets(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT id, name, animal_type, birth_date,
                   approximate_age, gender, breed, weight
            FROM pets
            WHERE user_id = ?
            ORDER BY id DESC
        """, (user_id,))

        return await cursor.fetchall()


async def get_pet(user_id, pet_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT id, name, animal_type, birth_date,
                   approximate_age, gender, breed, weight
            FROM pets
            WHERE user_id = ? AND id = ?
        """, (user_id, pet_id))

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
