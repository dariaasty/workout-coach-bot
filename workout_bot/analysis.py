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


def format_side_label(value: str | None) -> str:
    if not value:
        return ""
    return f"{value} - "


def format_set_line(item, idx: int) -> str:
    line = f"  {idx}. {format_side_label(item['side_label'])}{format_weight(item['weight_kg'])} кг x {item['reps']}"
    if item["note"]:
        line += f" ({item['note']})"
    return line


def build_workout_summary(snapshot: dict) -> str:
    workout = snapshot["workout"]
    lines = [f"Тренировка {format_workout_date(workout['workout_date'])}"]
    if workout["note"]:
        lines.extend(["", f"Комментарий: {workout['note']}"])

    grouped: dict[str, list[str]] = {}
    for entry in snapshot["entries"]:
        sets = snapshot["sets_by_entry"].get(int(entry["id"]), [])
        if not sets and not entry["note"]:
            continue
        block = entry["block_type"]
        grouped.setdefault(block, [])
        grouped[block].append(f"• {entry['exercise_name']}")
        for idx, item in enumerate(sets, start=1):
            grouped[block].append(format_set_line(item, idx))
        if entry["note"]:
            grouped[block].append(f"  Комментарий: {entry['note']}")

    cardio_lines = []
    for cardio in snapshot["cardio_entries"]:
        parts = [cardio["machine"]]
        if cardio["duration_min"] is not None:
            parts.append(f"{cardio['duration_min']} мин")
        if cardio["speed_kph"] is not None:
            parts.append(f"скорость {format_weight(cardio['speed_kph'])}")
        if cardio["incline_pct"] is not None:
            parts.append(f"наклон {format_weight(cardio['incline_pct'])}")
        cardio_lines.append("• " + ", ".join(parts))
        if cardio["note"]:
            cardio_lines.append(f"  Комментарий: {cardio['note']}")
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


def build_completion_message(snapshot: dict) -> str:
    summary = build_workout_summary(snapshot)
    return "Ты очень классно потренировалась. Молодец!\n\n" + summary
