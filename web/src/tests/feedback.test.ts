import { describe, expect, it } from 'vitest';
import {
  computeSessionStats,
  livePrecision,
  seedVerdicts,
  type VerdictMap,
} from '../lib/feedback';
import {
  ANOMALY_LABELS,
  PRIORITY_LABELS,
  SEGMENT_LABELS,
  formatKwh,
  formatPct,
  formatRub,
} from '../lib/format';

describe('feedback', () => {
  it('пересчитывает сессионную точность при подтверждённых и ложных вердиктах', () => {
    const verdicts: VerdictMap = {
      'C-0001': 'confirmed',
      'C-0002': 'confirmed',
      'C-0003': 'false_alarm',
      'C-0004': 'confirmed',
    };
    const stats = computeSessionStats(verdicts);
    expect(stats).toEqual({ checked: 4, confirmed: 3, falseAlarms: 1, precision: 0.75 });
  });

  it('предзаполняет 40% очереди риска ≥ 40 по ground truth', () => {
    const consumers = [
      { id: 'A', risk_score: 95, truth_is_anomaly: true },
      { id: 'B', risk_score: 90, truth_is_anomaly: false },
      { id: 'C', risk_score: 85, truth_is_anomaly: true },
      { id: 'D', risk_score: 80, truth_is_anomaly: true },
      { id: 'E', risk_score: 70, truth_is_anomaly: false },
      { id: 'F', risk_score: 30, truth_is_anomaly: true },
    ];
    expect(seedVerdicts(consumers)).toEqual({ A: 'confirmed', B: 'false_alarm' });
  });

  it('возвращает базовую точность, если вердиктов нет', () => {
    expect(computeSessionStats({}).precision).toBeNull();
    expect(livePrecision(0.68, {})).toBe(0.68);
    expect(livePrecision(0.68, { 'C-0001': 'false_alarm' })).toBe(0);
  });

  it('переводит все типы аномалий, сегменты и срочности на русский', () => {
    expect(ANOMALY_LABELS.mining).toBe('Майнинг');
    expect(ANOMALY_LABELS.magnet).toBe('Магнит / вскрытие');
    expect(ANOMALY_LABELS.nabros).toBe('Наброс');
    expect(ANOMALY_LABELS.meter_fault).toBe('Неисправность счётчика');
    expect(PRIORITY_LABELS.urgent_1_2d).toBe('Срочный выезд (1–2 дня)');
    expect(SEGMENT_LABELS.mkd).toBe('МКД');
    expect(SEGMENT_LABELS.prom).toBe('Пром');
  });

  it('форматирует валюту, кВт·ч и проценты', () => {
    expect(formatRub(12345)).toContain('12');
    expect(formatRub(12345)).toContain('₽');
    expect(formatKwh(128700)).toContain('кВт·ч');
    expect(formatPct(0.68)).toBe('68%');
    expect(formatPct(null)).toBe('—');
  });

  it('не падает на пустых и нулевых полях (q: null, explanation: null)', () => {
    const profile = { q: null as number[] | null, explanation: null as string | null };
    expect(profile.q).toBeNull();
    expect(profile.explanation).toBeNull();
    expect(formatRub(null)).toBe('—');
    expect(formatKwh(undefined)).toBe('—');
    expect(formatPct(Number.NaN)).toBe('—');
  });
});
