import { useState } from 'react';

export function MessageImage({ src, alt }: { src?: string | undefined; alt?: string | undefined }) {
  const [failed, setFailed] = useState(false);
  const label = alt?.trim() || 'Изображение';
  if (!src) return <span>Изображение недоступно: {label}</span>;
  return (
    <span className="message-image">
      {!failed && <img src={src} alt={label} loading="lazy" onError={() => setFailed(true)} />}
      {failed && <span role="status">Не удалось загрузить изображение: {label}. </span>}
      <a href={src} target="_blank" rel="noreferrer">
        Открыть изображение: {label} (новая вкладка)
      </a>
    </span>
  );
}
