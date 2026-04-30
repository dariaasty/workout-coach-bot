from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class ExerciseSet:
    weight_kg: float
    reps: int


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                create table if not exists users (
                    telegram_user_id integer primary key,
                    first_seen_at text not null
                );

                create table if not exists workouts (
                    id integer primary key autoincrement,
                    telegram_user_id integer not null,
                    workout_date text not null,
                    title text,
                    note text,
                    status text not null default 'draft',
                    created_at text not null,
                    updated_at text not null
                );

                create table if not exists workout_blocks (
                    id integer primary key autoincrement,
                    workout_id integer not null,
                    block_type text not null,
                    sort_order integer not null
                );

                create table if not exists exercise_entries (
                    id integer primary key autoincrement,
                    workout_id integer not null,
                    block_id integer not null,
                    exercise_name text not null,
                    category text not null,
                    note text,
                    created_at text not null
                );

                create table if not exists exercise_sets (
                    id integer primary key autoincrement,
                    entry_id integer not null,
                    weight_kg real not null,
                    reps integer not null,
                    side_label text,
                    note text,
                    sort_order integer not null
                );

                create table if not exists cardio_entries (
                    id integer primary key autoincrement,
                    workout_id integer not null,
                    block_id integer not null,
                    machine text not null,
                    duration_min integer,
                    speed_kph real,
                    incline_pct real,
                    note text,
                    created_at text not null
                );

                create table if not exists custom_exercises (
                    id integer primary key autoincrement,
                    telegram_user_id integer,
                    category text not null,
                    name text not null,
                    created_at text not null
                );
                """
            )
            workout_columns = {
                row["name"]
                for row in conn.execute("pragma table_info(workouts)").fetchall()
            }
            if "note" not in workout_columns:
                conn.execute("alter table workouts add column note text")
            set_columns = {
                row["name"]
                for row in conn.execute("pragma table_info(exercise_sets)").fetchall()
            }
            if "side_label" not in set_columns:
                conn.execute("alter table exercise_sets add column side_label text")
            if "note" not in set_columns:
                conn.execute("alter table exercise_sets add column note text")

    def ensure_user(self, telegram_user_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                insert or ignore into users (telegram_user_id, first_seen_at)
                values (?, ?)
                """,
                (telegram_user_id, datetime.utcnow().isoformat()),
            )

    def create_workout(self, telegram_user_id: int, workout_date: str) -> int:
        now = datetime.utcnow().isoformat()
        with self.connect() as conn:
            cursor = conn.execute(
                """
                insert into workouts (
                    telegram_user_id, workout_date, title, status, created_at, updated_at
                ) values (?, ?, ?, 'draft', ?, ?)
                """,
                (telegram_user_id, workout_date, f"Тренировка {workout_date}", now, now),
            )
            return int(cursor.lastrowid)

    def get_workout(self, workout_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("select * from workouts where id = ?", (workout_id,)).fetchone()

    def list_latest_workouts(self, telegram_user_id: int, limit: int = 5) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                """
                select * from workouts
                where telegram_user_id = ?
                order by workout_date desc, id desc
                limit ?
                """,
                (telegram_user_id, limit),
            ).fetchall()

    def complete_workout(self, workout_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "update workouts set status = 'completed', updated_at = ? where id = ?",
                (datetime.utcnow().isoformat(), workout_id),
            )

    def set_workout_note(self, workout_id: int, note: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "update workouts set note = ?, updated_at = ? where id = ?",
                (note.strip(), datetime.utcnow().isoformat(), workout_id),
            )

    def delete_workout(self, workout_id: int) -> None:
        with self.connect() as conn:
            entry_ids = [
                int(row["id"])
                for row in conn.execute(
                    "select id from exercise_entries where workout_id = ?",
                    (workout_id,),
                ).fetchall()
            ]
            if entry_ids:
                placeholders = ", ".join("?" for _ in entry_ids)
                conn.execute(
                    f"delete from exercise_sets where entry_id in ({placeholders})",
                    entry_ids,
                )
            conn.execute("delete from exercise_entries where workout_id = ?", (workout_id,))
            conn.execute("delete from cardio_entries where workout_id = ?", (workout_id,))
            conn.execute("delete from workout_blocks where workout_id = ?", (workout_id,))
            conn.execute("delete from workouts where id = ?", (workout_id,))

    def add_block(self, workout_id: int, block_type: str) -> int:
        with self.connect() as conn:
            current_order = conn.execute(
                "select coalesce(max(sort_order), 0) + 1 from workout_blocks where workout_id = ?",
                (workout_id,),
            ).fetchone()[0]
            cursor = conn.execute(
                """
                insert into workout_blocks (workout_id, block_type, sort_order)
                values (?, ?, ?)
                """,
                (workout_id, block_type, current_order),
            )
            return int(cursor.lastrowid)

    def find_or_create_block(self, workout_id: int, block_type: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                """
                select id from workout_blocks
                where workout_id = ? and block_type = ?
                order by sort_order asc
                limit 1
                """,
                (workout_id, block_type),
            ).fetchone()
            if row:
                return int(row["id"])
        return self.add_block(workout_id, block_type)

    def add_exercise_entry(self, workout_id: int, block_type: str, exercise_name: str) -> int:
        block_id = self.find_or_create_block(workout_id, block_type)
        with self.connect() as conn:
            cursor = conn.execute(
                """
                insert into exercise_entries (
                    workout_id, block_id, exercise_name, category, created_at
                ) values (?, ?, ?, ?, ?)
                """,
                (
                    workout_id,
                    block_id,
                    exercise_name,
                    block_type,
                    datetime.utcnow().isoformat(),
                ),
            )
            return int(cursor.lastrowid)

    def find_or_create_exercise_entry(self, workout_id: int, block_type: str, exercise_name: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                """
                select ee.id
                from exercise_entries ee
                join workout_blocks wb on wb.id = ee.block_id
                where ee.workout_id = ?
                  and wb.block_type = ?
                  and ee.exercise_name = ?
                order by ee.id desc
                limit 1
                """,
                (workout_id, block_type, exercise_name),
            ).fetchone()
            if row:
                return int(row["id"])
        return self.add_exercise_entry(workout_id, block_type, exercise_name)

    def get_entry(self, entry_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                "select * from exercise_entries where id = ?",
                (entry_id,),
            ).fetchone()

    def set_entry_note(self, entry_id: int, note: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "update exercise_entries set note = ? where id = ?",
                (note.strip(), entry_id),
            )

    def add_set(self, entry_id: int, weight_kg: float, reps: int, side_label: str | None = None) -> int:
        with self.connect() as conn:
            next_order = conn.execute(
                "select coalesce(max(sort_order), 0) + 1 from exercise_sets where entry_id = ?",
                (entry_id,),
            ).fetchone()[0]
            cursor = conn.execute(
                """
                insert into exercise_sets (entry_id, weight_kg, reps, side_label, sort_order)
                values (?, ?, ?, ?, ?)
                """,
                (entry_id, weight_kg, reps, side_label, next_order),
            )
            return int(cursor.lastrowid)

    def get_entry_sets(self, entry_id: int) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                """
                select * from exercise_sets
                where entry_id = ?
                order by sort_order asc
                """,
                (entry_id,),
            ).fetchall()

    def get_last_set_for_entry(self, entry_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                """
                select * from exercise_sets
                where entry_id = ?
                order by sort_order desc, id desc
                limit 1
                """,
                (entry_id,),
            ).fetchone()

    def set_set_note(self, set_id: int, note: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "update exercise_sets set note = ? where id = ?",
                (note.strip(), set_id),
            )

    def add_cardio_entry(
        self,
        workout_id: int,
        machine: str,
        duration_min: int | None,
        speed_kph: float | None,
        incline_pct: float | None,
        note: str | None,
    ) -> int:
        block_id = self.find_or_create_block(workout_id, "cardio")
        with self.connect() as conn:
            cursor = conn.execute(
                """
                insert into cardio_entries (
                    workout_id, block_id, machine, duration_min, speed_kph, incline_pct, note, created_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workout_id,
                    block_id,
                    machine,
                    duration_min,
                    speed_kph,
                    incline_pct,
                    note,
                    datetime.utcnow().isoformat(),
                ),
            )
            return int(cursor.lastrowid)

    def set_cardio_note(self, cardio_entry_id: int, note: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "update cardio_entries set note = ? where id = ?",
                (note.strip(), cardio_entry_id),
            )

    def get_cardio_entry(self, cardio_entry_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                "select * from cardio_entries where id = ?",
                (cardio_entry_id,),
            ).fetchone()

    def add_custom_exercise(self, telegram_user_id: int | None, category: str, name: str) -> int:
        with self.connect() as conn:
            existing = conn.execute(
                """
                select id from custom_exercises
                where coalesce(telegram_user_id, 0) = coalesce(?, 0)
                  and category = ?
                  and lower(name) = lower(?)
                limit 1
                """,
                (telegram_user_id, category, name.strip()),
            ).fetchone()
            if existing:
                return int(existing["id"])
            cursor = conn.execute(
                """
                insert into custom_exercises (telegram_user_id, category, name, created_at)
                values (?, ?, ?, ?)
                """,
                (telegram_user_id, category, name.strip(), datetime.utcnow().isoformat()),
            )
            return int(cursor.lastrowid)

    def list_custom_exercises(self, telegram_user_id: int | None, category: str | None = None) -> list[sqlite3.Row]:
        with self.connect() as conn:
            if category:
                return conn.execute(
                    """
                    select * from custom_exercises
                    where coalesce(telegram_user_id, 0) = coalesce(?, 0)
                      and category = ?
                    order by lower(name) asc
                    """,
                    (telegram_user_id, category),
                ).fetchall()
            return conn.execute(
                """
                select * from custom_exercises
                where coalesce(telegram_user_id, 0) = coalesce(?, 0)
                order by category asc, lower(name) asc
                """,
                (telegram_user_id,),
            ).fetchall()

    def get_workout_snapshot(self, workout_id: int) -> dict:
        with self.connect() as conn:
            workout = conn.execute("select * from workouts where id = ?", (workout_id,)).fetchone()
            blocks = conn.execute(
                """
                select * from workout_blocks
                where workout_id = ?
                order by sort_order asc, id asc
                """,
                (workout_id,),
            ).fetchall()
            entries = conn.execute(
                """
                select ee.*, wb.block_type
                from exercise_entries ee
                join workout_blocks wb on wb.id = ee.block_id
                where ee.workout_id = ?
                order by ee.id asc
                """,
                (workout_id,),
            ).fetchall()
            cardio_entries = conn.execute(
                """
                select ce.*, wb.block_type
                from cardio_entries ce
                join workout_blocks wb on wb.id = ce.block_id
                where ce.workout_id = ?
                order by ce.id asc
                """,
                (workout_id,),
            ).fetchall()
            sets_by_entry: dict[int, list[sqlite3.Row]] = {}
            for entry in entries:
                sets_by_entry[int(entry["id"])] = conn.execute(
                    """
                    select * from exercise_sets
                    where entry_id = ?
                    order by sort_order asc
                    """,
                    (entry["id"],),
                ).fetchall()
            return {
                "workout": workout,
                "blocks": blocks,
                "entries": entries,
                "cardio_entries": cardio_entries,
                "sets_by_entry": sets_by_entry,
            }

    def get_previous_exercise_best(
        self,
        telegram_user_id: int,
        exercise_name: str,
        before_workout_id: int,
    ) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                """
                select es.weight_kg, es.reps, w.workout_date
                from exercise_sets es
                join exercise_entries ee on ee.id = es.entry_id
                join workouts w on w.id = ee.workout_id
                where w.telegram_user_id = ?
                  and ee.exercise_name = ?
                  and w.id <> ?
                  and w.status = 'completed'
                order by w.workout_date desc, es.weight_kg desc, es.reps desc
                limit 1
                """,
                (telegram_user_id, exercise_name, before_workout_id),
            ).fetchone()
