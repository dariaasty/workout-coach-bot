from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from workout_bot.analysis import (
    build_next_workout_guidance,
    build_workout_summary,
    format_weight,
    format_workout_date,
)
from workout_bot.catalog import exercise_by_index, exercise_by_name
from workout_bot.config import load_settings
from workout_bot.db import Database
from workout_bot.keyboards import (
    block_title,
    cardio_duration_keyboard,
    cardio_incline_keyboard,
    cardio_machine_keyboard,
    cardio_speed_keyboard,
    confirm_delete_workout_keyboard,
    entry_keyboard,
    exercise_categories_keyboard,
    exercise_keyboard,
    main_menu_keyboard,
    reps_keyboard,
    weight_keyboard,
    workout_keyboard,
)


logging.basicConfig(level=logging.INFO)

settings = load_settings()
db = Database(settings.database_path)


def _now_local() -> datetime:
    return datetime.now(tz=ZoneInfo(settings.timezone))


def _format_workout_hint(workout_id: int, workout_date: str) -> str:
    return (
        f"Тренировка на {format_workout_date(workout_date)} создана.\n"
        "Теперь добавляй блоки: верх, низ, спина или кардио."
    )


def _build_weight_presets(entry: dict, base_presets: list[float]) -> list[float]:
    presets = sorted({float(value) for value in base_presets if float(value) > 0})
    if not presets:
        presets = [5.0, 10.0, 15.0]
    if entry["category"] == "lower":
        step = 5.0
    else:
        diffs = [round(curr - prev, 2) for prev, curr in zip(presets, presets[1:]) if curr > prev]
        step = min(diffs) if diffs else (2.5 if any(value % 1 for value in presets) else 5.0)
    start = presets[0]
    end = presets[-1] + (step * 4)
    generated = set(presets)
    current = start
    while current <= end + 1e-9:
        generated.add(round(current, 2))
        current += step
    return sorted(generated)


async def _ensure_allowed(update: Update) -> bool:
    user = update.effective_user
    if user is None:
        return False
    if settings.owner_id is not None and user.id != settings.owner_id:
        if update.effective_message:
            await update.effective_message.reply_text("Этот бот пока настроен только для одного пользователя.")
        return False
    db.ensure_user(user.id)
    return True


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    text = (
        "Я помогу вести тренировки кнопками.\n\n"
        "Можно собрать одну тренировку из нескольких блоков и добавить кардио отдельно."
    )
    await update.effective_message.reply_text(text, reply_markup=main_menu_keyboard())


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    await update.effective_message.reply_text("Главное меню", reply_markup=main_menu_keyboard())


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("manual_weight_entry_id", None)
    context.user_data.pop("manual_reps_entry_id", None)
    context.user_data.pop("manual_reps_weight", None)
    context.user_data.pop("note_entry_id", None)
    context.user_data.pop("pending_cardio_note", None)
    await update.effective_message.reply_text("Текущий ввод очищен.")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    query = update.callback_query
    await query.answer()
    data = query.data or ""

    if data == "menu:home":
        await query.edit_message_text("Главное меню", reply_markup=main_menu_keyboard())
        return

    if data == "menu:new":
        now = _now_local().date()
        workout_id = db.create_workout(update.effective_user.id, now.isoformat())
        await query.edit_message_text(
            _format_workout_hint(workout_id, now.isoformat()),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data == "menu:last":
        await _show_last_workout(query, update.effective_user.id)
        return

    if data == "menu:plan":
        await _show_last_plan(query, update.effective_user.id)
        return

    if data == "menu:exercises":
        await query.edit_message_text(
            "Выбери категорию для нового упражнения.",
            reply_markup=exercise_categories_keyboard("managecat"),
        )
        return

    if data.startswith("date:"):
        now = _now_local().date()
        workout_id = db.create_workout(update.effective_user.id, now.isoformat())
        await query.edit_message_text(
            _format_workout_hint(workout_id, now.isoformat()),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data.startswith("workout:"):
        workout_id = int(data.split(":")[1])
        workout = db.get_workout(workout_id)
        if workout is None:
            await query.edit_message_text("Тренировка не найдена.", reply_markup=main_menu_keyboard())
            return
        await query.edit_message_text(
            _format_workout_hint(workout_id, workout["workout_date"]),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data.startswith("block:"):
        _, workout_id_raw, block_type = data.split(":", 2)
        workout_id = int(workout_id_raw)
        if block_type == "cardio":
            await query.edit_message_text(
                "Выбери тип кардио",
                reply_markup=cardio_machine_keyboard(workout_id),
            )
            return
        db.find_or_create_block(workout_id, block_type)
        custom_items = [dict(row) for row in db.list_custom_exercises(update.effective_user.id, block_type)]
        await query.edit_message_text(
            f"Блок {block_title(block_type)}. Выбери упражнение.",
            reply_markup=exercise_keyboard(workout_id, block_type, custom_items=custom_items),
        )
        return

    if data.startswith("exercise:"):
        _, workout_id_raw, block_type, source, value_raw = data.split(":", 4)
        workout_id = int(workout_id_raw)
        if source == "seed":
            exercise = exercise_by_index(block_type, int(value_raw))
            if exercise is None:
                await query.edit_message_text("Упражнение не найдено.")
                return
            exercise_name = exercise["name"]
        else:
            custom_items = db.list_custom_exercises(update.effective_user.id, block_type)
            selected = next((row for row in custom_items if int(row["id"]) == int(value_raw)), None)
            if selected is None:
                await query.edit_message_text("Пользовательское упражнение не найдено.")
                return
            exercise_name = selected["name"]
        entry_id = db.add_exercise_entry(workout_id, block_type, exercise_name)
        await _show_entry(query, entry_id)
        return

    if data.startswith("newexercise:"):
        _, workout_id_raw, block_type = data.split(":", 2)
        context.user_data["new_exercise_workout_id"] = int(workout_id_raw)
        context.user_data["new_exercise_category"] = block_type
        await query.edit_message_text(
            f"Пришли название нового упражнения для категории {block_title(block_type)} одним сообщением."
        )
        return

    if data.startswith("managecat:"):
        _, block_type = data.split(":", 1)
        context.user_data["manage_exercise_category"] = block_type
        await query.edit_message_text(
            f"Пришли название нового упражнения для категории {block_title(block_type)} одним сообщением."
        )
        return

    if data.startswith("addset:"):
        entry_id = int(data.split(":")[1])
        entry = db.get_entry(entry_id)
        if entry is None:
            await query.edit_message_text("Упражнение не найдено.")
            return
        exercise = exercise_by_name(entry["exercise_name"]) or {"weight_presets": [5, 10, 15], "rep_presets": [8, 10, 12]}
        await query.edit_message_text(
            f"{entry['exercise_name']}\nВыбери вес:",
            reply_markup=weight_keyboard(entry_id, _build_weight_presets(entry, exercise["weight_presets"])),
        )
        return

    if data.startswith("weightmanual:"):
        entry_id = int(data.split(":")[1])
        context.user_data["manual_weight_entry_id"] = entry_id
        await query.edit_message_text("Пришли вес одним сообщением. Можно с дробной частью, например 7.5")
        return

    if data.startswith("weight:"):
        _, entry_id_raw, weight_raw = data.split(":", 2)
        entry_id = int(entry_id_raw)
        entry = db.get_entry(entry_id)
        if entry is None:
            await query.edit_message_text("Упражнение не найдено.")
            return
        exercise = exercise_by_name(entry["exercise_name"]) or {"rep_presets": [8, 10, 12]}
        await query.edit_message_text(
            f"{entry['exercise_name']}\nВес {weight_raw} кг. Теперь выбери повторы:",
            reply_markup=reps_keyboard(entry_id, float(weight_raw), exercise["rep_presets"]),
        )
        return

    if data.startswith("repsmanual:"):
        _, entry_id_raw, weight_raw = data.split(":", 2)
        context.user_data["manual_reps_entry_id"] = int(entry_id_raw)
        context.user_data["manual_reps_weight"] = float(weight_raw)
        await query.edit_message_text("Пришли количество повторов одним сообщением.")
        return

    if data.startswith("reps:"):
        _, entry_id_raw, weight_raw, reps_raw = data.split(":", 3)
        entry_id = int(entry_id_raw)
        db.add_set(entry_id=entry_id, weight_kg=float(weight_raw), reps=int(reps_raw))
        await _show_entry(query, entry_id, notice=f"Подход сохранен: {weight_raw} кг x {reps_raw}")
        return

    if data.startswith("deleteworkout:"):
        workout_id = int(data.split(":")[1])
        workout = db.get_workout(workout_id)
        if workout is None:
            await query.edit_message_text("Тренировка уже удалена.", reply_markup=main_menu_keyboard())
            return
        await query.edit_message_text(
            f"Удалить тренировку от {format_workout_date(workout['workout_date'])}?",
            reply_markup=confirm_delete_workout_keyboard(workout_id),
        )
        return

    if data.startswith("deleteconfirm:"):
        workout_id = int(data.split(":")[1])
        db.delete_workout(workout_id)
        await query.edit_message_text("Тренировка удалена.", reply_markup=main_menu_keyboard())
        return

    if data.startswith("note:"):
        entry_id = int(data.split(":")[1])
        context.user_data["note_entry_id"] = entry_id
        await query.edit_message_text("Пришли комментарий одним сообщением. Например: забивается поясница.")
        return

    if data.startswith("entryback:"):
        entry_id = int(data.split(":")[1])
        await _show_entry(query, entry_id)
        return

    if data.startswith("summary:"):
        workout_id = int(data.split(":")[1])
        snapshot = db.get_workout_snapshot(workout_id)
        await query.edit_message_text(
            build_workout_summary(snapshot),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data.startswith("finish:"):
        workout_id = int(data.split(":")[1])
        db.complete_workout(workout_id)
        snapshot = db.get_workout_snapshot(workout_id)
        text = build_workout_summary(snapshot) + "\n\n" + build_next_workout_guidance(
            snapshot,
            db=db,
            telegram_user_id=update.effective_user.id,
        )
        await query.edit_message_text(text, reply_markup=main_menu_keyboard())
        return

    if data.startswith("cardio:"):
        await _handle_cardio_callback(query, context, data)
        return


async def _handle_cardio_callback(query, context: ContextTypes.DEFAULT_TYPE, data: str) -> None:
    parts = data.split(":")
    workout_id = int(parts[1])
    action = parts[2]

    if action == "machine":
        machine = parts[3]
        await query.edit_message_text(
            f"{machine}: выбери время",
            reply_markup=cardio_duration_keyboard(workout_id, machine),
        )
        return

    if action == "duration":
        machine = parts[3]
        duration = int(parts[4])
        await query.edit_message_text(
            f"{machine}: {duration} мин. Теперь скорость.",
            reply_markup=cardio_speed_keyboard(workout_id, machine, duration),
        )
        return

    if action == "speed":
        machine = parts[3]
        duration = int(parts[4])
        speed = parts[5]
        await query.edit_message_text(
            f"{machine}: теперь наклон.",
            reply_markup=cardio_incline_keyboard(workout_id, machine, duration, speed),
        )
        return

    if action == "incline":
        machine = parts[3]
        duration = int(parts[4])
        speed_raw = parts[5]
        incline_raw = parts[6]
        speed = None if speed_raw == "skip" else float(speed_raw)
        incline = None if incline_raw == "skip" else float(incline_raw)
        cardio_id = db.add_cardio_entry(
            workout_id=workout_id,
            machine=machine,
            duration_min=duration,
            speed_kph=speed,
            incline_pct=incline,
            note=None,
        )
        context.user_data["pending_cardio_note"] = cardio_id
        await query.edit_message_text(
            "Кардио сохранено. Если хочешь, пришли одним сообщением комментарий про кардио.\n"
            "Если комментарий не нужен, нажми меню тренировки ниже.",
            reply_markup=workout_keyboard(workout_id),
        )
        return


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    text = (update.effective_message.text or "").strip()
    manual_weight_entry_id = context.user_data.pop("manual_weight_entry_id", None)
    manual_reps_entry_id = context.user_data.pop("manual_reps_entry_id", None)
    manual_reps_weight = context.user_data.pop("manual_reps_weight", None)
    note_entry_id = context.user_data.pop("note_entry_id", None)
    pending_cardio_entry_id = context.user_data.pop("pending_cardio_note", None)
    new_exercise_workout_id = context.user_data.pop("new_exercise_workout_id", None)
    new_exercise_category = context.user_data.pop("new_exercise_category", None)
    manage_exercise_category = context.user_data.pop("manage_exercise_category", None)

    if manual_weight_entry_id:
        entry = db.get_entry(manual_weight_entry_id)
        if entry is None:
            await update.effective_message.reply_text("Упражнение не найдено.", reply_markup=main_menu_keyboard())
            return
        try:
            weight = float(text.replace(",", "."))
            if weight <= 0:
                raise ValueError
        except ValueError:
            context.user_data["manual_weight_entry_id"] = manual_weight_entry_id
            await update.effective_message.reply_text("Не смогла распознать вес. Пришли число, например 45 или 7.5")
            return
        exercise = exercise_by_name(entry["exercise_name"]) or {"rep_presets": [8, 10, 12]}
        await update.effective_message.reply_text(
            f"Вес {format_weight(weight)} кг. Теперь выбери повторы или введи их вручную.",
            reply_markup=reps_keyboard(manual_weight_entry_id, weight, exercise["rep_presets"]),
        )
        return

    if manual_reps_entry_id:
        try:
            reps = int(text)
            if reps <= 0:
                raise ValueError
        except ValueError:
            context.user_data["manual_reps_entry_id"] = manual_reps_entry_id
            context.user_data["manual_reps_weight"] = manual_reps_weight
            await update.effective_message.reply_text("Не смогла распознать повторы. Пришли целое число, например 12")
            return
        db.add_set(entry_id=manual_reps_entry_id, weight_kg=float(manual_reps_weight), reps=reps)
        entry = db.get_entry(manual_reps_entry_id)
        if entry is None:
            await update.effective_message.reply_text("Подход сохранен.", reply_markup=main_menu_keyboard())
            return
        sets = db.get_entry_sets(manual_reps_entry_id)
        lines = [
            entry["exercise_name"],
            f"Подход сохранен: {format_weight(float(manual_reps_weight))} кг x {reps}",
            "",
        ]
        for idx, item in enumerate(sets, start=1):
            lines.append(f"{idx}. {format_weight(item['weight_kg'])} кг x {item['reps']}")
        await update.effective_message.reply_text(
            "\n".join(lines),
            reply_markup=entry_keyboard(manual_reps_entry_id, int(entry["workout_id"])),
        )
        return

    if note_entry_id:
        db.set_entry_note(note_entry_id, text)
        entry = db.get_entry(note_entry_id)
        if entry is None:
            await update.effective_message.reply_text("Комментарий сохранен.")
            return
        workout_id = int(entry["workout_id"])
        snapshot = db.get_workout_snapshot(workout_id)
        await update.effective_message.reply_text(
            "Комментарий добавлен.\n\n" + build_workout_summary(snapshot),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if pending_cardio_entry_id:
        db.set_cardio_note(pending_cardio_entry_id, text)
        with db.connect() as conn:
            cardio = conn.execute(
                "select workout_id from cardio_entries where id = ?",
                (pending_cardio_entry_id,),
            ).fetchone()
        workout_id = int(cardio["workout_id"]) if cardio else None
        await update.effective_message.reply_text(
            "Комментарий к кардио добавлен.",
            reply_markup=workout_keyboard(workout_id) if workout_id is not None else main_menu_keyboard(),
        )
        return

    if new_exercise_category:
        db.add_custom_exercise(update.effective_user.id, new_exercise_category, text)
        custom_items = [dict(row) for row in db.list_custom_exercises(update.effective_user.id, new_exercise_category)]
        await update.effective_message.reply_text(
            f"Упражнение `{text}` добавлено в категорию {block_title(new_exercise_category)}.",
            reply_markup=exercise_keyboard(int(new_exercise_workout_id), new_exercise_category, custom_items=custom_items),
            parse_mode="Markdown",
        )
        return

    if manage_exercise_category:
        db.add_custom_exercise(update.effective_user.id, manage_exercise_category, text)
        rows = db.list_custom_exercises(update.effective_user.id, manage_exercise_category)
        listing = "\n".join(f"• {row['name']}" for row in rows) if rows else "Пока пусто."
        await update.effective_message.reply_text(
            f"Добавила в {block_title(manage_exercise_category)}.\n\nТвои пользовательские упражнения:\n{listing}",
            reply_markup=main_menu_keyboard(),
        )
        return

    await update.effective_message.reply_text(
        "Пока я жду нажатия кнопок. Нажми /start или /menu, чтобы продолжить."
    )


async def _show_entry(query, entry_id: int, notice: str | None = None) -> None:
    entry = db.get_entry(entry_id)
    if entry is None:
        await query.edit_message_text("Упражнение не найдено.")
        return
    sets = db.get_entry_sets(entry_id)
    lines = [entry["exercise_name"]]
    if notice:
        lines.append(notice)
    if sets:
        lines.append("")
        for idx, item in enumerate(sets, start=1):
            lines.append(f"{idx}. {format_weight(item['weight_kg'])} кг x {item['reps']}")
    else:
        lines.append("Подходов пока нет.")
    if entry["note"]:
        lines.append("")
        lines.append(f"Комментарий: {entry['note']}")
    await query.edit_message_text(
        "\n".join(lines),
        reply_markup=entry_keyboard(entry_id, int(entry["workout_id"])),
    )


async def _show_last_workout(query, telegram_user_id: int) -> None:
    workouts = db.list_latest_workouts(telegram_user_id, limit=1)
    if not workouts:
        await query.edit_message_text("Пока нет тренировок в базе.", reply_markup=main_menu_keyboard())
        return
    workout_id = int(workouts[0]["id"])
    snapshot = db.get_workout_snapshot(workout_id)
    await query.edit_message_text(build_workout_summary(snapshot), reply_markup=workout_keyboard(workout_id))


async def _show_last_plan(query, telegram_user_id: int) -> None:
    workouts = db.list_latest_workouts(telegram_user_id, limit=1)
    if not workouts:
        await query.edit_message_text("Сначала сохрани хотя бы одну тренировку.", reply_markup=main_menu_keyboard())
        return
    workout_id = int(workouts[0]["id"])
    snapshot = db.get_workout_snapshot(workout_id)
    await query.edit_message_text(
        build_next_workout_guidance(snapshot, db=db, telegram_user_id=telegram_user_id),
        reply_markup=main_menu_keyboard(),
    )


def run() -> None:
    if not settings.bot_token:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN in .env before starting the bot.")

    application = Application.builder().token(settings.bot_token).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("menu", menu))
    application.add_handler(CommandHandler("cancel", cancel))
    application.add_handler(CallbackQueryHandler(on_callback))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    application.run_polling()
