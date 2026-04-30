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
                InlineKeyboardButton("Сводка", callback_data="menu:summary"),
                InlineKeyboardButton("План AI", callback_data="menu:aiplan"),
            ],
            [InlineKeyboardButton("Упражнения", callback_data="menu:exercises")],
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
            [InlineKeyboardButton("AI-анализ", callback_data=f"aianalysis:{workout_id}")],
            [InlineKeyboardButton("Комментарий к тренировке", callback_data=f"workoutnote:{workout_id}")],
            [InlineKeyboardButton("Удалить тренировку", callback_data=f"deleteworkout:{workout_id}")],
            [InlineKeyboardButton("Меню", callback_data="menu:home")],
        ]
    )


def exercise_keyboard(workout_id: int, block_type: str, custom_items: list[dict] | None = None) -> InlineKeyboardMarkup:
    catalog = load_catalog()
    buttons = []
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
        buttons.append(
            [
                InlineKeyboardButton(
                    item["label"],
                    callback_data=item["callback"],
                )
            ]
        )
    buttons.append([InlineKeyboardButton("Добавить новое упражнение", callback_data=f"newexercise:{workout_id}:{block_type}")])
    buttons.append([InlineKeyboardButton("Назад", callback_data=f"workout:{workout_id}")])
    return InlineKeyboardMarkup(buttons)


def entry_keyboard(entry_id: int, workout_id: int, block_type: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Добавить подход", callback_data=f"addset:{entry_id}"),
                InlineKeyboardButton("Комментарий к подходу", callback_data=f"note:{entry_id}"),
            ],
            [InlineKeyboardButton("К упражнениям блока", callback_data=f"blockmenu:{workout_id}:{block_type}")],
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


def side_keyboard(entry_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Левая сторона", callback_data=f"side:{entry_id}:Левая"),
                InlineKeyboardButton("Правая сторона", callback_data=f"side:{entry_id}:Правая"),
            ],
            [InlineKeyboardButton("Без стороны", callback_data=f"side:{entry_id}:")],
            [InlineKeyboardButton("Отмена", callback_data=f"entryback:{entry_id}")],
        ]
    )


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
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Дорожка", callback_data=f"cardio:{workout_id}:machine:Дорожка")],
            [InlineKeyboardButton("Назад", callback_data=f"workout:{workout_id}")],
        ]
    )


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
