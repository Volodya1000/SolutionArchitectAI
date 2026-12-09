export function downloadCatalogTemplate() {
  const systemId = crypto.randomUUID();
  const catalog = {
    objects: [
      { id: systemId, name: 'Моя система', kind: 'system' },
      {
        id: crypto.randomUUID(),
        name: 'Компонент обработки данных',
        kind: 'component',
        owner_id: systemId,
        attributes: [
          {
            name: 'responsibility',
            value: 'Замените на подтверждённую ответственность компонента',
          },
        ],
      },
    ],
  };
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(catalog, null, 2)], { type: 'application/json' }),
  );
  const link = document.createElement('a');
  link.href = url;
  link.download = 'architecture-catalog.json';
  link.click();
  URL.revokeObjectURL(url);
}
