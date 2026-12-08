
import aiosqlite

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

        # Проверяем и обновляем старую базу данных
        cursor = await db.execute("PRAGMA table_info(pets)")
        columns = [row[1] for row in await cursor.fetchall()]

        if "approximate_age" not in columns:
            await db.execute(
                "ALTER TABLE pets ADD COLUMN approximate_age TEXT"
            )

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
                user_id,
                name,
                animal_type,
                birth_date,
                approximate_age,
                gender,
                breed,
                weight
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            name,
            animal_type,
            birth_date,
            approximate_age,
            gender,
            breed,
            weight
        ))

        await db.commit()
        return cursor.lastrowid


async def get_pets(user_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT
                id,
                name,
                animal_type,
                birth_date,
                approximate_age,
                gender,
                breed,
                weight
            FROM pets
            WHERE user_id = ?
            ORDER BY id DESC
        """, (user_id,))

        return await cursor.fetchall()


async def get_pet(user_id, pet_id):
    async with aiosqlite.connect(DB_NAME) as db:
        cursor = await db.execute("""
            SELECT
                id,
                name,
                animal_type,
                birth_date,
                approximate_age,
                gender,
                breed,
                weight
            FROM pets
            WHERE user_id = ? AND id = ?
        """, (user_id, pet_id))

        return await cursor.fetchone()
