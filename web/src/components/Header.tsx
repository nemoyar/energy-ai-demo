import { Zap } from 'lucide-react';
import type { Summary } from '../types';

export type TabId = 'theft' | 'reactive' | 'ai' | 'how';

const TABS: { id: TabId; label: string }[] = [
  { id: 'theft', label: 'Хищения и выезды' },
  { id: 'reactive', label: 'Реактивная энергия и УКРМ' },
  { id: 'how', label: 'Как работает модель' },
  { id: 'ai', label: 'Расчёты и обучение' },
];

interface HeaderProps {
  summary: Summary;
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
}

export default function Header({ summary, activeTab, onTabChange }: HeaderProps) {
  return (
    <header className="bg-white border-b border-borderline">
      <div className="max-w-[1440px] mx-auto px-6 py-4 flex flex-wrap items-center gap-4 justify-between">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-accent flex items-center justify-center text-white">
            <Zap size={22} />
          </div>
          <div>
            <h1 className="text-lg font-semibold leading-tight text-ink">
              ИИ-аналитика потерь и реактивной энергии
            </h1>
            <p className="text-sm text-muted">
              {summary.company_sales} · {summary.company_grid} · Пилотный контур (
              {summary.kpis.total_substations} ТП, {summary.kpis.total_consumers.toLocaleString('ru-RU')} точек)
            </p>
          </div>
        </div>
        <nav className="flex gap-1 bg-page rounded-lg p-1 border border-borderline">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              onClick={() => onTabChange(tab.id)}
              className={`px-4 py-2 rounded-md text-sm font-medium transition-colors ${
                activeTab === tab.id
                  ? 'bg-white text-accent shadow-sm border border-borderline'
                  : 'text-muted hover:text-ink'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
      </div>
    </header>
  );
}
