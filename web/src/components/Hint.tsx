import { useEffect, useRef, useState } from 'react';
import { Info } from 'lucide-react';

interface HintProps {
  text: string;
  /** Выравнивание попапа относительно кнопки: right — для карточек, left — для заголовков блоков. */
  placement?: 'right' | 'left';
}

/** Всплывающий хинт: открывается по клику/тапу (на мобильных hover нет), закрывается по клику вне или Escape. */
export default function Hint({ text, placement = 'right' }: HintProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocumentClick = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onDocumentClick);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onDocumentClick);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative inline-block">
      <button
        type="button"
        aria-label="Что это?"
        aria-expanded={open}
        onClick={(event) => {
          event.stopPropagation();
          setOpen((value) => !value);
        }}
        className="text-muted hover:text-accent p-1 rounded-full hover:bg-page transition-colors"
      >
        <Info size={16} />
      </button>
      {open && (
        <div
          role="tooltip"
          className={`absolute z-30 w-[260px] max-w-[calc(100vw-3rem)] bg-ink text-white text-xs leading-relaxed rounded-lg p-3 shadow-xl ${
            placement === 'right' ? 'right-0' : 'left-0'
          } top-full mt-1`}
        >
          {text}
        </div>
      )}
    </div>
  );
}
