const rubFormatter = new Intl.NumberFormat('ru-RU', {
  style: 'currency',
  currency: 'RUB',
  maximumFractionDigits: 0,
});
const numberFormatter = new Intl.NumberFormat('ru-RU');

export function formatRub(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return rubFormatter.format(value);
}

export function formatKwh(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${numberFormatter.format(Math.round(value))} кВт·ч`;
}

export function formatPct(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value.replace('T', ' '));
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const ANOMALY_LABELS: Record<string, string> = {
  normal: 'Норма',
  mining: 'Майнинг',
  magnet: 'Магнит / вскрытие',
  nabros: 'Наброс',
  meter_fault: 'Неисправность счётчика',
  other_anomaly: 'Другая аномалия',
  reactive_violation: 'Превышение tan φ',
};

export const SEGMENT_LABELS: Record<string, string> = {
  mkd: 'МКД',
  izhs: 'ИЖС',
  msb: 'МСБ',
  prom: 'Пром',
};

export const PRIORITY_LABELS: Record<string, string> = {
  urgent_1_2d: 'Срочный выезд (1–2 дня)',
  planned_3d: 'Проверка (до 3 раб. дней)',
  recalc: 'Перерасчёт',
  monitor: 'Мониторинг',
};

export function riskTone(riskScore: number): 'high' | 'medium' | 'ok' {
  if (riskScore >= 70) return 'high';
  if (riskScore >= 40) return 'medium';
  return 'ok';
}

export const RISK_COLORS = {
  high: '#DC2626',
  medium: '#D97706',
  ok: '#059669',
} as const;
