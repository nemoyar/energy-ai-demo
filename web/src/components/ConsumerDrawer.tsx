import { useEffect, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { Eye, ThumbsDown, ThumbsUp, X } from 'lucide-react';
import Hint from './Hint';
import type { Consumer, TpProfileFile } from '../types';
import type { Verdict, VerdictMap } from '../lib/feedback';
import { saveVerdict } from '../lib/feedback';
import {
  ANOMALY_LABELS,
  PRIORITY_LABELS,
  RISK_COLORS,
  SEGMENT_LABELS,
  formatRub,
  riskTone,
} from '../lib/format';

const profileCache = new Map<string, TpProfileFile>();

interface ConsumerDrawerProps {
  consumer: Consumer;
  verdicts: VerdictMap;
  onVerdict: (next: VerdictMap) => void;
  onClose: () => void;
}

export default function ConsumerDrawer({
  consumer,
  verdicts,
  onVerdict,
  onClose,
}: ConsumerDrawerProps) {
  const [profile, setProfile] = useState<TpProfileFile | null>(null);
  const [loading, setLoading] = useState(true);
  const [periodDays, setPeriodDays] = useState<14 | 60>(60);
  const [showQ, setShowQ] = useState(false);
  const [showTruth, setShowTruth] = useState(false);
  const shapRef = useRef<HTMLDivElement>(null);
  const powerRef = useRef<HTMLDivElement>(null);
  const voltageRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setProfile(null);
    setShowTruth(false);
    const cached = profileCache.get(consumer.tp_id);
    if (cached) {
      setProfile(cached);
      setLoading(false);
      return;
    }
    fetch(`${import.meta.env.BASE_URL}data/profiles/${consumer.tp_id}.json`)
      .then((response) => response.json() as Promise<TpProfileFile>)
      .then((data) => {
        profileCache.set(consumer.tp_id, data);
        if (!cancelled) {
          setProfile(data);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [consumer.tp_id]);

  const data = profile?.consumers[consumer.id];

  useEffect(() => {
    if (!shapRef.current || consumer.top_factors.length === 0) return;
    const chart = echarts.init(shapRef.current);
    const factors = [...consumer.top_factors].sort((a, b) => (b.shap ?? 0) - (a.shap ?? 0));
    chart.setOption({
      grid: { left: 200, right: 24, top: 8, bottom: 8 },
      xAxis: { type: 'value' },
      yAxis: {
        type: 'category',
        inverse: true,
        data: factors.map((f) => f.label_ru),
        axisLabel: { width: 186, overflow: 'break', fontSize: 11, lineHeight: 14 },
      },
      series: [
        {
          type: 'bar',
          data: factors.map((f) => ({
            value: f.shap ?? 0,
            itemStyle: { color: (f.shap ?? 0) >= 0 ? '#DC2626' : '#059669' },
          })),
        },
      ],
    });
    return () => chart.dispose();
  }, [consumer]);

  useEffect(() => {
    if (!data || !profile) return;
    const start = periodDays === 14 ? Math.max(0, data.p.length - 24 * 14) : 0;
    const labels = profile.timestamps.slice(start);
    const series: echarts.EChartsOption['series'] = [
      {
        name: 'P, кВт',
        type: 'line',
        showSymbol: false,
        data: data.p.slice(start),
        itemStyle: { color: '#1D4ED8' },
        markPoint: {
          symbol: 'pin',
          symbolSize: 36,
          itemStyle: { color: '#DC2626' },
          data: data.events
            .filter((event) => {
              const index = profile.timestamps.indexOf(event.ts);
              return index >= start;
            })
            .map((event) => ({
              name: event.type,
              coord: [event.ts.slice(11), data.p[profile.timestamps.indexOf(event.ts)]],
            })),
        },
      },
      {
        name: 'T, °C',
        type: 'line',
        yAxisIndex: 1,
        showSymbol: false,
        data: profile.weather_temp.slice(start),
        itemStyle: { color: '#F59E0B' },
        lineStyle: { type: 'dashed' },
      },
    ];
    if (showQ && data.q) {
      series.push({
        name: 'Q, кВАр',
        type: 'line',
        showSymbol: false,
        data: data.q.slice(start),
        itemStyle: { color: '#059669' },
      });
    }
    if (powerRef.current) {
      const chart = echarts.init(powerRef.current);
      chart.setOption({
        tooltip: { trigger: 'axis' },
        legend: { top: 0 },
        grid: { left: 48, right: 48, top: 32, bottom: 28 },
        xAxis: { type: 'category', data: labels, axisLabel: { interval: 47 } },
        yAxis: [
          { type: 'value', name: 'кВт' },
          { type: 'value', name: '°C', position: 'right' },
        ],
        series,
      });
      chart.dispose;
    }
    if (voltageRef.current) {
      const chart = echarts.init(voltageRef.current);
      chart.setOption({
        tooltip: { trigger: 'axis' },
        grid: { left: 48, right: 24, top: 12, bottom: 28 },
        xAxis: { type: 'category', data: labels, axisLabel: { interval: 47 } },
        yAxis: { type: 'value', min: 190, max: 250, name: 'В' },
        series: [
          {
            name: 'U min, В',
            type: 'line',
            showSymbol: false,
            data: data.u.slice(start),
            itemStyle: { color: '#1D4ED8' },
            markLine: {
              silent: true,
              symbol: 'none',
              lineStyle: { type: 'dashed', color: '#DC2626' },
              label: { formatter: 'ГОСТ 207 В', color: '#DC2626' },
              data: [{ yAxis: 207 }],
            },
          },
        ],
      });
    }
    return () => {
      powerRef.current && echarts.getInstanceByDom(powerRef.current)?.dispose();
      voltageRef.current && echarts.getInstanceByDom(voltageRef.current)?.dispose();
    };
  }, [data, profile, periodDays, showQ]);

  const handleVerdict = (verdict: Verdict) => {
    onVerdict(saveVerdict(consumer.id, verdict));
  };

  const tone = riskTone(consumer.risk_score);
  return (
    <div className="fixed inset-0 z-40">
      <div className="absolute inset-0 bg-slate-900/40" onClick={onClose} />
      <aside className="absolute right-0 top-0 h-full w-full max-w-[680px] bg-white shadow-2xl overflow-y-auto">
        <div className="sticky top-0 bg-white border-b border-borderline px-5 py-4 flex items-start justify-between z-10">
          <div>
            <h2 className="font-semibold text-ink text-lg">
              {consumer.id} · {SEGMENT_LABELS[consumer.segment]}
            </h2>
            <p className="text-sm text-muted">
              {consumer.name} · {consumer.address} · {consumer.tp_id}, фидер {consumer.feeder_id}
            </p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-md hover:bg-page" aria-label="Закрыть">
            <X size={20} />
          </button>
        </div>
        <div className="p-5 space-y-5">
          <section>
            <div className="flex items-center gap-2 mb-2">
              <h3 className="font-semibold text-ink">Вердикт ИИ</h3>
              <Hint
                placement="left"
                text="Оценка от 0 до 100: чем выше, тем сильнее признаки говорят о хищении или неисправности. Тип и срочность — по тому, что именно нашли: ночная полка, падение нагрузки, событие счётчика, просадка у соседей."
              />
            </div>
            <div className="flex items-center gap-3">
              <span
                className="px-3 py-1 rounded-lg text-white font-semibold text-lg"
                style={{ backgroundColor: RISK_COLORS[tone] }}
              >
                {consumer.risk_score.toFixed(0)}
              </span>
              <div>
                <div className="font-medium text-ink">{ANOMALY_LABELS[consumer.predicted_type]}</div>
                <div className="text-sm text-muted">{PRIORITY_LABELS[consumer.priority]}</div>
              </div>
            </div>
            {consumer.explanation && (
              <p className="text-sm text-ink bg-page border border-borderline rounded-lg p-3 mt-3">
                {consumer.explanation}
              </p>
            )}
            <p className="text-sm text-muted mt-2">
              Система смотрела профиль нагрузки, события счётчика и соседей по фидеру.
              Потери при подтверждении: {formatRub(consumer.monthly_loss_rub)}/мес
            </p>
          </section>
          <section className="border border-borderline rounded-xl p-4">
            <div className="flex items-center gap-2 mb-2">
              <h3 className="font-semibold text-ink">Вердикт обходчика (Human-in-the-Loop)</h3>
              <Hint
                placement="left"
                text="Отметка запоминается в браузере и меняет точность в верхней плашке. Кнопка сверки показывает, что было на самом деле в учебном примере."
              />
            </div>
            {verdicts[consumer.id] ? (
              <p className="text-sm text-ink">
                Уже отмечено: {verdicts[consumer.id] === 'confirmed' ? 'подтверждено' : 'ложная тревога'}
              </p>
            ) : null}
            <div className="flex flex-wrap gap-2 mt-2">
              <button
                onClick={() => handleVerdict('confirmed')}
                className="inline-flex items-center gap-1.5 bg-ok text-white rounded-md px-3 py-2 text-sm font-medium"
              >
                <ThumbsUp size={15} /> Подтвердить выезд (ИИ прав)
              </button>
              <button
                onClick={() => handleVerdict('false_alarm')}
                className="inline-flex items-center gap-1.5 bg-high text-white rounded-md px-3 py-2 text-sm font-medium"
              >
                <ThumbsDown size={15} /> Ложная тревога
              </button>
            </div>
            <button
              onClick={() => setShowTruth((value) => !value)}
              className="inline-flex items-center gap-1 text-sm text-accent mt-3 hover:underline"
            >
              <Eye size={14} /> {showTruth ? 'Скрыть сверку' : 'Сверка с фактом проверки'}
            </button>
            {showTruth && (
              <p className="text-sm mt-2 bg-page border border-borderline rounded-md px-3 py-2 text-ink">
                {consumer.truth_is_anomaly
                  ? 'Факт проверки: аномалия подтвердилась — система угадала.'
                  : 'Факт проверки: аномалии не было — ложная тревога.'}
              </p>
            )}
          </section>
          <section>
            <div className="flex items-center gap-2 mb-2">
              <h3 className="font-semibold text-ink">Почему ИИ так решил (SHAP)</h3>
              <Hint
                placement="left"
                text="Четыре главные причины оценки: красное — делает риск выше, зелёное — ниже. Рядом показано, какое значение у этого признака."
              />
            </div>
            <div ref={shapRef} className="h-[180px] w-full" />
          </section>
          <section>
            <div className="flex items-center gap-3 mb-2">
              <h3 className="font-semibold text-ink">График профиля</h3>
              <Hint
                placement="left"
                text="Нагрузка по часам за 60 дней, пунктиром — температура, внизу — напряжение с красной линией нормы 207 В. «Порожняя» энергия есть только у бизнеса и пром — у населения её не считают. Красные пины — события счётчика."
              />
              <div className="flex gap-1 ml-auto">
                {([14, 60] as const).map((days) => (
                  <button
                    key={days}
                    onClick={() => setPeriodDays(days)}
                    className={`px-3 py-1 rounded-md text-sm border ${
                      periodDays === days ? 'bg-accent text-white border-accent' : 'border-borderline text-muted'
                    }`}
                  >
                    {days} дней
                  </button>
                ))}
                {data?.q && (
                  <button
                    onClick={() => setShowQ((value) => !value)}
                    className={`px-3 py-1 rounded-md text-sm border ${
                      showQ ? 'bg-ok text-white border-ok' : 'border-borderline text-muted'
                    }`}
                  >
                    Q
                  </button>
                )}
              </div>
            </div>
            {loading || !data ? (
              <p className="text-sm text-muted">Загрузка профиля ТП…</p>
            ) : (
              <>
                <div ref={powerRef} className="h-[280px] w-full" />
                <div ref={voltageRef} className="h-[240px] w-full mt-3" />
                {data.events.length > 0 && (
                  <p className="text-sm text-muted mt-2">
                    События счётчика: {data.events.map((e) => `${e.type} · ${e.ts.slice(0, 16)}`).join('; ')}
                  </p>
                )}
              </>
            )}
          </section>
        </div>
      </aside>
    </div>
  );
}
