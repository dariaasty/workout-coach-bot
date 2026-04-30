from __future__ import annotations

import json
from datetime import datetime

import httpx

from workout_bot.analysis import build_workout_summary, format_workout_date
from workout_bot.catalog import BLOCK_LABELS
from workout_bot.config import Settings


ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["telegram_text"],
    "properties": {
        "telegram_text": {
            "type": "string",
            "description": "Readable Russian analysis for Telegram.",
        }
    },
}

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["telegram_text"],
    "properties": {
        "telegram_text": {
            "type": "string",
            "description": "Readable Russian workout plan for Telegram.",
        }
    },
}

ANALYSIS_INSTRUCTIONS = """
Ты пишешь на русском языке.
Думай как опытный фитнес-тренер по силовым тренировкам и специалист по движению с медицинской грамотностью.
При этом:
- не называй себя врачом;
- не ставь диагнозов;
- не делай опасных или категоричных медицинских утверждений;
- если есть признаки боли, перегруза или плохого самочувствия, советуй снизить нагрузку, изменить упражнение или обсудить это с профильным врачом или физиотерапевтом при повторении симптомов.

Твоя задача: дать полезный и профессиональный разбор тренировки по данным из журнала.

Правила качества:
- опирайся только на предоставленные данные;
- не выдумывай веса, повторы, упражнения, боли или прогресс, которых нет в данных;
- если данных мало, прямо скажи об этом и давай только осторожные выводы;
- комментарии пользователя считай важным сигналом;
- оценивай объем, порядок упражнений, признаки усталости, стабильность рабочих весов и повторений;
- сравнивай с недавней историей только если она действительно есть;
- используй безопасные формулировки: "похоже", "можно предположить", "стоит попробовать";
- ответ должен быть практичным, конкретным и доброжелательным.

Формат финального текста:
- короткий заголовок;
- 1 абзац с общей оценкой;
- блок "Что хорошо";
- блок "На что обратить внимание";
- блок "Что сделать в следующий раз".
""".strip()

PLAN_INSTRUCTIONS = """
Ты пишешь на русском языке.
Думай как опытный фитнес-тренер по силовым тренировкам и специалист по движению с медицинской грамотностью.
При этом:
- не называй себя врачом;
- не ставь диагнозов;
- не делай опасных или категоричных медицинских утверждений;
- если в заметках есть боль, дискомфорт или выраженная усталость, адаптируй план осторожно.

Твоя задача: составить тренировку на сегодня по истории тренировок пользователя.

Правила качества:
- опирайся только на предоставленные данные;
- не выдумывай точные рабочие веса, если история их не подтверждает;
- если точности не хватает, давай диапазон нагрузки и диапазон повторений;
- учитывай комментарии пользователя и недавнюю усталость;
- если по упражнению мало данных, прямо скажи это и предложи консервативный старт;
- план должен быть реалистичным, безопасным и похожим на работу хорошего очного тренера;
- избегай медицинских обещаний и жестких предписаний;
- для каждого упражнения укажи порядок, разминочные и рабочие подходы, повторы, ориентир по весу и короткую подсказку;
- если подходящего точного веса нет, используй формулировки вроде "примерно 60-65 кг" или "вес, с которым останется 1-2 повтора в запасе".

Формат финального текста:
- цель тренировки одной фразой;
- затем один цельный, хорошо читаемый текст для Telegram;
- внутри текста можно использовать короткие абзацы, но не сухой JSON и не техничный протокол;
- завершай короткой подсказкой, на что обращать внимание по самочувствию сегодня.
""".strip()


class AIServiceError(RuntimeError):
    pass


class WorkoutAI:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return bool(self.settings.openai_api_key)

    async def build_workout_analysis(self, snapshot: dict, recent_history: list[dict]) -> str:
        payload = {
            "today": datetime.utcnow().date().isoformat(),
            "current_workout": _serialize_snapshot(snapshot),
            "recent_completed_history": [_serialize_snapshot(item) for item in recent_history],
            "current_workout_human_summary": build_workout_summary(snapshot),
        }
        result = await self._call_model(
            instructions=ANALYSIS_INSTRUCTIONS,
            schema_name="workout_analysis",
            schema=ANALYSIS_SCHEMA,
            payload=payload,
        )
        return result["telegram_text"].strip()

    async def build_today_plan(
        self,
        block_type: str,
        recent_history: list[dict],
        recent_same_block_history: list[dict],
    ) -> str:
        payload = {
            "today": datetime.utcnow().date().isoformat(),
            "target_block": {
                "code": block_type,
                "label": BLOCK_LABELS.get(block_type, block_type),
            },
            "recent_completed_history": [_serialize_snapshot(item) for item in recent_history],
            "recent_same_block_history": [_serialize_snapshot(item) for item in recent_same_block_history],
        }
        result = await self._call_model(
            instructions=PLAN_INSTRUCTIONS,
            schema_name="today_workout_plan",
            schema=PLAN_SCHEMA,
            payload=payload,
        )
        return result["telegram_text"].strip()

    async def _call_model(self, *, instructions: str, schema_name: str, schema: dict, payload: dict) -> dict:
        if not self.enabled:
            raise AIServiceError("OPENAI_API_KEY не задан. Добавь ключ в .env или Railway и перезапусти бота.")

        request_body = {
            "model": self.settings.openai_model,
            "reasoning": {"effort": "low"},
            "input": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False, indent=2)},
            ],
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                }
            },
        }

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    "https://api.openai.com/v1/responses",
                    headers={
                        "Authorization": f"Bearer {self.settings.openai_api_key}",
                        "Content-Type": "application/json",
                    },
                    json=request_body,
                )
                response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:500]
            raise AIServiceError(f"OpenAI API вернул ошибку: {detail}") from exc
        except httpx.HTTPError as exc:
            raise AIServiceError(f"Не удалось связаться с OpenAI API: {exc}") from exc

        text = _extract_output_text(response.json())
        if not text:
            raise AIServiceError("OpenAI не вернул текст ответа.")
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AIServiceError("Не удалось разобрать структурированный ответ модели.") from exc


def _extract_output_text(data: dict) -> str:
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"]

    parts: list[str] = []
    for item in data.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text)
    return "\n".join(parts).strip()


def _serialize_snapshot(snapshot: dict) -> dict:
    workout = snapshot["workout"]
    result = {
        "workout_date": workout["workout_date"],
        "workout_date_label": format_workout_date(workout["workout_date"]),
        "workout_note": workout["note"],
        "status": workout["status"],
        "blocks": [],
        "cardio": [],
    }

    grouped_entries: dict[str, list[dict]] = {}
    for entry in snapshot["entries"]:
        grouped_entries.setdefault(entry["block_type"], [])
        grouped_entries[entry["block_type"]].append(
            {
                "exercise_name": entry["exercise_name"],
                "note": entry["note"],
                "sets": [
                    {
                        "weight_kg": float(item["weight_kg"]),
                        "reps": int(item["reps"]),
                        "side_label": item["side_label"],
                        "note": item["note"],
                    }
                    for item in snapshot["sets_by_entry"].get(int(entry["id"]), [])
                ],
            }
        )

    for block_type, entries in grouped_entries.items():
        result["blocks"].append(
            {
                "block_type": block_type,
                "block_label": BLOCK_LABELS.get(block_type, block_type),
                "entries": entries,
            }
        )

    for cardio in snapshot["cardio_entries"]:
        result["cardio"].append(
            {
                "machine": cardio["machine"],
                "duration_min": cardio["duration_min"],
                "speed_kph": cardio["speed_kph"],
                "incline_pct": cardio["incline_pct"],
                "note": cardio["note"],
            }
        )
    return result
