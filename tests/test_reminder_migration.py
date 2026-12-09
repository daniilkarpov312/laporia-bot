import os
import tempfile
import unittest

import aiosqlite

import database


class ReminderMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        handle, self.db_path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(handle)
        self.original_db_name = database.DB_NAME
        database.DB_NAME = self.db_path
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript("""
                CREATE TABLE pets (
                    id INTEGER PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    animal_type TEXT NOT NULL
                );
                CREATE TABLE reminders (
                    id INTEGER PRIMARY KEY,
                    family_id INTEGER NOT NULL,
                    pet_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    remind_on TEXT NOT NULL,
                    notes TEXT,
                    completed INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE bot_users (
                    user_id INTEGER PRIMARY KEY,
                    chat_id INTEGER NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1
                );
                INSERT INTO pets VALUES (7, 42, 'Джуди', 'cat');
                INSERT INTO reminders VALUES (3, 1, 7, 42, 'Покормить', '2026-12-08', NULL, 0);
                INSERT INTO bot_users VALUES (42, 42, 1);
            """)
            await db.commit()

    async def asyncTearDown(self):
        database.DB_NAME = self.original_db_name
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    async def test_old_reminders_receive_default_time_and_keep_data(self):
        await database.init_db()
        async with aiosqlite.connect(self.db_path) as db:
            row = await (await db.execute(
                "SELECT title, remind_on, remind_time FROM reminders WHERE id = 3"
            )).fetchone()
            self.assertEqual(row, ("Покормить", "2026-12-08", "09:00"))

            columns = {
                item[1] for item in await (
                    await db.execute("PRAGMA table_info(bot_users)")
                ).fetchall()
            }
            self.assertTrue({"first_name", "last_name", "username"}.issubset(columns))

    async def test_due_reminders_compare_date_and_time(self):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("ALTER TABLE reminders ADD COLUMN remind_time TEXT NOT NULL DEFAULT '09:00'")
            await db.execute("ALTER TABLE reminders ADD COLUMN notified_at TEXT")
            await db.execute("UPDATE reminders SET remind_time = '09:30' WHERE id = 3")
            await db.commit()

        due_before = await database.get_due_reminders("2026-12-08", "09:29")
        due_at = await database.get_due_reminders("2026-12-08", "09:30")
        due_next_day = await database.get_due_reminders("2026-12-09", "08:00")
        self.assertEqual(due_before, [])
        self.assertEqual(len(due_at), 1)
        self.assertEqual(len(due_next_day), 1)


if __name__ == "__main__":
    unittest.main()
