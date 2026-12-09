import os
import tempfile
import unittest

import aiosqlite

import database


class PetTransferTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(handle)
        self.original_db_name = database.DB_NAME
        database.DB_NAME = self.db_path

        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript("""
                CREATE TABLE family_members (
                    family_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL
                );
                CREATE TABLE pets (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    family_id INTEGER NOT NULL
                );
                CREATE TABLE families (
                    id INTEGER PRIMARY KEY,
                    invite_code TEXT UNIQUE NOT NULL
                );
                CREATE TABLE diary_entries (id INTEGER, family_id INTEGER, pet_id INTEGER);
                CREATE TABLE weight_history (id INTEGER, family_id INTEGER, pet_id INTEGER);
                CREATE TABLE reminders (id INTEGER, family_id INTEGER, pet_id INTEGER);
                CREATE TABLE care_logs (id INTEGER, family_id INTEGER, pet_id INTEGER);
                CREATE TABLE task_assignments (id INTEGER, family_id INTEGER, pet_id INTEGER);
                CREATE TABLE activity_logs (id INTEGER, family_id INTEGER, pet_id INTEGER);
                INSERT INTO family_members VALUES (1, 10, 'owner');
                INSERT INTO families VALUES (1, 'FAMILY02');
                INSERT INTO families VALUES (2, 'FAMILY01');
                INSERT INTO pets VALUES (99, 10, 1);
                INSERT INTO diary_entries VALUES (1, 1, 99);
                INSERT INTO weight_history VALUES (2, 1, 99);
                INSERT INTO reminders VALUES (3, 1, 99);
                INSERT INTO care_logs VALUES (4, 1, 99);
                INSERT INTO task_assignments VALUES (5, 1, 99);
                INSERT INTO activity_logs VALUES (6, 1, 99);
            """)
            await db.commit()

    async def asyncTearDown(self):
        database.DB_NAME = self.original_db_name
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    async def test_owner_transfer_moves_pet_and_all_related_family_rows(self):
        result = await database.transfer_pet_to_family(10, 99, "FAMILY01")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["family_id"], 2)

        async with aiosqlite.connect(self.db_path) as db:
            pet = await (await db.execute(
                "SELECT family_id FROM pets WHERE id = 99"
            )).fetchone()
            self.assertEqual(pet[0], 2)
            for table in (
                "diary_entries", "weight_history", "reminders",
                "care_logs", "task_assignments", "activity_logs"
            ):
                row = await (await db.execute(
                    f"SELECT family_id, pet_id FROM {table} WHERE pet_id = 99"
                )).fetchone()
                self.assertEqual(row, (2, 99), table)

    async def test_non_owner_cannot_transfer_pet(self):
        result = await database.transfer_pet_to_family(11, 99, "FAMILY01")
        self.assertEqual(result["status"], "forbidden")
        async with aiosqlite.connect(self.db_path) as db:
            pet = await (await db.execute(
                "SELECT family_id FROM pets WHERE id = 99"
            )).fetchone()
            self.assertEqual(pet[0], 1)



class DatabaseMigrationAndReminderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(handle)
        self.original_db_name = database.DB_NAME
        database.DB_NAME = self.db_path

    async def asyncTearDown(self):
        database.DB_NAME = self.original_db_name
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    async def test_legacy_reminders_and_users_are_migrated(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript("""
                CREATE TABLE pets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    animal_type TEXT NOT NULL,
                    birth_date TEXT,
                    gender TEXT,
                    breed TEXT,
                    weight REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    family_id INTEGER NOT NULL,
                    pet_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    remind_on TEXT NOT NULL,
                    notes TEXT,
                    completed INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE bot_users (
                    user_id INTEGER PRIMARY KEY,
                    chat_id INTEGER NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO pets (id, user_id, name, animal_type)
                VALUES (1, 10, 'Джуди', 'Кошка');
                INSERT INTO reminders
                    (id, family_id, pet_id, user_id, title, remind_on)
                VALUES (1, 1, 1, 10, 'Покормить', '2026-12-08');
                INSERT INTO bot_users (user_id, chat_id) VALUES (10, 10);
            """)
            await db.commit()

        await database.init_db()

        async with aiosqlite.connect(self.db_path) as db:
            reminder_cols = {
                row[1] for row in await (await db.execute(
                    "PRAGMA table_info(reminders)"
                )).fetchall()
            }
            user_cols = {
                row[1] for row in await (await db.execute(
                    "PRAGMA table_info(bot_users)"
                )).fetchall()
            }
            row = await (await db.execute(
                "SELECT remind_time, notified_at FROM reminders WHERE id = 1"
            )).fetchone()
            self.assertIn("remind_time", reminder_cols)
            self.assertIn("notified_at", reminder_cols)
            self.assertEqual(row[0], "09:00")
            self.assertIn("first_name", user_cols)
            self.assertIn("last_name", user_cols)
            self.assertIn("username", user_cols)

    async def test_reminder_due_filter_respects_date_and_time(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript("""
                CREATE TABLE pets (id INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE reminders (
                    id INTEGER PRIMARY KEY,
                    family_id INTEGER,
                    pet_id INTEGER,
                    title TEXT,
                    remind_on TEXT,
                    remind_time TEXT,
                    notes TEXT,
                    completed INTEGER DEFAULT 0,
                    notified_at TEXT
                );
                INSERT INTO pets VALUES (1, 'Джуди');
                INSERT INTO reminders VALUES
                    (1, 1, 1, 'Утреннее', '2026-12-09', '08:59', NULL, 0, NULL),
                    (2, 1, 1, 'Позже', '2026-12-09', '09:01', NULL, 0, NULL),
                    (3, 1, 1, 'Вчера', '2026-12-08', '23:59', NULL, 0, NULL),
                    (4, 1, 1, 'Уже выполнено', '2026-12-09', '08:00', NULL, 1, NULL),
                    (5, 1, 1, 'Уже отправлено', '2026-12-09', '08:00', NULL, 0, 'sent');
            """)
            await db.commit()

        due = await database.get_due_reminders("2026-12-09", "09:00")
        self.assertEqual({row[0] for row in due}, {1, 3})


if __name__ == "__main__":
    unittest.main()
