import { BookOpen, GraduationCap, Lightbulb, Scale, Search, ShieldAlert } from 'lucide-react';
import type { Summary } from '../types';
import Hint from './Hint';

const LESSONS = [
  {
    icon: Search,
    title: 'Что модель замечает',
    text: 'Ровную ночную нагрузку, резкое падение показаний, события вскрытия или магнита, просадку напряжения у соседей и расхождение «пришло на подстанцию / записали счётчики».',
    hint: 'Признаков около 25: нагрузка, погода, события, соседи по фидеру и ввод подстанции. Все они считаются из обычных данных учёта.',
  },
  {
    icon: Scale,
    title: 'Как выносит решение',
    text: 'Складывает все замечания в одну оценку риска от 0 до 100 и по правилам определяет тип проблемы и срочность выезда.',
  },
  {
    icon: Lightbulb,
    title: 'Почему так решила',
    text: 'К каждому адресу — список из 4 главных причин с силой влияния. Красное — делает риск выше, зелёное — ниже.',
  },
];

export default function ModelHowTab({ summary }: { summary: Summary }) {
  const m = summary.metrics;
  return (
    <div className="space-y-4 max-w-[900px]">
      <div className="bg-white border border-borderline rounded-xl shadow-sm p-5">
        <div className="flex items-center gap-2">
          <GraduationCap className="text-accent" size={22} />
          <h2 className="font-semibold text-ink text-lg">Как модель учится и предсказывает</h2>
        </div>
        <p className="text-sm text-muted mt-2 leading-relaxed">
          Модель сначала смотрит на прошлые проверки, где результат известен (по проведенным
          актам проверок), запоминает, как выглядят нарушители, а потом применяет этот опыт
          к новым адресам (используется LightGBM + TreeSHAP — связка алгоритма машинного
          обучения (градиентного бустинга) и метода интерпретации его решений (для понимания
          почему модель приняла такое решение). Здесь всё на учебном примере: прошлые
          проверки — синтетические акты, а не реальные данные компании.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {LESSONS.map(({ icon: Icon, title, text, hint }) => (
          <div key={title} className="relative bg-white border border-borderline rounded-xl p-4 shadow-sm">
            {hint && (
              <div className="absolute top-2 right-2"><Hint text={hint} /></div>
            )}
            <Icon className="text-accent mb-2" size={22} />
            <div className="font-semibold text-ink pr-6">{title}</div>
            <p className="text-sm text-muted mt-1 leading-relaxed">{text}</p>
          </div>
        ))}
      </div>

      <div className="bg-white border border-borderline rounded-xl shadow-sm p-5">
        <h3 className="font-semibold text-ink text-lg">Шаг 1. Учимся на прошлых проверках</h3>
        <p className="text-sm text-ink mt-2 leading-relaxed">
          Берём {summary.historical_acts.length} прошлых актов, где выезд уже был и результат
          подтверждён: кто-то действительно подключился без учёта, а кто-то оказался
          добросовестным. Для каждого адреса собираем «карточку признаков» — как
          потребитель ведёт себя по часам, что фиксирует счётчик и что происходит
          у соседей. Модель запоминает, какие сочетания признаков встречались у нарушителей.
        </p>
        <p className="text-sm text-muted mt-2">
          Новые адреса при обучении не использовались — иначе система «списывала» бы
          ответы и выглядела умнее, чем есть на самом деле.
        </p>
      </div>

      <div className="bg-white border border-borderline rounded-xl shadow-sm p-5">
        <h3 className="font-semibold text-ink text-lg">Шаг 2. Предсказываем новые адреса</h3>
        <p className="text-sm text-ink mt-2 leading-relaxed">
          Для каждого нового адреса модель собирает такую же карточку и ставит оценку
          риска от 0 до 100. Дальше простые правила переводят оценку в понятный вывод:
          «майнинг — срочно за 1–2 дня», «магнит — проверка до 3 рабочих дней»,
          «неисправность — перерасчёт», «не уверен — просто наблюдать».
        </p>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-4 text-center">
          <div className="bg-page rounded-lg p-3">
            <div className="text-2xl font-semibold text-ink">{(m.precision_at_50 * 100).toFixed(0)}%</div>
            <div className="text-xs text-muted">из топ-50 подсказок верных</div>
          </div>
          <div className="bg-page rounded-lg p-3">
            <div className="text-2xl font-semibold text-ink">{(m.recall_at_70 * 100).toFixed(0)}%</div>
            <div className="text-xs text-muted">нарушителей нашли в топ-70</div>
          </div>
          <div className="bg-page rounded-lg p-3">
            <div className="text-2xl font-semibold text-ink">{m.lift_at_50.toFixed(0)}×</div>
            <div className="text-xs text-muted">точнее, чем наугад</div>
          </div>
          <div className="bg-page rounded-lg p-3">
            <div className="text-2xl font-semibold text-ink">{(m.false_alarm_rate_at_50 * 100).toFixed(0)}%</div>
            <div className="text-xs text-muted">ложных в топ-50</div>
          </div>
        </div>
      </div>

      <div className="bg-white border border-borderline rounded-xl shadow-sm p-5">
        <h3 className="font-semibold text-ink text-lg">Шаг 3. Расшифровываем решение</h3>
        <p className="text-sm text-ink mt-2 leading-relaxed">
          Модель внутри считает не в процентах, а на внутренней шкале: отрицательные
          числа — «похоже на норму», положительные — «подозрительно». Каждый признак
          добавляет свой вклад, и вклады складываются. Потом сумма переводится в
          привычные проценты. Расшифровка показывает именно эти вклады.
        </p>
        <div className="mt-4 overflow-hidden rounded-lg border border-borderline">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-page text-left text-muted">
                <th className="px-3 py-2 font-medium">Что система увидела</th>
                <th className="px-3 py-2 font-medium text-right">Вклад</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-borderline"><td className="px-3 py-2">Обычный адрес на старте</td><td className="px-3 py-2 text-right">−1,5</td></tr>
              <tr className="border-t border-borderline"><td className="px-3 py-2">Ровная нагрузка всю ночь</td><td className="px-3 py-2 text-right text-high">+0,8</td></tr>
              <tr className="border-t border-borderline"><td className="px-3 py-2">Счётчик зафиксировал вскрытие</td><td className="px-3 py-2 text-right text-high">+1,2</td></tr>
              <tr className="border-t border-borderline font-semibold"><td className="px-3 py-2">Итого → риск около 62%</td><td className="px-3 py-2 text-right">+0,5</td></tr>
            </tbody>
          </table>
        </div>
        <p className="text-sm text-muted mt-3">
          Именно так работает связка LightGBM + TreeSHAP: первая ставит оценку,
          вторая показывает, за счёт чего. Формула перевода в проценты — обычная
          сигмоида, ничего волшебного в ней нет.
        </p>
      </div>

      <div className="bg-white border border-borderline rounded-xl shadow-sm p-5">
        <div className="flex items-center gap-2">
          <ShieldAlert className="text-medium" size={20} />
          <h3 className="font-semibold text-ink text-lg">Честные ограничения симуляции</h3>
        </div>
        <ul className="list-disc pl-5 mt-2 space-y-1 text-sm text-ink leading-relaxed">
          <li>Набросы найти труднее всего: электричество идёт мимо счётчика, по одному потребителю ничего не видно.</li>
          <li>Примерно треть подсказок в топ-50 — ложные. Поэтому выезд всегда подтверждает человек, а не модель.</li>
          <li>Модель училась только на {summary.historical_acts.length} учебных примерах — для реального запуска нужны сотни подтверждённых актов.</li>
          <li>Все адреса, нагрузки и события здесь учебные, сгенерированы для демонстрации.</li>
        </ul>
        <div className="flex items-start gap-2 mt-4 bg-page border border-borderline rounded-lg p-3">
          <BookOpen className="text-accent shrink-0 mt-0.5" size={18} />
          <p className="text-sm text-ink leading-relaxed">
            Отметка в боковой панели — это и есть обучение: подтверждённые факты
            возвращаются в модель, и следующие подсказки становятся точнее.
          </p>
        </div>
      </div>
    </div>
  );
}
