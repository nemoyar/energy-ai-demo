"""Генерация текстовых пояснений по SHAP-факторам (Этап 4).

По умолчанию — быстрый детерминированный генератор. Опционально: перефразирование
топ-30 карточек через локальную Ollama (--use-llm), при недоступности сервиса —
тихий fallback на детерминированный текст.
"""

import json
import urllib.request

LABEL_RU = {
    "phases": "Число фаз",
    "contract_kw": "Договорная мощность",
    "segment": "Тип потребителя",
    "p_mean": "Средняя нагрузка",
    "p_std": "Насколько нагрузка скачет",
    "p_p95": "Пиковая нагрузка за период",
    "p_min": "Минимальная нагрузка",
    "load_factor": "Насколько нагрузка ровная",
    "night_to_day_ratio": "Ночная нагрузка к дневной",
    "flatline_hours": "Долго одно и то же значение (ч)",
    "zero_share": "Доля нулевых показаний",
    "p_ratio_to_baseline": "Нагрузка к обычному месяцу",
    "p_drop_max_pct": "Наибольшее падение нагрузки",
    "temp_corr": "Связь нагрузки с холодом",
    "u_min": "Самое низкое напряжение",
    "u_mean": "Среднее напряжение",
    "u_below_207_share": "Доля времени с низким напряжением",
    "feeder_phase_u_drop_v": "Просадка напряжения в сети",
    "tp_imbalance_mean_pct": "Дисбаланс на подстанции",
    "tp_imbalance_delta_pct": "Рост дисбаланса на подстанции",
    "cnt_magnet_case": "События вскрытия / магнита",
    "cnt_other_events": "Прочие события счётчика",
    "utilization_ratio": "Нагрузка к договорной",
}


def label_ru(feature: str) -> str:
    return LABEL_RU.get(feature, feature)


def _fmt(value, digits: int = 2) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def generate_explanation(
    predicted_type: str,
    risk_score: float,
    features: dict,
    top_factors: list[dict],
) -> str:
    """1–2 предложения на русском для диспетчера/обходчика."""
    risk = int(round(float(risk_score)))
    if predicted_type == "mining":
        return (
            f"Риск {risk}% (майнинг): ровная ночная нагрузка "
            f"(ночной коэффициент {_fmt(features.get('night_to_day_ratio'), 2)}) "
            f"при слабой привязке к похолоданию "
            f"(корреляция с температурой {_fmt(features.get('temp_corr'), 2)}), "
            f"просадка напряжения фидера {_fmt(features.get('feeder_phase_u_drop_v'), 1)} В. "
            "Рекомендация: срочный выезд в течение 1–2 дней."
        )
    if predicted_type == "magnet":
        text = (
            f"Риск {risk}% (магнит/вскрытие): нагрузка упала до "
            f"{float(features.get('p_ratio_to_baseline', 0)) * 100:.0f}% от базового месяца "
            f"(падение недельной нагрузки до {_fmt(features.get('p_drop_max_pct'), 0)}%)"
        )
        if int(features.get("cnt_magnet_case", 0)) > 0:
            text += f", зафиксированы события magnet/case_open ({int(features['cnt_magnet_case'])} шт.)"
        return (
            text
            + ". Рекомендация: проверка в нормативные сроки, акт не позднее 3 рабочих дней."
        )
    if predicted_type == "meter_fault":
        return (
            f"Риск {risk}% (неисправность счётчика): показания "
            f"{float(features.get('zero_share', 0)) * 100:.0f}% времени нулевые или залипшие "
            f"(серия одинаковых значений {_fmt(features.get('flatline_hours'), 0)} ч), "
            "событий вмешательства не зафиксировано. "
            "Рекомендация: перерасчёт и замена прибора по процедуре, а не выезд за хищением."
        )
    if predicted_type == "nabros":
        return (
            f"Риск {risk}% (наброс): профиль потребителя в норме "
            f"({_fmt(features.get('p_ratio_to_baseline'), 2)} к базе), но просадка напряжения "
            f"фидера {_fmt(features.get('feeder_phase_u_drop_v'), 1)} В и рост дисбаланса ТП "
            f"на {_fmt(features.get('tp_imbalance_delta_pct'), 1)} п.п. "
            "Рекомендация: срочный выезд в течение 1–2 дней, осмотр фидера."
        )
    if top_factors:
        top = top_factors[0]
        return (
            f"Риск {risk}%: главный фактор — {label_ru(top['feature'])} "
            f"({_fmt(top['value'], 2)}), вклад SHAP {_fmt(top['shap'], 2)}. "
            "Рекомендация: мониторинг и повторный опрос через 24 часа."
        )
    return f"Риск {risk}%: аномалия не классифицирована по правилам. Рекомендация: мониторинг."


def enrich_with_llm(
    explanation: str,
    model: str = "llama3.1:8b",
    base_url: str = "http://localhost:11434/api/generate",
    timeout: int = 30,
) -> str:
    """Перефразирование через локальную Ollama; при любой ошибке — исходный текст."""
    prompt = (
        "Перефразируй пояснение для диспетчера энергосети, сохранив все цифры и рекомендацию. "
        f"Текст: {explanation}"
    )
    payload = json.dumps(
        {"model": model, "prompt": prompt, "stream": False}, ensure_ascii=False
    ).encode("utf-8")
    request = urllib.request.Request(
        base_url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        text = str(result.get("response", "")).strip()
        return text if len(text) >= 40 else explanation
    except Exception:
        return explanation
