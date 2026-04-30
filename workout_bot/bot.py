from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from workout_bot.ai import AIServiceError, WorkoutAI
from workout_bot.analysis import (
    build_completion_message,
    build_workout_summary,
    format_set_line,
    format_weight,
    format_workout_date,
)
from workout_bot.catalog import exercise_by_index, exercise_by_name
from workout_bot.config import load_settings
from workout_bot.db import Database
from workout_bot.keyboards import (
    block_title,
    cardio_machine_keyboard,
    confirm_delete_workout_keyboard,
    entry_keyboard,
    exercise_categories_keyboard,
    exercise_keyboard,
    main_menu_keyboard,
    side_keyboard,
    weight_keyboard,
    workout_keyboard,
)


logging.basicConfig(level=logging.INFO)

settings = load_settings()
db = Database(settings.database_path)
ai = WorkoutAI(settings)


def _now_local() -> datetime:
    return datetime.now(tz=ZoneInfo(settings.timezone))


def _format_workout_hint(workout_id: int, workout_date: str) -> str:
    return (
        f"Тренировка на {format_workout_date(workout_date)} создана.\n"
        "Дата ставится автоматически на текущий день.\n"
        "Теперь добавляй блоки: верх, низ, спина или кардио."
    )


async def _edit(query, text: str, reply_markup=None) -> None:
    try:
        await query.edit_message_text(text, reply_markup=reply_markup)
    except BadRequest as exc:
        if "Message is not modified" in str(exc):
            return
        raise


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
        "Новая тренировка всегда создается на текущую дату, а повторы, кардио и комментарии можно фиксировать по ходу."
    )
    await update.effective_message.reply_text(text, reply_markup=main_menu_keyboard())


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    await update.effective_message.reply_text("Главное меню", reply_markup=main_menu_keyboard())


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    for key in (
        "manual_weight_entry_id",
        "manual_reps_entry_id",
        "manual_reps_weight",
        "manual_reps_side_label",
        "pending_side_entry_id",
        "pending_side_label",
        "note_entry_id",
        "note_set_id",
        "workout_note_workout_id",
        "pending_cardio_note",
        "cardio_workout_id",
        "cardio_machine",
        "cardio_duration",
        "cardio_speed",
    ):
        context.user_data.pop(key, None)
    await update.effective_message.reply_text("Текущий ввод очищен.")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    query = update.callback_query
    await query.answer()
    data = query.data or ""

    if data == "menu:home":
        await _edit(query, "Главное меню", reply_markup=main_menu_keyboard())
        return

    if data == "menu:new" or data.startswith("date:"):
        now = _now_local().date()
        workout_id = db.create_workout(update.effective_user.id, now.isoformat())
        await _edit(
            query,
            _format_workout_hint(workout_id, now.isoformat()),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data == "menu:last":
        await _open_last_workout(query, update.effective_user.id)
        return

    if data == "menu:summary":
        await _show_last_summary(query, update.effective_user.id)
        return

    if data == "menu:aiplan":
        await _edit(
            query,
            "Для какого блока сделать AI-план на сегодня?",
            reply_markup=exercise_categories_keyboard("planai"),
        )
        return

    if data == "menu:exercises":
        await _edit(
            query,
            "Выбери категорию для нового упражнения.",
            reply_markup=exercise_categories_keyboard("managecat"),
        )
        return

    if data.startswith("workout:"):
        workout_id = int(data.split(":")[1])
        workout = db.get_workout(workout_id)
        if workout is None:
            await _edit(query, "Тренировка не найдена.", reply_markup=main_menu_keyboard())
            return
        await _edit(
            query,
            _format_workout_hint(workout_id, workout["workout_date"]),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data.startswith("block:"):
        _, workout_id_raw, block_type = data.split(":", 2)
        workout_id = int(workout_id_raw)
        if block_type == "cardio":
            await _edit(
                query,
                "Кардио пока только на дорожке. Нажми кнопку ниже, чтобы перейти к вводу времени.",
                reply_markup=cardio_machine_keyboard(workout_id),
            )
            return
        db.find_or_create_block(workout_id, block_type)
        custom_items = [dict(row) for row in db.list_custom_exercises(update.effective_user.id, block_type)]
        await _edit(
            query,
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
                await _edit(query, "Упражнение не найдено.")
                return
            exercise_name = exercise["name"]
        else:
            custom_items = db.list_custom_exercises(update.effective_user.id, block_type)
            selected = next((row for row in custom_items if int(row["id"]) == int(value_raw)), None)
            if selected is None:
                await _edit(query, "Пользовательское упражнение не найдено.")
                return
            exercise_name = selected["name"]
        entry_id = db.find_or_create_exercise_entry(workout_id, block_type, exercise_name)
        await _show_entry(query, entry_id)
        return

    if data.startswith("newexercise:"):
        _, workout_id_raw, block_type = data.split(":", 2)
        context.user_data["new_exercise_workout_id"] = int(workout_id_raw)
        context.user_data["new_exercise_category"] = block_type
        await _edit(
            query,
            f"Пришли название нового упражнения для категории {block_title(block_type)} одним сообщением.",
        )
        return

    if data.startswith("managecat:"):
        _, block_type = data.split(":", 1)
        context.user_data["manage_exercise_category"] = block_type
        await _edit(
            query,
            f"Пришли название нового упражнения для категории {block_title(block_type)} одним сообщением.",
        )
        return

    if data.startswith("planai:"):
        _, block_type = data.split(":", 1)
        await _edit(query, "Собираю историю и готовлю AI-план на сегодня...")
        try:
            history = _recent_completed_snapshots(update.effective_user.id, limit=8)
            same_block_history = _recent_same_block_snapshots(update.effective_user.id, block_type, limit=5)
            if not history:
                await _edit(
                    query,
                    "Пока мало данных: сначала сохрани хотя бы одну завершенную тренировку, и я смогу строить план осмысленно.",
                    reply_markup=main_menu_keyboard(),
                )
                return
            text = await ai.build_today_plan(
                block_type=block_type,
                recent_history=history,
                recent_same_block_history=same_block_history,
            )
        except AIServiceError as exc:
            await _edit(query, str(exc), reply_markup=main_menu_keyboard())
            return
        await _edit(query, _fit_telegram_text(text), reply_markup=main_menu_keyboard())
        return

    if data.startswith("addset:"):
        entry_id = int(data.split(":")[1])
        entry = db.get_entry(entry_id)
        if entry is None:
            await _edit(query, "Упражнение не найдено.")
            return
        exercise = exercise_by_name(entry["exercise_name"]) or {"weight_presets": [5, 10, 15]}
        if _supports_sides(entry["exercise_name"], exercise):
            await _edit(
                query,
                f"{entry['exercise_name']}\nВыбери сторону для этого подхода.",
                reply_markup=side_keyboard(entry_id),
            )
            return
        await _edit(
            query,
            f"{entry['exercise_name']}\nВыбери вес или введи его вручную.",
            reply_markup=weight_keyboard(entry_id, _build_weight_presets(entry, exercise["weight_presets"])),
        )
        return

    if data.startswith("side:"):
        _, entry_id_raw, side_label = data.split(":", 2)
        entry_id = int(entry_id_raw)
        entry = db.get_entry(entry_id)
        if entry is None:
            await _edit(query, "Упражнение не найдено.")
            return
        exercise = exercise_by_name(entry["exercise_name"]) or {"weight_presets": [5, 10, 15]}
        context.user_data["pending_side_entry_id"] = entry_id
        context.user_data["pending_side_label"] = side_label or None
        await _edit(
            query,
            f"{entry['exercise_name']}\nВыбери вес или введи его вручную.",
            reply_markup=weight_keyboard(entry_id, _build_weight_presets(entry, exercise["weight_presets"])),
        )
        return

    if data.startswith("weightmanual:"):
        entry_id = int(data.split(":")[1])
        context.user_data["manual_weight_entry_id"] = entry_id
        await _edit(query, "Пришли вес одним сообщением. Можно с дробной частью, например 7.5")
        return

    if data.startswith("weight:"):
        _, entry_id_raw, weight_raw = data.split(":", 2)
        entry_id = int(entry_id_raw)
        context.user_data["manual_reps_entry_id"] = entry_id
        context.user_data["manual_reps_weight"] = float(weight_raw)
        if context.user_data.get("pending_side_entry_id") == entry_id:
            context.user_data["manual_reps_side_label"] = context.user_data.get("pending_side_label")
        await _edit(query, f"Вес {weight_raw} кг. Теперь пришли количество повторов одним сообщением.")
        return

    if data.startswith("deleteworkout:"):
        workout_id = int(data.split(":")[1])
        workout = db.get_workout(workout_id)
        if workout is None:
            await _edit(query, "Тренировка уже удалена.", reply_markup=main_menu_keyboard())
            return
        await _edit(
            query,
            f"Удалить тренировку от {format_workout_date(workout['workout_date'])}?",
            reply_markup=confirm_delete_workout_keyboard(workout_id),
        )
        return

    if data.startswith("deleteconfirm:"):
        workout_id = int(data.split(":")[1])
        db.delete_workout(workout_id)
        await _edit(query, "Тренировка удалена.", reply_markup=main_menu_keyboard())
        return

    if data.startswith("note:"):
        entry_id = int(data.split(":")[1])
        last_set = db.get_last_set_for_entry(entry_id)
        if last_set is None:
            await _edit(query, "Сначала добавь хотя бы один подход, а потом можно оставить комментарий к последнему подходу.")
            return
        context.user_data["note_entry_id"] = entry_id
        context.user_data["note_set_id"] = int(last_set["id"])
        await _edit(query, "Пришли комментарий к последнему подходу одним сообщением. Например: забивается поясница.")
        return

    if data.startswith("workoutnote:"):
        workout_id = int(data.split(":")[1])
        context.user_data["workout_note_workout_id"] = workout_id
        await _edit(query, "Пришли комментарий ко всей тренировке одним сообщением.")
        return

    if data.startswith("entryback:"):
        entry_id = int(data.split(":")[1])
        await _show_entry(query, entry_id)
        return

    if data.startswith("blockmenu:"):
        _, workout_id_raw, block_type = data.split(":", 2)
        workout_id = int(workout_id_raw)
        custom_items = [dict(row) for row in db.list_custom_exercises(update.effective_user.id, block_type)]
        await _edit(
            query,
            f"Блок {block_title(block_type)}. Выбери упражнение.",
            reply_markup=exercise_keyboard(workout_id, block_type, custom_items=custom_items),
        )
        return

    if data.startswith("summary:"):
        workout_id = int(data.split(":")[1])
        snapshot = db.get_workout_snapshot(workout_id)
        await _edit(
            query,
            build_workout_summary(snapshot),
            reply_markup=workout_keyboard(workout_id),
        )
        return

    if data.startswith("aianalysis:"):
        workout_id = int(data.split(":")[1])
        snapshot = db.get_workout_snapshot(workout_id)
        if snapshot["workout"] is None:
            await _edit(query, "Тренировка не найдена.", reply_markup=main_menu_keyboard())
            return
        await _edit(query, "Готовлю AI-анализ тренировки...")
        try:
            history = _recent_completed_snapshots(
                update.effective_user.id,
                limit=8,
                exclude_workout_id=workout_id,
            )
            text = await ai.build_workout_analysis(snapshot=snapshot, recent_history=history)
        except AIServiceError as exc:
            await _edit(query, str(exc), reply_markup=workout_keyboard(workout_id))
            return
        await _edit(query, _fit_telegram_text(text), reply_markup=workout_keyboard(workout_id))
        return

    if data.startswith("finish:"):
        workout_id = int(data.split(":")[1])
        db.complete_workout(workout_id)
        snapshot = db.get_workout_snapshot(workout_id)
        await _edit(query, build_completion_message(snapshot), reply_markup=main_menu_keyboard())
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
        context.user_data["cardio_workout_id"] = workout_id
        context.user_data["cardio_machine"] = machine
        context.user_data.pop("cardio_duration", None)
        context.user_data.pop("cardio_speed", None)
        await _edit(query, f"{machine}: пришли время в минутах одним сообщением. Например: 22")


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _ensure_allowed(update):
        return
    text = (update.effective_message.text or "").strip()
    manual_weight_entry_id = context.user_data.pop("manual_weight_entry_id", None)
    manual_reps_entry_id = context.user_data.pop("manual_reps_entry_id", None)
    manual_reps_weight = context.user_data.pop("manual_reps_weight", None)
    manual_reps_side_label = context.user_data.pop("manual_reps_side_label", None)
    note_entry_id = context.user_data.pop("note_entry_id", None)
    note_set_id = context.user_data.pop("note_set_id", None)
    workout_note_workout_id = context.user_data.pop("workout_note_workout_id", None)
    pending_cardio_entry_id = context.user_data.pop("pending_cardio_note", None)
    cardio_workout_id = context.user_data.get("cardio_workout_id")
    cardio_machine = context.user_data.get("cardio_machine")
    cardio_duration = context.user_data.get("cardio_duration")
    cardio_speed = context.user_data.get("cardio_speed")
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
        context.user_data["manual_reps_entry_id"] = manual_weight_entry_id
        context.user_data["manual_reps_weight"] = weight
        if context.user_data.get("pending_side_entry_id") == manual_weight_entry_id:
            context.user_data["manual_reps_side_label"] = context.user_data.get("pending_side_label")
        await update.effective_message.reply_text(
            f"Вес {format_weight(weight)} кг. Теперь пришли количество повторов одним сообщением."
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
            if manual_reps_side_label is not None:
                context.user_data["manual_reps_side_label"] = manual_reps_side_label
            await update.effective_message.reply_text("Не смогла распознать повторы. Пришли целое число, например 12")
            return
        db.add_set(
            entry_id=manual_reps_entry_id,
            weight_kg=float(manual_reps_weight),
            reps=reps,
            side_label=manual_reps_side_label,
        )
        context.user_data.pop("pending_side_entry_id", None)
        context.user_data.pop("pending_side_label", None)
        entry = db.get_entry(manual_reps_entry_id)
        if entry is None:
            await update.effective_message.reply_text("Подход сохранен.", reply_markup=main_menu_keyboard())
            return
        sets = db.get_entry_sets(manual_reps_entry_id)
        lines = [
            entry["exercise_name"],
            "Подход сохранен.",
            "",
        ]
        for idx, item in enumerate(sets, start=1):
            lines.append(format_set_line(item, idx).strip())
        await update.effective_message.reply_text(
            "\n".join(lines),
            reply_markup=entry_keyboard(manual_reps_entry_id, int(entry["workout_id"]), entry["category"]),
        )
        return

    if note_entry_id and note_set_id:
        db.set_set_note(note_set_id, text)
        entry = db.get_entry(note_entry_id)
        if entry is None:
            await update.effective_message.reply_text("Комментарий сохранен.")
            return
        sets = db.get_entry_sets(note_entry_id)
        lines = [
            entry["exercise_name"],
            "Комментарий к последнему подходу добавлен.",
            "",
        ]
        for idx, item in enumerate(sets, start=1):
            lines.append(format_set_line(item, idx).strip())
        await update.effective_message.reply_text(
            "\n".join(lines),
            reply_markup=entry_keyboard(note_entry_id, int(entry["workout_id"]), entry["category"]),
        )
        return

    if workout_note_workout_id:
        db.set_workout_note(workout_note_workout_id, text)
        snapshot = db.get_workout_snapshot(workout_note_workout_id)
        await update.effective_message.reply_text(
            "Комментарий к тренировке добавлен.\n\n" + build_workout_summary(snapshot),
            reply_markup=workout_keyboard(workout_note_workout_id),
        )
        return

    if pending_cardio_entry_id:
        db.set_cardio_note(pending_cardio_entry_id, text)
        cardio = db.get_cardio_entry(pending_cardio_entry_id)
        workout_id = int(cardio["workout_id"]) if cardio else None
        await update.effective_message.reply_text(
            "Комментарий к кардио добавлен.",
            reply_markup=workout_keyboard(workout_id) if workout_id is not None else main_menu_keyboard(),
        )
        return

    if cardio_workout_id and cardio_machine and cardio_duration is None:
        try:
            duration = int(text)
            if duration <= 0:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("Не смогла распознать время. Пришли целое число минут, например 22")
            return
        context.user_data["cardio_duration"] = duration
        await update.effective_message.reply_text("Теперь пришли скорость дорожки одним сообщением. Например: 5.4")
        return

    if cardio_workout_id and cardio_machine and cardio_duration is not None and cardio_speed is None:
        try:
            speed = float(text.replace(",", "."))
            if speed <= 0:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("Не смогла распознать скорость. Пришли число, например 5.4")
            return
        context.user_data["cardio_speed"] = speed
        await update.effective_message.reply_text("Теперь пришли наклон дорожки одним сообщением. Например: 7")
        return

    if cardio_workout_id and cardio_machine and cardio_duration is not None and cardio_speed is not None:
        try:
            incline = float(text.replace(",", "."))
            if incline < 0:
                raise ValueError
        except ValueError:
            await update.effective_message.reply_text("Не смогла распознать наклон. Пришли число, например 7")
            return
        cardio_id = db.add_cardio_entry(
            workout_id=cardio_workout_id,
            machine=cardio_machine,
            duration_min=cardio_duration,
            speed_kph=float(cardio_speed),
            incline_pct=incline,
            note=None,
        )
        context.user_data.pop("cardio_workout_id", None)
        context.user_data.pop("cardio_machine", None)
        context.user_data.pop("cardio_duration", None)
        context.user_data.pop("cardio_speed", None)
        context.user_data["pending_cardio_note"] = cardio_id
        await update.effective_message.reply_text(
            "Кардио сохранено. Если хочешь, пришли комментарий к кардио одним сообщением.\n"
            "Если комментарий не нужен, можно нажать кнопки ниже или отправить /cancel.",
            reply_markup=workout_keyboard(cardio_workout_id),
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
        await _edit(query, "Упражнение не найдено.")
        return
    sets = db.get_entry_sets(entry_id)
    lines = [entry["exercise_name"]]
    if notice:
        lines.append(notice)
    if sets:
        lines.append("")
        for idx, item in enumerate(sets, start=1):
            lines.append(format_set_line(item, idx).strip())
    else:
        lines.append("Подходов пока нет.")
    if entry["note"]:
        lines.append("")
        lines.append(f"Комментарий: {entry['note']}")
    await _edit(
        query,
        "\n".join(lines),
        reply_markup=entry_keyboard(entry_id, int(entry["workout_id"]), entry["category"]),
    )


async def _open_last_workout(query, telegram_user_id: int) -> None:
    workouts = db.list_latest_workouts(telegram_user_id, limit=1)
    if not workouts:
        await _edit(query, "Пока нет тренировок в базе.", reply_markup=main_menu_keyboard())
        return
    workout = workouts[0]
    workout_id = int(workout["id"])
    await _edit(
        query,
        _format_workout_hint(workout_id, workout["workout_date"]),
        reply_markup=workout_keyboard(workout_id),
    )


async def _show_last_summary(query, telegram_user_id: int) -> None:
    workouts = db.list_latest_workouts(telegram_user_id, limit=1)
    if not workouts:
        await _edit(query, "Пока нет тренировок в базе.", reply_markup=main_menu_keyboard())
        return
    workout_id = int(workouts[0]["id"])
    snapshot = db.get_workout_snapshot(workout_id)
    await _edit(query, build_workout_summary(snapshot), reply_markup=workout_keyboard(workout_id))


def _recent_completed_snapshots(
    telegram_user_id: int,
    limit: int = 8,
    exclude_workout_id: int | None = None,
) -> list[dict]:
    workouts = db.list_latest_workouts(telegram_user_id, limit=limit * 3)
    snapshots = []
    for workout in workouts:
        workout_id = int(workout["id"])
        if exclude_workout_id is not None and workout_id == exclude_workout_id:
            continue
        if workout["status"] != "completed":
            continue
        snapshot = db.get_workout_snapshot(workout_id)
        if snapshot["workout"] is None:
            continue
        snapshots.append(snapshot)
        if len(snapshots) >= limit:
            break
    return snapshots


def _recent_same_block_snapshots(telegram_user_id: int, block_type: str, limit: int = 5) -> list[dict]:
    history = _recent_completed_snapshots(telegram_user_id, limit=limit * 3)
    filtered = []
    for snapshot in history:
        if _snapshot_has_block(snapshot, block_type):
            filtered.append(snapshot)
        if len(filtered) >= limit:
            break
    return filtered


def _snapshot_has_block(snapshot: dict, block_type: str) -> bool:
    return any(entry["block_type"] == block_type for entry in snapshot["entries"])


def _fit_telegram_text(text: str, limit: int = 3800) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 40].rstrip() + "\n\n...Ответ сокращен, потому что Telegram обрезает слишком длинные сообщения."


def _supports_sides(exercise_name: str, exercise: dict | None) -> bool:
    if exercise and exercise.get("track_sides"):
        return True
    lowered = exercise_name.lower()
    return "болгар" in lowered or "одной" in lowered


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
