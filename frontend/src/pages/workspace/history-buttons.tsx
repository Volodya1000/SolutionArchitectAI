import { ArrowLeft, ArrowRight } from 'lucide-react';
import { useNavigate } from 'react-router';
import type { HistoryAvailability } from './workspace-history';

export function HistoryButtons({ back, forward }: HistoryAvailability) {
  const navigate = useNavigate();
  return (
    <div className="history-buttons" role="group" aria-label="История переходов">
      <button
        type="button"
        className="shell-icon-button"
        aria-label="Назад по истории"
        title={back ? 'Назад по истории' : 'Вы на первой открытой странице'}
        disabled={!back}
        onClick={() => void navigate(-1)}
      >
        <ArrowLeft size={17} aria-hidden="true" />
      </button>
      <button
        type="button"
        className="shell-icon-button"
        aria-label="Вперёд по истории"
        title={forward ? 'Вперёд по истории' : 'Нет следующих страниц'}
        disabled={!forward}
        onClick={() => void navigate(1)}
      >
        <ArrowRight size={17} aria-hidden="true" />
      </button>
    </div>
  );
}
