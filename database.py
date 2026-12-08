import aiosqlite
import random
from datetime import date, timedelta

DB_NAME = "laporia.db"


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

        # Миграция: добавляем сложность и редкость заданий.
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

        await db.execute("""
            CREATE TABLE IF NOT EXISTS weekly_rewards (
                user_id INTEGER NOT NULL,
                week_start TEXT NOT NULL,
                claimed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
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


# Формат задания:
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


COMMON_TASKS = [
    (
        "photo", "Сделать памятное фото",
        "Сохраните сегодняшний момент в истории питомца.",
        5, "Лёгкое", "Обычное"
    ),
    (
        "bond", "Провести время вместе",
        "Выделите несколько минут на спокойное общение.",
        15, "Обычное", "Обычное"
    ),
    (
        "weigh_note", "Обновить заметки о питомце",
        "Запишите наблюдение о привычках или активности.",
        10, "Лёгкое", "Обычное"
    ),
]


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
    today = date.today().isoformat()

    async with aiosqlite.connect(DB_NAME) as db:
        for pet in pets:
            pet_id, name, animal_type = pet[0], pet[1], pet[2]

            pool = TASKS.get(animal_type, TASKS["Кошка"])

            easy = [task for task in pool if task[4] == "Лёгкое"]
            normal = [task for task in pool if task[4] == "Обычное"]
            medium = [task for task in pool if task[4] == "Среднее"]
            hard = [task for task in pool if task[4] == "Сложное"]

            selected = []

            # Первое задание: лёгкое.
            if easy:
                selected.append(random.choice(easy))

            # Второе задание: обычное.
            if normal:
                selected.append(random.choice(normal))

            # Третье задание: среднее или сложное.
            challenging = medium + hard

            if challenging:
                selected.append(random.choice(challenging))

            # Редкое задание появляется с вероятностью 15%.
            rare_pool = RARE_TASKS.get(animal_type, [])

            if rare_pool and random.random() < 0.15:
                selected[-1] = random.choice(rare_pool)

            # Добавляем общие задания, если в наборе меньше трёх.
            while len(selected) < 3:
                selected.append(random.choice(COMMON_TASKS))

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
        """, (user_id, date.today().isoformat()))

        return await cursor.fetchall()


async def complete_task(user_id, task_id):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("BEGIN IMMEDIATE")

        cursor = await db.execute("""
            SELECT id, pet_id, xp, completed
            FROM daily_tasks
            WHERE id = ? AND user_id = ? AND task_date = ?
        """, (task_id, user_id, date.today().isoformat()))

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

    current = date.today()

    if current not in dates:
        current -= timedelta(days=1)

    streak = 0

    while current in dates:
        streak += 1
        current -= timedelta(days=1)

    return streak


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


async def get_weekly_challenge(user_id):
    today = date.today()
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
