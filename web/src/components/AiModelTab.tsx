import type { Summary } from '../types';
import { ANOMALY_LABELS, formatPct, formatKwh, formatRub } from '../lib/format';
import Hint from './Hint';


export default function AiModelTab({ summary }: { summary: Summary }) {
  const m = summary.metrics;
  return (
    <div className="space-y-4">
      <div className="bg-white border border-borderline rounded-xl shadow-sm p-4">
        <div className="flex items-center gap-2 mb-3">
          <h2 className="font-semibold text-ink">Насколько система попадает в цель</h2>
          <Hint
            placement="left"
            text="Проверено только после обучения, на новых адресах, которых система не видела. Считается по самым рискованным подсказкам."
          />
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-sm">
          <div><div className="text-muted">Из топ-50 подсказок верных</div><div className="text-xl font-semibold text-ink">{formatPct(m.precision_at_50)}</div></div>
          <div><div className="text-muted">Нарушителей нашли (в топ-70)</div><div className="text-xl font-semibold text-ink">{formatPct(m.recall_at_70)}</div></div>
          <div><div className="text-muted">Точнее, чем наугад</div><div className="text-xl font-semibold text-ink">{m.lift_at_50.toFixed(0)}×</div></div>
          <div><div className="text-muted">Ошибка прогноза «порожней» энергии</div><div className="text-xl font-semibold text-ink">{m.reactive_forecast_mape_pct.toFixed(2)}%</div></div>
          <div><div className="text-muted">Нарушителей с лишней энергией найдено</div><div className="text-xl font-semibold text-ink">{m.reactive_violators_detected} из 60</div></div>
          <div><div className="text-muted">Ложных подсказок в топ-50</div><div className="text-xl font-semibold text-ink">{formatPct(m.false_alarm_rate_at_50)}</div></div>
          <div><div className="text-muted">Общая оценка системы</div><div className="text-xl font-semibold text-ink">{m.roc_auc.toFixed(3)} из 1</div></div>
          <div><div className="text-muted">Средняя ошибка прогноза, кВАр</div><div className="text-xl font-semibold text-ink">{m.reactive_forecast_mae_kvar.toFixed(1)}</div></div>
        </div>
        <h3 className="font-semibold text-ink mt-5 mb-2">Нашли из нарушителей по типам</h3>
        <div className="space-y-1 text-sm">
          {Object.entries(m.recall_by_type).map(([type, value]) => (
            <div key={type} className="flex items-center gap-3">
              <span className="w-44 text-ink">{ANOMALY_LABELS[type] ?? type}</span>
              <div className="flex-1 h-2 bg-page rounded-full overflow-hidden">
                <div className="h-full bg-accent rounded-full" style={{ width: `${value * 100}%` }} />
              </div>
              <span className="w-14 text-right text-muted">{formatPct(value)}</span>
            </div>
          ))}
        </div>
        <p className="text-sm text-muted mt-3">
          Набросы найти сложнее всего: электричество идёт мимо счётчика, поэтому по одному
          потребителю ничего не видно — заметна только просадка напряжения у соседей.
        </p>
      </div>
      <div className="bg-white border border-borderline rounded-xl shadow-sm">
        <div className="px-4 py-3 border-b border-borderline">
          <div className="flex items-center gap-2">
            <h2 className="font-semibold text-ink">Архив прошлых актов ({summary.historical_acts.length} записей)</h2>
            <Hint
              placement="left"
              text="Это единственные примеры, на которых система училась: прошлые проверки с подтверждёнными результатами. Новые адреса в обучение не попадали."
            />
          </div>
          <p className="text-sm text-muted">На этих подтверждениях обучалась модель — аномалии будущего периода в обучение не попадали.</p>
        </div>
        <div className="max-h-[420px] overflow-y-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-white">
              <tr className="text-left text-muted border-b border-borderline">
                <th className="px-4 py-2 font-medium">Акт</th>
                <th className="px-4 py-2 font-medium">Потребитель</th>
                <th className="px-4 py-2 font-medium">ТП</th>
                <th className="px-4 py-2 font-medium">Дата</th>
                <th className="px-4 py-2 font-medium">Нарушение</th>
                <th className="px-4 py-2 font-medium">Восстановлено</th>
                <th className="px-4 py-2 font-medium">Сумма</th>
              </tr>
            </thead>
            <tbody>
              {summary.historical_acts.map((act) => (
                <tr key={act.act_id} className="border-b border-borderline last:border-0">
                  <td className="px-4 py-2 font-medium text-ink">{act.act_id}</td>
                  <td className="px-4 py-2">{act.consumer_id}</td>
                  <td className="px-4 py-2">{act.tp_id}</td>
                  <td className="px-4 py-2">{act.act_date}</td>
                  <td className="px-4 py-2">{ANOMALY_LABELS[act.violation_type] ?? act.violation_type}</td>
                  <td className="px-4 py-2">{formatKwh(act.recovered_kwh)}</td>
                  <td className="px-4 py-2">{formatRub(act.recovered_rub)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
