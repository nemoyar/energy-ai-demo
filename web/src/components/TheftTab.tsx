import { useMemo, useState } from 'react';
import { Check, RotateCcw, Search, X } from 'lucide-react';
import type { Consumer, Summary } from '../types';
import type { VerdictMap } from '../lib/feedback';
import { clearVerdicts, computeSessionStats, livePrecision } from '../lib/feedback';
import {
  ANOMALY_LABELS,
  PRIORITY_LABELS,
  RISK_COLORS,
  SEGMENT_LABELS,
  formatPct,
  formatRub,
  riskTone,
} from '../lib/format';
import KpiStrip from './KpiStrip';
import MapView from './MapView';

const PAGE_SIZE = 20;

interface TheftTabProps {
  summary: Summary;
  verdicts: VerdictMap;
  onVerdictsChange: (verdicts: VerdictMap) => void;
  onSelectConsumer: (consumer: Consumer) => void;
}

export default function TheftTab({
  summary,
  verdicts,
  onVerdictsChange,
  onSelectConsumer,
}: TheftTabProps) {
  const [selectedTp, setSelectedTp] = useState<string | null>(null);
  const [legalType, setLegalType] = useState<'all' | 'physical' | 'legal'>('all');
  const [segment, setSegment] = useState<string>('all');
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);

  const legalTypeOf = (consumer: Consumer): 'physical' | 'legal' =>
    consumer.segment === 'mkd' || consumer.segment === 'izhs' ? 'physical' : 'legal';

  const stats = computeSessionStats(verdicts);
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return summary.consumers
      .filter((c) => (selectedTp === null || c.tp_id === selectedTp))
      .filter((c) => legalType === 'all' || legalTypeOf(c) === legalType)
      .filter((c) => segment === 'all' || c.segment === segment)
      .filter((c) => typeFilter === 'all' || c.predicted_type === typeFilter)
      .filter(
        (c) =>
          !needle ||
          c.id.toLowerCase().includes(needle) ||
          c.address.toLowerCase().includes(needle) ||
          c.name.toLowerCase().includes(needle),
      )
      .sort((a, b) => b.risk_score - a.risk_score);
  }, [summary.consumers, selectedTp, legalType, segment, typeFilter, query]);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, pages);
  const rows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);
  const highRiskByTp = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const consumer of filtered) {
      if (consumer.risk_score >= 70) counts[consumer.tp_id] = (counts[consumer.tp_id] ?? 0) + 1;
    }
    return counts;
  }, [filtered]);

  const highRiskLoss = summary.consumers
    .filter((c) => c.risk_score >= 70)
    .reduce((sum, c) => sum + c.monthly_loss_rub, 0);

  return (
    <div className="space-y-4">
      <KpiStrip
        cards={[
          {
            label: 'Высокий риск',
            value: String(summary.kpis.high_risk_count),
            sub: `Потери: ${formatRub(highRiskLoss)}/мес`,
            tone: 'high',
            hint: 'Адреса, где система почти уверена: нагрузка, события счётчика или соседи говорят о хищении или неисправности. Данные — учебный пример.',
          },
          {
            label: 'Точность подсказок',
            value: formatPct(livePrecision(summary.kpis.ml_precision_at_50, verdicts)),
            sub:
              stats.checked > 0
                ? `Проверено: ${stats.confirmed} подтверждено, ${stats.falseAlarms} ошибочных`
                : `Из 50 лучших подсказок — ${Math.round(summary.kpis.ml_precision_at_50 * 50)} верных · в ${summary.kpis.ml_lift_at_50.toFixed(0)} раза точнее случайного обхода`,
            hint: 'Из 50 адресов с самым высоким риском сколько действительно нарушителей. После отметок в боковой панели число пересчитывается по проверенным адресам.',
          },
          {
            label: 'Средний риск',
            value: String(summary.kpis.medium_risk_count),
            sub: 'Наблюдение, без срочного выезда',
            hint: 'Адреса с оценкой 40–69: риск есть, но не критичный. Проверяют после высокого риска.',
          },
        ]}
      />
      <div className="flex items-center gap-3">
        <button
          onClick={() => onVerdictsChange(clearVerdicts())}
          className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink border border-borderline bg-white rounded-md px-3 py-1.5"
        >
          <RotateCcw size={14} /> Сбросить вердикты
        </button>
        <span className="text-sm text-muted">
          Проверено: {stats.checked} точек
        </span>
      </div>
      <div className="grid grid-cols-12 gap-4 items-start">
        <div className="col-span-12 lg:col-span-5">
          <MapView
            substations={summary.substations}
            selectedTp={selectedTp}
            onSelect={setSelectedTp}
            highRiskByTp={highRiskByTp}
            filterSummary={`${filtered.length} адресов по фильтрам · ${Object.values(highRiskByTp).reduce((a, b) => a + b, 0)} высокого риска`}
          />
        </div>
        <div className="col-span-12 lg:col-span-7 bg-white border border-borderline rounded-xl shadow-sm">
          <div className="px-4 py-3 border-b border-borderline flex flex-wrap items-center gap-2">
            <h2 className="font-semibold text-ink mr-2">Очередь выездов</h2>
            <select
              value={legalType}
              onChange={(e) => { setLegalType(e.target.value as 'all' | 'physical' | 'legal'); setPage(1); }}
              className="border border-borderline rounded-md px-2 py-1.5 text-sm"
              aria-label="Физлица и юрлица"
            >
              <option value="all">Физлица и юрлица</option>
              <option value="physical">Только физлица (МКД, ИЖС)</option>
              <option value="legal">Только юрлица (МСБ, пром)</option>
            </select>
            <select
              value={segment}
              onChange={(e) => { setSegment(e.target.value); setPage(1); }}
              className="border border-borderline rounded-md px-2 py-1.5 text-sm"
            >
              <option value="all">Все сегменты</option>
              {Object.entries(SEGMENT_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
            <select
              value={typeFilter}
              onChange={(e) => { setTypeFilter(e.target.value); setPage(1); }}
              className="border border-borderline rounded-md px-2 py-1.5 text-sm"
            >
              <option value="all">Все типы риска</option>
              {Object.entries(ANOMALY_LABELS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
            <label className="relative flex-1 min-w-[180px]">
              <Search size={15} className="absolute left-2.5 top-2.5 text-muted" />
              <input
                value={query}
                onChange={(e) => { setQuery(e.target.value); setPage(1); }}
                placeholder="Поиск по адресу или ID"
                className="w-full border border-borderline rounded-md pl-8 pr-3 py-1.5 text-sm"
              />
            </label>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-muted border-b border-borderline">
                  <th className="px-4 py-2 font-medium">Потребитель</th>
                  <th className="px-4 py-2 font-medium">Риск</th>
                  <th className="px-4 py-2 font-medium">Тип и срочность</th>
                  <th className="px-4 py-2 font-medium">Потери, ₽/мес</th>
                  <th className="px-4 py-2 font-medium">Статус проверки</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((consumer) => (
                  <tr
                    key={consumer.id}
                    onClick={() => onSelectConsumer(consumer)}
                    className="border-b border-borderline last:border-0 hover:bg-page cursor-pointer"
                  >
                    <td className="px-4 py-2">
                      <div className="font-medium text-ink">{consumer.id}</div>
                      <div className="text-muted text-xs">{consumer.address} · {SEGMENT_LABELS[consumer.segment]}</div>
                    </td>
                    <td className="px-4 py-2">
                      <span
                        className="inline-block px-2 py-0.5 rounded-md text-white text-xs font-semibold"
                        style={{ backgroundColor: RISK_COLORS[riskTone(consumer.risk_score)] }}
                      >
                        {consumer.risk_score.toFixed(0)}
                      </span>
                    </td>
                    <td className="px-4 py-2">
                      <div className="text-ink">{ANOMALY_LABELS[consumer.predicted_type] ?? consumer.predicted_type}</div>
                      <div className="text-muted text-xs">{PRIORITY_LABELS[consumer.priority] ?? consumer.priority}</div>
                    </td>
                    <td className="px-4 py-2 text-ink">{formatRub(consumer.monthly_loss_rub)}/мес</td>
                    <td className="px-4 py-2">
                      {verdicts[consumer.id] === 'confirmed' ? (
                        <span className="inline-flex items-center gap-1 text-ok"><Check size={15} /> Подтверждено</span>
                      ) : verdicts[consumer.id] === 'false_alarm' ? (
                        <span className="inline-flex items-center gap-1 text-high"><X size={15} /> Ложная</span>
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                  </tr>
                ))}
                {rows.length === 0 && (
                  <tr><td colSpan={5} className="px-4 py-6 text-center text-muted">Ничего не найдено</td></tr>
                )}
              </tbody>
            </table>
          </div>
          <div className="px-4 py-3 flex items-center justify-between text-sm">
            <span className="text-muted">Показано {rows.length} из {filtered.length}</span>
            <div className="flex gap-2">
              <button disabled={safePage <= 1} onClick={() => setPage(safePage - 1)} className="border border-borderline rounded-md px-3 py-1 disabled:opacity-40">Назад</button>
              <span className="py-1">{safePage} / {pages}</span>
              <button disabled={safePage >= pages} onClick={() => setPage(safePage + 1)} className="border border-borderline rounded-md px-3 py-1 disabled:opacity-40">Вперёд</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
