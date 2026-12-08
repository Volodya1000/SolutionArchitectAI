'use strict';
function designStages() {
  const v = S.version,
    review = v === 2;
  return [
    [
      'Изучить исходный документ',
      'Прочитайте BRD и проверьте исходные данные и границы системы.',
      'docs',
      S.doc,
      'doc',
    ],
    [
      'Определить требования',
      'Извлеките требования и сверьте формулировки с источником.',
      S.extracted ? 'req' : 'docs',
      S.extracted,
      'list',
    ],
    [
      'Уточнить требования',
      'Ответьте на вопрос о дате и определите, можно ли принять допущение о времени ответа.',
      'questions',
      S.extracted && !openQuestions(),
      'chat',
    ],
    [
      review ? 'Пересмотреть архитектуру' : 'Спроектировать архитектуру',
      review
        ? 'Сравните требования и внешний коммит. Решите, применять ли исправление.'
        : 'Запросите эскизы в обсуждении, сравните предложение с текущей моделью и примите решение.',
      review ? 'resume' : 'chat',
      review ? S.repair === 'accepted' : S.draft > 0,
      'layers',
    ],
    [
      'Проверить решение',
      review
        ? 'Подтвердите покрытие изменённых требований.'
        : 'Устраните замечание к расписанию и подтвердите ручные проверки.',
      review ? 'resume' : 'checks',
      review ? S.review2 : S.checked && S.fixed && S.manual && S.assume === 'confirmed',
      'shield',
    ],
    [
      'Опубликовать редакцию',
      'Выберите рабочий черновик для ветки проектирования.',
      'release',
      S.pub === v,
      'branch',
    ],
    [
      'Согласовать результат',
      'Проверьте опубликованную редакцию и разрешите слияние.',
      'release',
      S.merged === v,
      'check',
    ],
    [
      'Открыть итоговые артефакты',
      'Просмотрите результат и скачайте файлы для передачи.',
      'kit',
      S.merged === v,
      'box',
    ],
  ];
}
const reportDateQuestion = 'Что показать аналитику, если он выберет дату отчёта старше 30 дней?';
function architectStep() {
  if (!S.doc)
    return [
      'Загрузите исходный BRD',
      'Вы выбираете документ. Ассистент подготовит его разделы для чтения.',
      'Загрузить пример BRD',
      'upload',
      '1',
    ];
  if (!S.extracted)
    return [
      'Определите требования',
      'Сверьте фрагменты документа, затем поручите ассистенту собрать реестр.',
      'Извлечь требования',
      'extract',
      '',
    ];
  if (S.version === 2 && !S.review2)
    return [
      'Пересмотрите затронутую часть',
      'Ассистент сопоставит версии. Вы решаете, какие изменения принять в новую редакцию.',
      'К пересмотру',
      'go',
      'resume',
    ];
  if (!S.answer)
    return [
      reportDateQuestion,
      'Ваш ответ уточнит требование R-04 к формированию отчёта.',
      'Ответить на вопрос',
      'question',
      '1',
    ];
  if (S.assume === 'open')
    return [
      'Можно ли продолжить проектирование до замера времени ответа?',
      'По требованию N-01 отчёт должен формироваться за 5 секунд. Результат замера ещё не получен.',
      'Рассмотреть допущение',
      'question',
      '2',
    ];
  if (!S.draft && !['ready', 'revised'].includes(S.proposal))
    return [
      'Обсудите будущую архитектуру',
      'Запросите схемы, укажите правки и поручите ассистенту оформить предложение.',
      'Открыть обсуждение',
      'chat',
      '1',
    ];
  if (!S.draft)
    return [
      'Рассмотрите предложение',
      'Сравните предложенное изменение с исходной моделью. Вы можете запросить правку, принять или отклонить предложение.',
      'Сравнить изменения',
      'go',
      'proposal',
    ];
  if (S.version === 1 && !(S.checked && S.fixed && S.manual && S.assume === 'confirmed'))
    return [
      'Проверьте рабочий черновик',
      'Ассистент укажет на противоречия. За вами исправление замечаний и подтверждение ручных проверок.',
      'Открыть проверки',
      'go',
      'checks',
    ];
  if (S.pub !== S.version)
    return [
      'Выберите редакцию для публикации',
      'В ветку проектирования попадёт выбранный вами черновик вместе с представлениями модели.',
      'Выбрать черновик',
      'go',
      'release',
    ];
  if (S.approved !== S.version)
    return [
      'Согласуйте опубликованную редакцию',
      'Сверьте снимок и проверки перед решением о слиянии.',
      'Перейти к согласованию',
      'go',
      'release',
    ];
  if (S.merged !== S.version)
    return [
      'Завершите слияние',
      'Для согласованной редакции разрешена демонстрационная операция слияния.',
      'Перейти к слиянию',
      'go',
      'release',
    ];
  return [
    'Передайте результат проектирования',
    'Семь артефактов доступны для просмотра и скачивания.',
    'Открыть артефакты',
    'go',
    'kit',
  ];
}
function fragmentHtml(id) {
  const blocks = REPORT.fragments[id].trim().split(/\n\s*\n/);
  return blocks
    .map((block) => {
      if (!block.startsWith('|')) return '<p>' + esc(block) + '</p>';
      const cells = block
        .split('\n')
        .filter((line) => line.startsWith('|'))
        .map((line) =>
          line
            .trim()
            .slice(1, -1)
            .split('|')
            .map((cell) => esc(cell.trim())),
        );
      return '<div class="source-table">' + table(cells[0], cells.slice(2)) + '</div>';
    })
    .join('');
}
function supplementPanel() {
  if (!S.doc) return '';
  const entries = Object.entries(S.supplements || {});
  return panel(
    'Дополнения архитектора',
    (entries.length
      ? entries
          .map(([v, note]) =>
            details('Дополнение к BRD v' + v, '<p class="user-note">' + esc(note) + '</p>'),
          )
          .join('')
      : '<p class="desc">Здесь можно закрепить уточнение к конкретной версии BRD. Исходный документ сохраняется отдельно.</p>') +
      '<div class="actions">' +
      btn(
        S.supplements[S.version] ? 'Редактировать дополнение' : 'Добавить уточнение',
        'editnote',
      ) +
      '</div>',
  );
}
function editNote() {
  const sample = [
    S.answer && 'R-04. ' + REPORT.q1,
    S.assume !== 'open' &&
      'N-01. ' +
        (S.assume === 'confirmed' ? 'Контрольный замер подтверждён архитектором.' : REPORT.q2),
  ]
    .filter(Boolean)
    .join('\n\n');
  showDialog(
    'Дополнение к BRD v' + S.version,
    '<p>Проверьте текст, внесите свои изменения и сохраните дополнение к этой версии документа.</p><label>Текст уточнения<textarea id="brd-note" rows="7" maxlength="4000">' +
      esc(S.supplements[S.version] || sample) +
      '</textarea></label><div class="actions">' +
      btn('Сохранить дополнение', 'savenote', '', 'primary') +
      btn('Отмена', 'close') +
      '</div>',
  );
}
function saveNote() {
  const text = document.querySelector('#brd-note').value.trim();
  if (!text) return toast('Введите текст уточнения.');
  S.supplements[S.version] = text;
  const topic = S.context?.key || '';
  S.logs[S.chat - 1].push({
    user: true,
    text: 'Сохраняю дополнение к BRD v' + S.version + '.',
    topic,
    link: ['Прочитать дополнение', 'readnote', String(S.version)],
  });
  commitAction('Дополнение к BRD v' + S.version + ' сохранено', S.page);
}
function readNote(v) {
  showDialog(
    'Дополнение к BRD v' + v,
    '<p class="user-note">' +
      esc(S.supplements[v]) +
      '</p>' +
      btn('Открыть документы', 'go', 'docs'),
  );
}
