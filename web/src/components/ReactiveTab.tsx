import { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import type { Consumer, Summary } from '../types';
import { SEGMENT_LABELS, formatRub } from '../lib/format';
import Hint from './Hint';
import KpiStrip from './KpiStrip';

interface ReactiveTabProps {
  summary: Summary;
  onSelectConsumer: (consumer: Consumer) => void;
}

export default function ReactiveTab({ summary, onSelectConsumer }: ReactiveTabProps) {
  const chartRef = useRef<HTMLDivElement>(null);
  const [tpId, setTpId] = useState<string>('');
  const [violatorsOnly, setViolatorsOnly] = useState(true);
  const [segment, setSegment] = useState<string>('all');

  const tpOptions = useMemo(
    () => [...new Set(summary.reactive_forecast.map((p) => p.tp_id))],
    [summary.reactive_forecast],
  );
  const activeTp = tpId || tpOptions[0] || '';
  const forecast = useMemo(
    () => summary.reactive_forecast.filter((p) => p.tp_id === activeTp),
    [summary.reactive_forecast, activeTp],
  );

  useEffect(() => {
    if (!chartRef.current || forecast.length === 0) return;
    const chart = echarts.init(chartRef.current);
    chart.setOption({
      tooltip: { trigger: 'axis' },
      legend: { top: 0 },
      grid: { left: 48, right: 56, top: 36, bottom: 28 },
      xAxis: {
        type: 'category',
        data: forecast.map((p) => p.timestamp.slice(11)),
        axisLabel: { interval: 5 },
      },
      yAxis: [
        { type: 'value', name: 'кВАр', position: 'left' },
        { type: 'value', name: 'ступень УКРМ, кВАр', position: 'right' },
      ],
      series: [
        {
          name: 'Q факт',
          type: 'line',
          smooth: true,
          data: forecast.map((p) => p.q_actual_kvar),
          itemStyle: { color: '#1D4ED8' },
        },
        {
          name: 'Q ML-прогноз',
          type: 'line',
          smooth: true,
          symbol: 'none',
          lineStyle: { type: 'dashed', color: '#D97706' },
          data: forecast.map((p) => p.q_forecast_kvar),
        },
        {
          name: 'Рекомендуемая ступень УКРМ',
          type: 'bar',
          yAxisIndex: 1,
          itemStyle: { color: '#059669', opacity: 0.55 },
          data: forecast.map((p) => p.ukrm_step_recommended_kvar),
        },
      ],
    });
    const onResize = () => chart.resize();
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      chart.dispose();
    };
  }, [forecast]);

  const rows = summary.reactive.filter(
    (r) => (!violatorsOnly || r.is_violator) && (segment === 'all' || r.segment === segment),
  );
  const byId = useMemo(
    () => new Map(summary.consumers.map((c) => [c.id, c])),
    [summary.consumers],
  );

  return (
    <div className="space-y-4">
      <KpiStrip
        cards={[
          {
            label: 'Лишняя «порожняя» энергия',
            value: `${summary.kpis.reactive_violators_count} из 400`,
            sub: 'бизнес и пром',
            tone: 'high',
            hint: 'Потребители, у которых «порожней» энергии больше, чем позволяет договор. Считается по рабочим часам за последние 30 дней.',
          },
          {
            label: 'Что поставить (УКРМ)',
            value: `${summary.kpis.ukrm_total_kvar.toLocaleString('ru-RU')} кВАр`,
            sub: `Стоимость: ${formatRub(summary.kpis.ukrm_total_capex_rub)}`,
            hint: 'Общий объём устройств, которые убирают «порожнюю» энергию. Для каждого нарушителя посчитан отдельно и округлён до стандартной мощности.',
          },
          {
            label: 'Экономия',
            value: formatRub(summary.kpis.ukrm_total_savings_rub_year),
            sub: 'в год',
            tone: 'ok',
            hint: 'Меньше потерь в проводах и отмена надбавки к тарифу за лишнюю энергию. Прикидка для демо, не точный расчёт.',
          },
          {
            label: 'Когда окупятся установки',
            value: `${summary.kpis.ukrm_avg_payback_months.toFixed(1)} мес`,
            sub: 'в среднем по нарушителям',
            hint: 'Сколько лет/месяцев экономия вернёт вложенные деньги. Прикидка для демо.',
          },
        ]}
      />
      <div className="bg-white border border-borderline rounded-xl shadow-sm p-4">
        <div className="flex flex-wrap items-center gap-3 mb-3">
          <h2 className="font-semibold text-ink">Прогноз на завтра и управление УКРМ</h2>
          <Hint
            placement="left"
            text="График строится для одной выбранной подстанции (выпадающий список справа). Система смотрит, сколько «порожней» энергии было вчера, неделю назад и в этот же час, и предсказывает завтра. Зелёные столбики — подсказка диспетчеру, какую мощность установок включить на этой подстанции."
          />
          <select
            value={activeTp}
            onChange={(e) => setTpId(e.target.value)}
            className="ml-auto border border-borderline rounded-md px-2 py-1.5 text-sm"
          >
            {tpOptions.map((tp) => (
              <option key={tp} value={tp}>{tp}</option>
            ))}
          </select>
        </div>
        <div ref={chartRef} className="h-[340px] w-full" />
        <p className="text-sm text-muted mt-3">
          График — только для выбранной подстанции. УКРМ ставится не «на все сразу», а у
          конкретного абонента из таблицы ниже: зелёные столбики подсказывают диспетчеру,
          на какую мощность переключать установки на этой подстанции в каждый час.
        </p>
      </div>
      <div className="bg-white border border-borderline rounded-xl shadow-sm">
        <div className="px-4 py-3 border-b border-borderline flex flex-wrap items-center gap-3">
          <h2 className="font-semibold text-ink">Реестр нарушителей и расчёт УКРМ</h2>
          <Hint
            placement="left"
            text="Посчитано по последним 30 дням. Клик по строке открывает профиль потребителя: графики и причины оценки."
          />
          <label className="inline-flex items-center gap-2 text-sm ml-auto">
            <input type="checkbox" checked={violatorsOnly} onChange={(e) => setViolatorsOnly(e.target.checked)} />
            Только нарушители
          </label>
          <select
            value={segment}
            onChange={(e) => setSegment(e.target.value)}
            className="border border-borderline rounded-md px-2 py-1.5 text-sm"
          >
            <option value="all">МСБ и пром</option>
            {Object.entries(SEGMENT_LABELS).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-muted border-b border-borderline">
                <th className="px-4 py-2 font-medium">Потребитель</th>
                <th className="px-4 py-2 font-medium">Сегмент / кВ</th>
                <th className="px-4 py-2 font-medium">«Порожняя» энергия: факт / норма</th>
                <th className="px-4 py-2 font-medium">Часов с низким напряжением</th>
                <th className="px-4 py-2 font-medium">
                  <span className="inline-flex items-center gap-1">УКРМ, кВАр
                    <Hint placement="left" text="Мощность установки для этого абонента: посчитана по превышению «порожней» энергии и округлена вверх до стандартной ступени (10, 25, 50, 100, 150, 200, 300 кВАр)." />
                  </span>
                </th>
                <th className="px-4 py-2 font-medium">
                  <span className="inline-flex items-center gap-1">CAPEX
                    <Hint placement="left" text="Стоимость установки для этого абонента: мощность УКРМ × цена за кВАр + монтаж. Цена: 3 500 ₽/кВАр для 0,4 кВ и 5 500 ₽/кВАр для 10 кВ, монтаж — 45 000 ₽." />
                  </span>
                </th>
                <th className="px-4 py-2 font-medium">
                  <span className="inline-flex items-center gap-1">Экономия / год
                    <Hint placement="left" text="Меньше потерь в проводах плюс отмена надбавки за лишнюю энергию. Прикидка для демо, тариф передачи — 1,6 ₽/кВт·ч." />
                  </span>
                </th>
                <th className="px-4 py-2 font-medium">
                  <span className="inline-flex items-center gap-1">Окупаемость
                    <Hint placement="left" text="CAPEX, делённый на годовую экономию: через сколько месяцев установка окупится. Прикидка для демо." />
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr
                  key={row.id}
                  onClick={() => {
                    const consumer = byId.get(row.id);
                    if (consumer) onSelectConsumer(consumer);
                  }}
                  className="border-b border-borderline last:border-0 hover:bg-page cursor-pointer"
                >
                  <td className="px-4 py-2">
                    <div className="font-medium text-ink">{row.id}</div>
                    <div className="text-muted text-xs">{row.name} · {row.address}</div>
                  </td>
                  <td className="px-4 py-2">{SEGMENT_LABELS[row.segment]} / {row.voltage_kv}</td>
                  <td className="px-4 py-2">
                    <span className={row.is_violator ? 'text-high font-semibold' : 'text-ink'}>
                      {row.tan_phi_fact.toFixed(2)}
                    </span>{' '}
                    / {row.tan_phi_limit.toFixed(2)}
                  </td>
                  <td className="px-4 py-2">{row.voltage_below_gost_hours.toFixed(1)}</td>
                  <td className="px-4 py-2">{row.ukrm_kvar > 0 ? row.ukrm_kvar : '—'}</td>
                  <td className="px-4 py-2">{row.ukrm_capex_rub > 0 ? formatRub(row.ukrm_capex_rub) : '—'}</td>
                  <td className="px-4 py-2">{row.savings_rub_year > 0 ? formatRub(row.savings_rub_year) : '—'}</td>
                  <td className="px-4 py-2">{row.payback_months > 0 ? `${row.payback_months.toFixed(1)} мес` : '—'}</td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr><td colSpan={8} className="px-4 py-6 text-center text-muted">Нарушителей не найдено</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
