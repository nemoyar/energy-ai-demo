export type Verdict = 'confirmed' | 'false_alarm';

export type VerdictMap = Record<string, Verdict>;

const STORAGE_KEY = 'hil_verdicts';
export const SEED_FLAG_KEY = 'hil_seeded_v1';

export interface SeedableConsumer {
  id: string;
  risk_score: number;
  truth_is_anomaly: boolean;
}

/** Предзаполненные вердикты на долю (по умолчанию 40%) очереди риска ≥ 40 по ground truth. */
export function seedVerdicts(
  consumers: SeedableConsumer[],
  fraction = 0.4,
  minRisk = 40,
): VerdictMap {
  const eligible = [...consumers]
    .filter((c) => c.risk_score >= minRisk)
    .sort((a, b) => b.risk_score - a.risk_score);
  const take = Math.ceil(fraction * eligible.length);
  return Object.fromEntries(
    eligible.slice(0, take).map((c) => [c.id, c.truth_is_anomaly ? 'confirmed' : 'false_alarm']),
  );
}

export function hasSeeded(): boolean {
  try {
    return localStorage.getItem(SEED_FLAG_KEY) === '1';
  } catch {
    return false;
  }
}

export function markSeeded(): void {
  try {
    localStorage.setItem(SEED_FLAG_KEY, '1');
  } catch {
    // localStorage недоступен — сессия просто не сохранится между перезагрузками
  }
}

export function loadVerdicts(): VerdictMap {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== 'object' || parsed === null) return {};
    return Object.fromEntries(
      Object.entries(parsed).filter(
        ([, value]) => value === 'confirmed' || value === 'false_alarm',
      ),
    );
  } catch {
    return {};
  }
}

export function saveVerdict(consumerId: string, verdict: Verdict): VerdictMap {
  const next = { ...loadVerdicts(), [consumerId]: verdict };
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
  } catch {
    // localStorage недоступен (приватный режим) — работаем только в памяти сессии.
  }
  return next;
}

export function clearVerdicts(): VerdictMap {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // игнорируем недоступность localStorage
  }
  return {};
}

export interface SessionStats {
  checked: number;
  confirmed: number;
  falseAlarms: number;
  precision: number | null;
}

export function computeSessionStats(verdicts: VerdictMap): SessionStats {
  const values = Object.values(verdicts);
  const confirmed = values.filter((v) => v === 'confirmed').length;
  const falseAlarms = values.filter((v) => v === 'false_alarm').length;
  return {
    checked: values.length,
    confirmed,
    falseAlarms,
    precision: values.length > 0 ? confirmed / values.length : null,
  };
}

/** Живая точность KPI: точность сессии, если есть вердикты, иначе базовая из метрик. */
export function livePrecision(basePrecision: number, verdicts: VerdictMap): number {
  const stats = computeSessionStats(verdicts);
  return stats.precision ?? basePrecision;
}
