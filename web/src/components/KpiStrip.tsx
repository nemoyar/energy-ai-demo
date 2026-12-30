import Hint from './Hint';

export interface KpiCard {
  label: string;
  value: string;
  sub?: string;
  tone?: 'high' | 'medium' | 'ok' | 'neutral';
  hint?: string;
}

const TONE_CLASSES: Record<NonNullable<KpiCard['tone']>, string> = {
  high: 'text-high',
  medium: 'text-medium',
  ok: 'text-ok',
  neutral: 'text-ink',
};

export default function KpiStrip({ cards }: { cards: KpiCard[] }) {
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      {cards.map((card) => (
        <div
          key={card.label}
          className="relative bg-white border border-borderline rounded-xl p-4 shadow-sm"
        >
          {card.hint && (
            <div className="absolute top-2 right-2">
              <Hint text={card.hint} />
            </div>
          )}
          <div className="text-sm text-muted pr-6">{card.label}</div>
          <div className={`text-3xl font-semibold mt-1 ${TONE_CLASSES[card.tone ?? 'neutral']}`}>
            {card.value}
          </div>
          {card.sub && <div className="text-sm text-muted mt-1">{card.sub}</div>}
        </div>
      ))}
    </div>
  );
}
