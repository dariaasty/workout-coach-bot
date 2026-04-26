from __future__ import annotations

from datetime import datetime

from workout_bot.catalog import BLOCK_LABELS


def format_weight(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return str(value).rstrip("0").rstrip(".")


def format_workout_date(value: str) -> str:
    dt = datetime.strptime(value, "%Y-%m-%d")
    month_names = {
        1: "января",
        2: "февраля",
        3: "марта",
        4: "апреля",
        5: "мая",
        6: "июня",
        7: "июля",
        8: "августа",
        9: "сентября",
        10: "октября",
        11: "ноября",
        12: "декабря",
    }
    return f"{dt.day} {month_names[dt.month]} {dt.year}"


def build_workout_summary(snapshot: dict) -> str:
    workout = snapshot["workout"]
    lines = [f"Тренировка {format_workout_date(workout['workout_date'])}"]

    grouped: dict[str, list[str]] = {}
    for entry in snapshot["entries"]:
        block = entry["block_type"]
        grouped.setdefault(block, [])
        sets = snapshot["sets_by_entry"].get(int(entry["id"]), [])
        set_summary = ", ".join(
            f"{format_weight(item['weight_kg'])} кг x {item['reps']}" for item in sets
        )
        label = f"• {entry['exercise_name']}"
        if set_summary:
            label += f": {set_summary}"
        if entry["note"]:
            label += f" ({entry['note']})"
        grouped[block].append(label)

    cardio_lines = []
    for cardio in snapshot["cardio_entries"]:
        parts = [cardio["machine"]]
        if cardio["duration_min"] is not None:
            parts.append(f"{cardio['duration_min']} мин")
        if cardio["speed_kph"] is not None:
            parts.append(f"скорость {format_weight(cardio['speed_kph'])}")
        if cardio["incline_pct"] is not None:
            parts.append(f"наклон {format_weight(cardio['incline_pct'])}")
        if cardio["note"]:
            parts.append(cardio["note"])
        cardio_lines.append("• " + ", ".join(parts))
    if cardio_lines:
        grouped.setdefault("cardio", []).extend(cardio_lines)

    for block_type, items in grouped.items():
        lines.append("")
        lines.append(BLOCK_LABELS.get(block_type, block_type))
        lines.extend(items)

    if len(lines) == 1:
        lines.append("")
        lines.append("Пока пусто. Добавь блок и упражнения.")
    return "\n".join(lines)


def build_next_workout_guidance(snapshot: dict, db, telegram_user_id: int) -> str:
    lines = ["План на следующий раз"]
    has_items = False

    for entry in snapshot["entries"]:
        sets = snapshot["sets_by_entry"].get(int(entry["id"]), [])
        if not sets:
            continue
        has_items = True
        current_best = max(sets, key=lambda item: (item["weight_kg"], item["reps"]))
        previous = db.get_previous_exercise_best(
            telegram_user_id=telegram_user_id,
            exercise_name=entry["exercise_name"],
            before_workout_id=int(snapshot["workout"]["id"]),
        )
        current_weight = float(current_best["weight_kg"])
        current_reps = int(current_best["reps"])
        if current_reps >= 15:
            suggested_weight = current_weight + (5 if current_weight >= 20 else 2.5)
            suggestion = f"можно попробовать {format_weight(suggested_weight)} кг на 10-12"
        elif current_reps >= 12:
            suggestion = f"оставь {format_weight(current_weight)} кг и целься в 13-15"
        else:
            suggestion = f"повтори {format_weight(current_weight)} кг и добери 1-2 повтора"

        if previous:
            prev_text = (
                f"было {format_weight(previous['weight_kg'])} кг x {previous['reps']}"
                f" ({format_workout_date(previous['workout_date'])})"
            )
        else:
            prev_text = "это первая зафиксированная версия в боте"
        lines.append(f"• {entry['exercise_name']}: {suggestion}; раньше {prev_text}")

    for cardio in snapshot["cardio_entries"]:
        has_items = True
        parts = [cardio["machine"]]
        if cardio["duration_min"] is not None:
            parts.append(f"{cardio['duration_min']} мин")
        if cardio["speed_kph"] is not None:
            parts.append(f"скорость {format_weight(cardio['speed_kph'])}")
        if cardio["incline_pct"] is not None:
            parts.append(f"наклон {format_weight(cardio['incline_pct'])}")
        lines.append(f"• Кардио: начни с {'; '.join(parts)} и корректируй по самочувствию")

    if not has_items:
        lines.append("• Сначала добавь хотя бы одно упражнение или кардио.")

    lines.append("")
    lines.append("Позже сюда можно подключить OpenAI-анализ и делать более умные рекомендации.")
    return "\n".join(lines)
