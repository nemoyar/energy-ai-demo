import { useEffect, useState } from 'react';
import type { Consumer, Summary } from './types';
import type { VerdictMap } from './lib/feedback';
import { hasSeeded, loadVerdicts, markSeeded, seedVerdicts } from './lib/feedback';
import Header, { type TabId } from './components/Header';
import TheftTab from './components/TheftTab';
import ReactiveTab from './components/ReactiveTab';
import AiModelTab from './components/AiModelTab';
import ConsumerDrawer from './components/ConsumerDrawer';
import ModelHowTab from './components/ModelHowTab';

export default function App() {
  const [summary, setSummary] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<TabId>('theft');
  const [selected, setSelected] = useState<Consumer | null>(null);
  const [verdicts, setVerdicts] = useState<VerdictMap>(() => loadVerdicts());

  useEffect(() => {
    fetch(`${import.meta.env.BASE_URL}data/summary.json`)
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<Summary>;
      })
      .then((data) => {
        setSummary(data);
        if (!hasSeeded()) {
          // Демо: часть проверок уже «сделана» — по ground truth, чтобы было видно работу.
          setVerdicts(seedVerdicts(data.consumers));
          markSeeded();
        }
      })
      .catch(() => setError('Не удалось загрузить data/summary.json. Сначала выполните Этап 4 (run_stage4.py).'));
  }, []);

  if (error) {
    return <main className="min-h-screen bg-page flex items-center justify-center p-6 text-ink">{error}</main>;
  }
  if (!summary) {
    return <main className="min-h-screen bg-page flex items-center justify-center text-muted">Загрузка данных…</main>;
  }

  return (
    <div className="min-h-screen bg-page">
      <Header summary={summary} activeTab={activeTab} onTabChange={setActiveTab} />
      <main className="max-w-[1440px] mx-auto px-6 py-5">
        {activeTab === 'theft' && (
          <TheftTab
            summary={summary}
            verdicts={verdicts}
            onVerdictsChange={setVerdicts}
            onSelectConsumer={setSelected}
          />
        )}
        {activeTab === 'reactive' && (
          <ReactiveTab summary={summary} onSelectConsumer={setSelected} />
        )}
        {activeTab === 'ai' && <AiModelTab summary={summary} />}
        {activeTab === 'how' && <ModelHowTab summary={summary} />}
      </main>
      {selected && (
        <ConsumerDrawer
          consumer={selected}
          verdicts={verdicts}
          onVerdict={setVerdicts}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
