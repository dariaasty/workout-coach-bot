from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from workout_bot.catalog import BLOCK_LABELS, load_catalog


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Новая тренировка", callback_data="menu:new"),
                InlineKeyboardButton("Последняя", callback_data="menu:last"),
            ],
            [
                InlineKeyboardButton("План", callback_data="menu:plan"),
                InlineKeyboardButton("Упражнения", callback_data="menu:exercises"),
            ],
        ]
    )


def date_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Создать тренировку на сегодня", callback_data="date:today")],
            [InlineKeyboardButton("Меню", callback_data="menu:home")],
        ]
    )


def workout_keyboard(workout_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Верх", callback_data=f"block:{workout_id}:upper"),
                InlineKeyboardButton("Низ", callback_data=f"block:{workout_id}:lower"),
            ],
            [
                InlineKeyboardButton("Спина", callback_data=f"block:{workout_id}:back"),
                InlineKeyboardButton("Кардио", callback_data=f"block:{workout_id}:cardio"),
            ],
            [
                InlineKeyboardButton("Сводка", callback_data=f"summary:{workout_id}"),
                InlineKeyboardButton("Завершить", callback_data=f"finish:{workout_id}"),
            ],
            [InlineKeyboardButton("Удалить тренировку", callback_data=f"deleteworkout:{workout_id}")],
            [InlineKeyboardButton("Меню", callback_data="menu:home")],
        ]
    )


def exercise_keyboard(workout_id: int, block_type: str, custom_items: list[dict] | None = None) -> InlineKeyboardMarkup:
    catalog = load_catalog()
    buttons = []
    current_row = []
    combined = []
    for index, item in enumerate(catalog[block_type]):
        combined.append(
            {
                "label": item["name"],
                "callback": f"exercise:{workout_id}:{block_type}:seed:{index}",
            }
        )
    for item in custom_items or []:
        combined.append(
            {
                "label": "⭐ " + item["name"],
                "callback": f"exercise:{workout_id}:{block_type}:custom:{item['id']}",
            }
        )
    for item in combined:
        current_row.append(
            InlineKeyboardButton(
                item["label"],
                callback_data=item["callback"],
            )
        )
        if len(current_row) == 2:
            buttons.append(current_row)
            current_row = []
    if current_row:
        buttons.append(current_row)
    buttons.append([InlineKeyboardButton("Добавить новое упражнение", callback_data=f"newexercise:{workout_id}:{block_type}")])
    buttons.append([InlineKeyboardButton("Назад", callback_data=f"workout:{workout_id}")])
    return InlineKeyboardMarkup(buttons)


def entry_keyboard(entry_id: int, workout_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Добавить подход", callback_data=f"addset:{entry_id}"),
                InlineKeyboardButton("Комментарий", callback_data=f"note:{entry_id}"),
            ],
            [InlineKeyboardButton("К тренировке", callback_data=f"workout:{workout_id}")],
        ]
    )


def weight_keyboard(entry_id: int, presets: list[float]) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for value in presets:
        row.append(InlineKeyboardButton(f"{value} кг", callback_data=f"weight:{entry_id}:{value}"))
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("Ввести вес вручную", callback_data=f"weightmanual:{entry_id}")])
    buttons.append([InlineKeyboardButton("Отмена", callback_data=f"entryback:{entry_id}")])
    return InlineKeyboardMarkup(buttons)


def reps_keyboard(entry_id: int, weight: float, presets: list[int]) -> InlineKeyboardMarkup:
    buttons = []
    row = []
    for value in presets:
        row.append(
            InlineKeyboardButton(
                f"{value} раз",
                callback_data=f"reps:{entry_id}:{weight}:{value}",
            )
        )
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([InlineKeyboardButton("Ввести повторы вручную", callback_data=f"repsmanual:{entry_id}:{weight}")])
    buttons.append([InlineKeyboardButton("Отмена", callback_data=f"entryback:{entry_id}")])
    return InlineKeyboardMarkup(buttons)


def confirm_delete_workout_keyboard(workout_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Да, удалить", callback_data=f"deleteconfirm:{workout_id}"),
                InlineKeyboardButton("Нет", callback_data=f"workout:{workout_id}"),
            ]
        ]
    )


def cardio_machine_keyboard(workout_id: int) -> InlineKeyboardMarkup:
    machines = load_catalog()["cardio"]["machines"]
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(name, callback_data=f"cardio:{workout_id}:machine:{name}")] for name in machines]
        + [[InlineKeyboardButton("Назад", callback_data=f"workout:{workout_id}")]]
    )


def cardio_duration_keyboard(workout_id: int, machine: str) -> InlineKeyboardMarkup:
    presets = load_catalog()["cardio"]["duration_presets"]
    buttons = []
    row = []
    for value in presets:
        row.append(
            InlineKeyboardButton(
                f"{value} мин",
                callback_data=f"cardio:{workout_id}:duration:{machine}:{value}",
            )
        )
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    return InlineKeyboardMarkup(buttons)


def cardio_speed_keyboard(workout_id: int, machine: str, duration: int) -> InlineKeyboardMarkup:
    presets = load_catalog()["cardio"]["speed_presets"]
    buttons = []
    row = []
    for value in presets:
        row.append(
            InlineKeyboardButton(
                str(value),
                callback_data=f"cardio:{workout_id}:speed:{machine}:{duration}:{value}",
            )
        )
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [InlineKeyboardButton("Без скорости", callback_data=f"cardio:{workout_id}:speed:{machine}:{duration}:skip")]
    )
    return InlineKeyboardMarkup(buttons)


def cardio_incline_keyboard(
    workout_id: int,
    machine: str,
    duration: int,
    speed: str,
) -> InlineKeyboardMarkup:
    presets = load_catalog()["cardio"]["incline_presets"]
    buttons = []
    row = []
    for value in presets:
        row.append(
            InlineKeyboardButton(
                str(value),
                callback_data=f"cardio:{workout_id}:incline:{machine}:{duration}:{speed}:{value}",
            )
        )
        if len(row) == 3:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append(
        [InlineKeyboardButton("Без наклона", callback_data=f"cardio:{workout_id}:incline:{machine}:{duration}:{speed}:skip")]
    )
    return InlineKeyboardMarkup(buttons)


def block_title(block_type: str) -> str:
    return BLOCK_LABELS.get(block_type, block_type)


def exercise_categories_keyboard(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Верх", callback_data=f"{prefix}:upper"),
                InlineKeyboardButton("Низ", callback_data=f"{prefix}:lower"),
            ],
            [InlineKeyboardButton("Спина", callback_data=f"{prefix}:back")],
            [InlineKeyboardButton("Меню", callback_data="menu:home")],
        ]
    )
