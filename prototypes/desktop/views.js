'use strict';
function issue(label, title, sub, act, value, color = 'orange') {
  return `<button class="issue" data-act="${act}" data-val="${value}"><span class="inline">${pill(label, color)}${icon('right')}</span><b>${title}</b><div class="desc">${sub}</div></button>`;
}
function home() {
  const stages = [
    ['Исходные документы', 'Версии BRD и корпоративные правила', 'docs', S.doc, 'doc'],
    [
      'Требования и уточнения',
      'Реестр требований, ответы и допущения',
      'req',
      S.extracted && !openQuestions(),
      'list',
    ],
    [
      'Архитектурное предложение',
      'Основания, альтернатива и решение по изменению',
      'proposal',
      S.draft > 0,
      'layers',
    ],
    [
      'Проверка модели',
      'Формальные проверки и ручное подтверждение',
      'checks',
      S.checked && S.fixed && S.manual && S.assume === 'confirmed',
      'shield',
    ],
    [
      'Публикация и согласование',
      'Снимок модели в ветке задачи',
      'release',
      S.merged === S.version,
      'branch',
    ],
    [
      'Итоговый комплект',
      'Артефакты одной согласованной редакции',
      'kit',
      S.merged === S.version,
      'box',
    ],
  ];
  const first = stages.findIndex((x) => !x[3]),
    done = stages.filter((x) => x[3]).length;
  const [label, page] = next();
  const metric = (n, title, sym, c, page) =>
    `<button class="metric" data-act="${page === 'questions' ? 'questionlist' : 'go'}" data-val="${page === 'questions' ? 'open' : page}"><span><strong>${n}</strong><span class="label">${title}</span></span><span class="iconbox ${c}">${icon(sym)}</span></button>`;
  const recent = taskQuestions()
    .filter((q) => q.open)
    .reverse()
    .slice(0, 2);
  let attention = recent
    .map((q) => issue(q.action, q.title, q.description, 'question', q.id, q.color))
    .join('');
  if (!attention)
    attention = issue(
      S.merged === S.version ? 'Согласовано' : 'Следующее действие',
      label,
      S.merged === S.version ? 'Доступны семь результатов проектирования.' : topic,
      'go',
      page,
      S.merged === S.version ? 'green' : 'violet',
    );
  return `<section class="hero"><img class="hero-art" src="assets/blueprint.svg" alt=""><div class="herotext"><div class="badges"><span class="kicker">СПРОЕКТИРОВАТЬ ОТЧЁТНОСТЬ</span>${pill('<i class="dot"></i> ' + (S.merged === S.version ? 'Согласована' : 'В работе'))}</div><h2>Система формирования отчётности</h2><p>Архитектура загрузки продаж, формирования сводки и передачи отчёта внешнему получателю.</p>${page === 'chat' ? btn(label, 'chat', '1') : btn(label, 'go', page)} </div></section>
 <div class="metrics">${metric(S.extracted ? reqs().length : 0, 'Требований в реестре', 'list', 'violet', 'req')}${metric(openQuestions(), 'Открытых вопросов', 'chat', 'orange', 'questions')}${metric(REPORT.views.length, 'Вида архитектуры', 'split', 'blue', 'model')}${metric(REPORT.artifacts.length, 'Артефактов в комплекте', 'box', 'green', 'kit')}</div>
 <div class="columns"><section class="card"><div class="headrow"><h2>Ход проектирования</h2><span class="count">${done} из 6</span></div><div class="progress">${stages.map((s, i) => `<i class="${s[3] ? 'done' : i === first ? 'current' : ''}"></i>`).join('')}</div>${stages.map(([t, d, pg, fin, sym], i) => `<button class="stage ${fin ? 'complete' : i === first ? 'active' : ''}" data-act="go" data-val="${pg}"><span class="stateicon">${icon(fin ? 'check' : sym)}</span><span><b>${t}</b><span class="desc" style="display:block">${d}</span></span><span class="right">${fin ? 'Готово' : i === first ? 'В работе' : icon('right')}</span></button>`).join('')}</section>
 <div class="stack"><section class="card"><div class="headrow"><h2>${S.merged === S.version ? 'Состояние задачи' : 'Требует внимания'}</h2>${icon('activity')}</div>${attention}${S.extracted ? '<div class="attention-more">' + btn('Все вопросы (' + taskQuestions().length + ')', 'questionlist', 'all', 'link') + '</div>' : ''}</section>
 <section class="card"><div class="headrow"><h2>Обсуждения задачи</h2>${icon('chat')}</div>${row('Проектирование отчётности', 'Основной чат · требования и решения', 'chat', '1', 'chat')}${row('Продолжение работы', 'Контекст задачи и пересмотр редакции', 'chat', '2', 'history', 'blue')}</section></div></div>
 ${S.guide ? `<div class="hint guide">${icon('book')}<span><strong>Маршрут просмотра.</strong> Начните с вопросов или пройдите задачу с загрузки BRD в панели демонстрации.</span><button class="plain" aria-label="Скрыть инструкцию" data-act="guide">${icon('x')}</button></div>` : ''}
 ${
   S.events.length
     ? '<div class="tight">' +
       details(
         'История задачи',
         S.events
           .slice()
           .reverse()
           .map((e) => '<p class="desc">' + esc(e) + '</p>')
           .join(''),
       ) +
       '</div>'
     : ''
 }`;
}
function projects(single) {
  return panel(
    single ? 'Задачи проекта' : 'Корпоративное пространство',
    single
      ? row(topic, 'SA-024 · Система формирования отчётности', 'opentask', '', 'layers')
      : row(
          'Система формирования отчётности',
          '1 задача · корпоративная архитектура',
          'go',
          'project',
          'folder',
        ),
  );
}
function docScreen() {
  const v = S.version;
  const upload =
    btn('Загрузить пример BRD', 'upload', '1', 'primary', 'upload') +
    ' ' +
    btn('Выбрать локальный файл', 'file', '1');
  return `<div class="flow">${panel(
    'Исходные материалы',
    S.doc
      ? `<div class="headrow"><div class="inline"><span class="iconbox violet">${icon('doc')}</span><span><b>Бизнес-требования к системе отчётности</b><br><small>Документ заказчика · Markdown</small></span></div>${pill('Обработан', 'green')}</div>
 ${[...Array(v)]
   .map((_, i) => {
     const ver = v - i;
     return row(
       'BRD v' + ver + ' · ' + esc(ver === 1 ? S.name : S.name2),
       ver === v ? 'Текущая версия · открыть фрагменты' : 'Историческая версия · закреплена за H1',
       'document',
       ver,
       'doc',
       ver === v ? 'violet' : 'blue',
     );
   })
   .join('')}
 <div class="actions">${S.extracted ? btn('Открыть требования', 'go', 'req', 'primary', 'list') : btn('Извлечь требования', 'extract', '', 'primary', 'spark')}${v === 2 ? btn('Сравнить v1 и v2', 'go', 'resume') : S.merged === 1 ? btn('Загрузить BRD v2', 'upload', '2') : ''}</div>`
      : `<p class="desc">Загрузите BRD системы формирования отчётности. Демонстрационный разбор содержит разделы требований, данных, корпоративного каталога и правил.</p><div class="actions">${upload}</div>`,
  )}
 ${panel('Обработка документа', `<p class="desc">При выборе файла сохраняется только его имя. Для разбора используется подготовленная копия BRD. Содержимое выбранного файла не читается.</p>${details('Версии и закрепление источника', 'Использованная версия остаётся доступна по ссылкам в решениях. Новая версия получает отдельные фрагменты и сравнение с предыдущей.')}${S.doc && v === 1 && S.merged < 1 ? '<div class="disabled-note">Версия v2 доступна на этапе продолжения после согласования H1.</div>' : ''}`)}
 </div>`;
}
function documentView(version) {
  const v = Number(version);
  const frags = ['Назначение и границы', 'Данные', 'Корпоративный контекст', 'Правила контекста'];
  showDialog(
    'BRD v' + v + ' · Фрагменты',
    `<div class="badges">${tag(v === 1 ? S.name : S.name2)}${pill(v === S.version ? 'Текущая версия' : 'Историческая версия', 'blue')}</div><div class="line"></div>${details('Реквизиты версии', '<pre>SHA-256 ' + REPORT.hashes[v - 1] + '</pre>')}<h3>Требования</h3>${reqs(
      v,
    )
      .map((r) =>
        row(
          r.id + ' · ' + r.title,
          'Цитата из раздела «Требования»',
          'source',
          v + '|' + r.id,
          'list',
        ),
      )
      .join(
        '',
      )}${frags.map((s) => details(s, '<pre>' + esc(REPORT.fragments[s]) + '</pre>')).join('')}${down('Скачать исходный BRD', 'downloads/BRD-v' + v + '.md')}`,
  );
}
function source(value) {
  const [vText, id] = value.split('|'),
    v = Number(vText);
  const r = reqs(v).find((x) => x.id === id);
  const quote = r?.text || REPORT.rules[id] || REPORT.fragments[id];
  const section = r ? 'Требования' : REPORT.rules[id] ? 'Правила контекста' : id;
  showDialog(
    id + ' · Основание',
    `<div class="badges">${tag('BRD v' + v)}${tag(section)}${v !== S.version ? pill('Исторический источник', 'orange') : ''}</div><blockquote>${esc(quote)}</blockquote>${details('Закреплённый источник', '<pre>BRD-v' + v + '.md\nSHA-256 ' + REPORT.hashes[v - 1] + '</pre>')}<div class="actions">${btn('Фрагменты документа', 'document', v)}${r ? btn('Обсудить требование', 'discuss', 'source|' + v + '|' + id) : ''}</div>`,
  );
}
function empty(title, desc, page, label) {
  return panel(
    title,
    `<p class="desc">${desc}</p><div class="actions">${btn(label, 'go', page, 'primary')}</div>`,
  );
}
function requirements() {
  if (!S.extracted)
    return empty(
      'Реестр ещё не сформирован',
      'Откройте документ и запустите извлечение требований.',
      'docs',
      'К документам',
    );
  const clarifications =
    row(
      'Q-01 · Дата вне окна',
      S.answer ? REPORT.q1 : 'Требуется ответ архитектора',
      'question',
      '1',
      'chat',
    ) +
    row(
      'Q-02 · Допущение по N-01',
      S.assume === 'open'
        ? 'Нужно основание для оценки времени ответа'
        : S.assume === 'confirmed'
          ? 'Подтверждено человеком · риск A-07 закрыт'
          : 'Подлежит верификации · Алексей Крылов · сверка протокола N-01',
      'question',
      '2',
      'shield',
      'orange',
    );
  return panel(
    'Реестр требований',
    `<div class="headrow"><input class="search" id="req-search" type="search" aria-label="Поиск требований" placeholder="Поиск по ID или содержанию"><span class="code">BRD v${S.version} ${artifactBadge('A-01')}</span></div><div id="req-rows">${reqTable('')}</div>${details('Вопросы, ответы и принятые допущения · A-01', clarifications)}<div class="actions">${btn('Перейти к уточнениям', 'chat', '1', '', 'chat')}${S.version === 2 ? btn('Сравнить версии', 'go', 'resume') : ''}</div>`,
  );
}
function reqTable(query) {
  const req = reqs().filter((r) =>
    (r.id + r.title + r.text).toLowerCase().includes(query.toLowerCase()),
  );
  return req.length
    ? table(
        ['ID', 'Требование', 'Состояние', 'Основание'],
        req.map((r) => [
          tag(r.id),
          `<b>${r.title}</b><div class="desc">${esc(r.text.slice(0, 118))}${r.text.length > 118 ? '…' : ''}</div>`,
          r.id === 'R-04'
            ? pill(
                S.manual
                  ? 'Подтверждено человеком'
                  : S.answer
                    ? 'Ручная проверка'
                    : 'Требуется ответ',
                S.manual ? 'green' : 'orange',
              )
            : r.id === 'N-01' && S.assume !== 'open'
              ? pill(
                  S.assume === 'confirmed' ? 'Подтверждено человеком' : 'Подлежит верификации',
                  S.assume === 'confirmed' ? 'green' : 'orange',
                )
              : pill('Из документа', 'blue'),
          sourceLink(r.id, S.version),
        ]),
      )
    : '<p class="desc">Совпадений нет.</p>';
}
function questions() {
  const list = taskQuestions();
  const all = S.questionFilter === 'all';
  const items = list.filter((q) => all || q.open).reverse();
  const tabs =
    '<div class="tabs">' +
    [
      ['open', 'Открытые', openQuestions()],
      ['all', 'Все вопросы', list.length],
    ]
      .map(
        ([id, name, count]) =>
          `<button class="${S.questionFilter === id ? 'sel' : ''}" aria-pressed="${S.questionFilter === id}" data-act="questionlist" data-val="${id}">${name} (${count})</button>`,
      )
      .join('') +
    '</div>';
  const pending = items
    .map((q) =>
      issue(
        q.open ? q.action : q.closed,
        q.title,
        q.code +
          ' · ' +
          q.requirement +
          ' · ' +
          (q.open
            ? q.description
            : q.id === '1'
              ? REPORT.q1
              : 'Ответственность и проверка зафиксированы в A-01 и A-07.'),
        'question',
        q.id,
        q.open ? q.color : 'green',
      ),
    )
    .join('');
  return panel(
    'Уточнения по требованиям',
    tabs +
      '<p class="desc tight">Открытые вопросы ждут вашего решения. В карточке указано, нужен ли ответ о поведении системы или решение по допущению.</p>' +
      (pending ||
        callout(
          list.length ? 'Все вопросы разобраны' : 'Вопросов пока нет',
          list.length
            ? 'Ответы и принятые допущения доступны во вкладке «Все вопросы».'
            : 'После извлечения требований здесь появятся вопросы к архитектору.',
        )) +
      '<div class="actions">' +
      btn(
        list.length ? 'Открыть обсуждение' : 'К документам',
        list.length ? 'chat' : 'go',
        list.length ? '1' : 'docs',
      ) +
      '</div>',
  );
}
function question(num) {
  if (!S.extracted) {
    go('docs');
    return;
  }
  const first = num === '1',
    done = first ? S.answer : S.assume !== 'open',
    id = first ? 'R-04' : 'N-01';
  const title = first ? 'Как обрабатывать дату вне окна?' : 'Подтверждено ли время ответа?';
  const body = first
    ? 'В рабочей копии BRD задано окно 30 дней. Какой ответ должен получить аналитик, если выбрал более раннюю дату? От ответа зависит поведение сервиса формирования отчётности.'
    : 'BRD задаёт предел 5 секунд. Результат измерения при 10 одновременных аналитиках ещё не приложен. Можно спроектировать решение с допущением о производительности платформы.';
  showDialog(
    (first ? 'Q-01' : 'Q-02') + ' · ' + title,
    `<p>${body}</p><div class="tight">${sourceLink(id, 1)}</div>${callout(first ? 'Подготовленный ответ архитектора' : 'Допущение и ответственность', first ? REPORT.q1 : REPORT.q2)}${first ? '' : `<p class="desc tight">A-07 · ${REPORT.risk}</p>`}<div class="actions">${done ? pill(first ? 'Ответ сохранён' : S.assume === 'confirmed' ? 'Подтверждено человеком' : 'Подлежит верификации', first || S.assume === 'confirmed' ? 'green' : 'orange') : btn(first ? 'Сохранить ответ' : 'Принять допущение', first ? 'answer' : 'assume', '', 'primary')}${done ? btn('К обсуждению', 'chat', '1') : ''}</div>`,
  );
}
const message = (who, body, extra = '') =>
  `<article class="msg ${who === 'Архитектор' ? 'user' : ''}"><span class="avatar">${who === 'Архитектор' ? 'АК' : 'AI'}</span><div><div class="author"> ${who === 'Архитектор' ? 'Вы · Архитектор' : 'ИИ-ассистент'}</div><p>${body}</p>${extra}</div></article>`;
function chat() {
  const two = S.chat === 2;
  const msgs = two
    ? message(
        'Ассистент',
        S.merged
          ? 'Восстановил контекст задачи SA-024. Исходное обсуждение и принятое решение доступны в карточке D2.'
          : 'Здесь можно продолжить обсуждение той же задачи. Основания принятых решений появятся после принятия предложения.',
      )
    : S.extracted
      ? message(
          'Ассистент',
          'Из BRD v1 выделено 7 функциональных и 3 нефункциональных требования. До проектирования нужно уточнить границу окна и основание для оценки времени ответа.',
          btn('Реестр требований', 'go', 'req', 'link', 'list'),
        )
      : message(
          'Ассистент',
          'Для начала проектирования загрузите документ задачи.',
          btn('Открыть документы', 'go', 'docs', 'link'),
        );
  const context = S.context
    ? callout(
        'Обсуждаемый объект',
        esc(S.context.label || S.context) +
          (S.context.link ? ' ' + btn('Открыть основание', ...S.context.link, 'link') : ''),
      )
    : '';
  const buttons =
    S.extracted && !two
      ? btn('Q-01 · Граница окна', 'question', '1') + btn('Q-02 · Время ответа', 'question', '2')
      : '';
  return `<div class="tabs"><button data-act="chat" data-val="1" class="${two ? '' : 'sel'}">Проектирование отчётности</button><button data-act="chat" data-val="2" class="${two ? 'sel' : ''}">Продолжение работы</button></div><div class="chatgrid"><div class="stack">${panel(two ? 'Продолжение работы' : 'Проектирование отчётности', `${context}<div class="messages">${msgs}${S.logs[S.chat - 1].map((m) => message(m.user ? 'Архитектор' : 'Ассистент', esc(m.text), m.link ? btn(m.link[0], m.link[1], m.link[2] || '', 'link') : '')).join('')}</div><div class="chips tight">${buttons}${two ? btn('Почему выбрали расписание?', 'askwhy') : btn('Обсудить предложение', 'go', 'proposal')}</div><form class="composer" id="compose"><textarea name="message" aria-label="Сообщение архитектора" placeholder="Сообщение о требованиях или решении…" maxlength="1800">${esc(draftInput[S.chat - 1])}</textarea><div class="headrow"><small>Ответы ассистента подготовлены заранее</small><button class="btn primary">Отправить</button></div></form>`, tag('Чат 0' + S.chat))}</div><div class="stack">${panel('Контекст задачи', `<dl><dt>Задача</dt><dd>${topic}</dd><dt>Модель</dt><dd>${current()} · опубликовано ${headLabel()}</dd><dt>BRD</dt><dd>${S.doc ? 'v' + S.version : 'Ожидает загрузки'}</dd><dt>Открытые вопросы</dt><dd>${openQuestions()}</dd></dl>${S.draft ? row('D2 · Загрузка справочника', 'Решение, основание и сообщение M1', 'decision', '', 'history') : ''}${S.draft ? btn('Потоки и взаимодействия', 'go', 'model', 'link', 'split') : ''}${two ? btn('Открыть сводку продолжения', 'go', 'resume', 'link', 'route') : ''}`)}${S.assume === 'accepted' ? panel('Риск A-07', '<p class="desc">' + REPORT.risk + '</p>', '') : ''}</div></div>`;
}
function proposal() {
  if (!S.extracted || openQuestions())
    return empty(
      'Для предложения нужны уточнения',
      'Подтвердите поведение сервиса по R-04 и решите, как учесть отсутствие замеров по N-01.',
      S.extracted ? 'chat' : 'docs',
      S.extracted ? 'Открыть вопросы' : 'Открыть документы',
    );
  if (S.version === 2)
    return empty(
      'Пересмотр принятого решения',
      'BRD v2 и внешний снимок рассматриваются в контексте ранее согласованной H1.',
      'resume',
      'Открыть пересмотр',
    );
  if (S.proposal === 'none')
    return panel(
      'Подбор архитектурного решения',
      `<p class="desc">Подготовить проект загрузки продаж и справочника по закреплённым требованиям, корпоративному каталогу и ответам архитектора.</p><div class="actions">${btn('Подготовить предложение', 'generate', '', 'primary', 'spark')}</div>`,
    );
  const accepted = S.proposal === 'accepted',
    rejected = S.proposal === 'rejected';
  const choices = REPORT.decisions
    .map((d, i) =>
      details(
        'D' + (i + 1) + ' · ' + d.proposal,
        esc(d.basis) +
          '<p class="tight">Альтернатива — ' +
          esc(d.alternative) +
          '</p><small class="code">' +
          d.id +
          '</small>',
      ),
    )
    .join('');
  if (S.invalid)
    return panel(
      'Структурная проверка кандидата',
      `${tag('П-01 · база H0')}${diff('В корпоративном каталоге определён интерфейс системы учёта подразделений.', 'Операция добавления связи «Запрос справочника» ссылается на отсутствующий интерфейс.')}${callout('Нарушение · отсутствующая ссылка', 'Место ошибки — запрос_справочника.interface_id. Кандидат сохранён для исправления. Рабочая модель и опубликованная H0 сохранены.', 'error')}<div class="actions">${gated('Принять в черновик', 'accept', false, 'Восстановите ссылку на интерфейс из каталога.')}${btn('Исправить ссылку в кандидате', 'repairref', '', 'primary')}${sourceLink('Корпоративный контекст', 1)}</div>`,
    );

  return `<div class="flow">${panel('Загрузка продаж и справочника', `<div class="badges">${tag('П-01' + (S.revised ? ' · редакция 2' : ' · редакция 1'))}${pill(accepted ? 'Принято в черновик' : rejected ? 'Отклонено' : 'Предложение ИИ', accepted ? 'green' : rejected ? 'pink' : 'violet')}${tag('База H0 · BRD v1')}</div><p class="tight">Получать события продаж через корпоративный Kafka. Полный справочник запрашивать из системы учёта подразделений по расписанию.</p>${details('Основание и существенная альтернатива', `<p>${REPORT.decisions[1].basis}. Система продаж публикует каждую завершённую продажу. Справочник доступен к 05:45 по HTTPS.</p><p>Альтернатива — опрашивать продажи по HTTP. В каталоге такой интерфейс отсутствует, а интервал опроса может нарушить минутную задержку.</p>`)}<div class="chips">${sourceLink('R-01', 1)}${sourceLink('R-02', 1)}${sourceLink('ARCH-01', 1)}${sourceLink('Корпоративный контекст', 1)}</div>`)}
 ${panel(
   'Сравнение с текущей редакцией',
   `<p class="desc">База H0 содержит корпоративные активы. Проект добавляет два сервиса, потоки и технические вызовы. В фокусе рассмотрения — решение D2.</p>${diff('Нет потока в загрузчик. Режим чтения справочника не задан.', 'Kafka → Сервис загрузки данных. Полный справочник ежедневно в 06:00 UTC по HTTPS/443.' + (S.revised ? ' Обработку продаж начать после готовности справочника.' : ''))}
 ${details('Операции, представления и проверка кандидата', `<dl><dt>Добавить</dt><dd>Сервис загрузки данных, Сервис формирования отчётности и рабочую БД</dd><dt>Связи</dt><dd>Получение продаж, получение справочника и запрос справочника</dd><dt>Виды</dt><dd>A-03 · Потоки данных, A-05 · Взаимодействия</dd><dt>Проверка Domain</dt><dd>Пройдена. ID уникальны, концы связей доступны, обязательные свойства заданы.</dd></dl>`)}
 ${details('Все решения предложения · 6', choices)}
 ${callout('Альтернатива', 'Периодический опрос продаж по HTTP требует нового интерфейса источника. Корпоративный Kafka уже хранит события для повторного получения.')}
 ${rejected ? callout('Модель осталась на H0', 'Причина отказа: ' + esc(S.rejection), 'warn') : ''}<div class="actions">${accepted ? btn('Открыть модель и схемы', 'go', 'model', 'primary', 'split') + btn('Перейти к проверкам', 'go', 'checks') : rejected ? btn('Подготовить повторно', 'generate', '', 'primary') : btn('Принять в черновик', 'accept', '', 'primary', 'check') + btn('Запросить изменение', 'revise') + btn('Отклонить', 'reject', '', 'danger')}</div>`,
 )}
 ${accepted ? panel('Реестр решений · A-07', choices) : ''}</div>`;
}

const viewName = (i) => (i === 0 ? 'Потоки данных' : 'Межсистемные взаимодействия');
const assetStem = (i) => (i === 0 ? 'data-flow' : 'interactions');
function canvas(i, large = false) {
  const file = 'assets/' + assetStem(i);
  return `<div class="headrow"><div class="badges">${artifactBadge(i === 0 ? 'A-03' : 'A-05')}${tag('ArchiMate · VIEW-01')}</div><div class="actions"><label>Масштаб <select data-scale aria-label="Масштаб схемы">${[
    ['fit', 'Вписать'],
    ['1', '100%'],
    ['1.5', '150%'],
    ['2', '200%'],
  ]
    .map(([v, l]) => `<option value="${v}" ${v === S.zoom ? 'selected' : ''}>${l}</option>`)
    .join(
      '',
    )}</select></label>${large ? '' : ib('Развернуть схему', 'expand', 'expand')}</div></div><div class="canvas" tabindex="0" aria-label="Область прокрутки схемы"><img alt="${viewName(i)} системы отчётности" src="${file}.svg" style="width:${S.zoom === 'fit' ? '100%' : Number(S.zoom) * (i === 0 ? 1582 : 1237) + 'px'}"></div><p class="desc tight">${i === 0 ? 'Стрелка потока показывает движение данных. Справочник идёт от системы учёта подразделений к загрузчику.' : 'Стрелка взаимодействия указывает вызов. Сервис загрузки данных инициирует запрос к системе учёта подразделений по HTTPS/443.'}</p><div class="actions">${down('SVG', file + '.svg')}${down('PlantUML', file + '.puml')}${btn('Свойства загрузчика', 'object', 'загрузчик', '', 'model')}</div>`;
}
function relationTable(i) {
  const rows = REPORT.relations.filter((r) => r.kind === (i === 0 ? 'data_flow' : 'interaction'));
  return table(
    i === 0
      ? ['Источник → получатель', 'Данные', 'Когда']
      : ['Инициатор → получатель', 'Интерфейс', 'Протокол и защита', 'Потоки'],
    rows.map((r) => {
      const props = r.properties,
        pair = objectLink(r.source_id) + ' → ' + objectLink(r.target_id);
      if (i === 0)
        return [
          pair,
          r.data_ids.map(objectLink).join(', '),
          r.alias === 'получение_справочника' ? scheduleText() : esc(props.когда),
        ];
      return [
        pair,
        objectLink(r.interface_id),
        [props.протокол, props.порт, props.защита, props.доступ]
          .filter(Boolean)
          .map(esc)
          .join(' · '),
        REPORT.relations
          .filter((f) => f.interaction_id === r.id)
          .map((f) => esc(f.alias.replaceAll('_', ' ')))
          .join(', '),
      ];
    }),
  );
}
function scheduleText() {
  return (
    (S.repair === 'accepted' ? '06:05' : '06:00') +
    ' UTC ежедневно' +
    (S.fixed ? ', завершить до 06:15' : ' · срок завершения не задан')
  );
}
function model() {
  if (!S.draft)
    return empty(
      'Представления модели',
      'После принятия предложения здесь появятся две проекции одного черновика, каталоги, матрицы и свойства общих объектов.',
      'proposal',
      'К архитектурному предложению',
    );
  const i = S.view;
  const nav = `<div class="tabs">${[
    ['diagram', 'Диаграмма'],
    ['matrix', 'Матрица связей'],
    ['catalog', 'Каталог объектов'],
  ]
    .map(
      ([v, t]) =>
        `<button class="${S.tab === v ? 'sel' : ''}" data-act="modeltab" data-val="${v}">${t}</button>`,
    )
    .join('')}</div>`;
  const catalog = REPORT.objects.filter((o) => (i === 0 ? o.kind === 'data' : o.kind !== 'data'));
  return `<div class="flow">${panel('Представления модели', `<div class="headrow"><div class="crumb">${icon('folder')}Системы / Отчётность</div>${pill(S.pub === S.version && S.pub ? 'Опубликовано · H' + S.pub : 'Рабочий черновик · ' + current(), 'blue')}</div><div class="grid2">${[0, 1].map((v) => `<button class="tile ${v === i ? 'selected' : ''}" data-act="view" data-val="${v}"><span class="iconbox ${v === 0 ? 'violet' : 'blue'}">${icon(v === 0 ? 'layers' : 'split')}</span><span><b>${viewName(v)}</b><small>${v === 0 ? 'Каталог данных и направления потоков' : 'Каталог систем и технические вызовы'}</small></span>${v === i ? '<span class="end">' + icon('check') + '</span>' : ''}</button>`).join('')}</div>`)}${panel(
    viewName(i),
    nav +
      (S.tab === 'diagram' ? '' : artifactBadge(i === 0 ? 'A-02' : 'A-04')) +
      (S.tab === 'diagram'
        ? canvas(i)
        : S.tab === 'matrix'
          ? relationTable(i)
          : table(
              ['Объект', 'Свойства'],
              catalog.map((o) => [
                objectLink(o.id),
                esc(
                  o.properties.назначение ||
                    o.properties.описание ||
                    o.properties.тип ||
                    o.properties.протокол,
                ),
              ]),
            )),
  )}
 <div class="actions">${btn('Обсудить представление', 'discuss', 'view|' + i, '', 'chat')}${btn('К проверкам', 'go', 'checks', 'primary', 'shield')}</div></div>`;
}
function objectView(id) {
  const o = obj(id);
  if (!o) return;
  const uses = REPORT.views
    .map((v, i) => [v, i])
    .filter(([v]) => v.nodes.some((n) => n.object_id === o.id));
  const attrs = { ...o.properties };
  if (o.alias === 'загрузчик') {
    attrs.расписание = scheduleText();
    if (S.revised || S.fixed) attrs.условие_старта = 'После готовности справочника';
  }
  if (o.alias === 'сводный_отчет' && S.repair === 'accepted') attrs.кодировка_CSV = 'UTF-8';
  const refs = o.provenance.основания || [];
  showDialog(
    o.properties.название,
    `<div class="badges">${artifactBadge('A-06')}${tag(current())}</div><dl>${Object.entries(attrs)
      .map(
        ([k, v]) =>
          '<dt>' +
          esc(k.replaceAll('_', ' ')) +
          '</dt><dd>' +
          esc(Array.isArray(v) ? v.join(', ') : v) +
          '</dd>',
      )
      .join('')}</dl>${details(
      'Идентификатор и происхождение',
      `<pre>${o.id}</pre><p>Контроль · ${S.version === 2 && !S.review2 && ['загрузчик', 'сводный_отчет'].includes(o.alias) ? 'Требует проверки' : o.alias === 'загрузчик' && S.checked && !S.fixed ? 'Нарушение' : S.checked && S.fixed ? 'Подтверждено' : 'Требует проверки'}</p><p class="desc">${esc(o.provenance.тип)} · ${esc(o.provenance.фрагмент || 'Основания в закреплённом контексте')}</p><div class="chips">${refs
        .map((id) => {
          const v = S.repair === 'accepted' ? 2 : 1;
          const code = id === 'R-05' && v === 2 ? 'R-08' : id;
          return reqs(v).some((r) => r.id === code) || REPORT.rules[code]
            ? sourceLink(code, v)
            : tag(code);
        })
        .join('')}</div>`,
    )}<h3 class="tight">Используется в представлениях</h3>${uses.map(([v, i]) => row(viewName(i), 'Тот же ID объекта · ' + (i === 0 ? 'A-03' : 'A-05'), 'view', i, 'split')).join('') || '<p class="desc">Объект доступен в каталоге этой редакции.</p>'}<div class="actions">${btn('Обсудить объект', 'discuss', 'object|' + o.id, '', 'chat')}</div>`,
  );
}
function checkScreen() {
  if (!S.draft)
    return empty(
      'Проверки ожидают черновика',
      'Примите конкретное изменение модели, чтобы проверить его относительно требований.',
      'proposal',
      'К предложению',
    );
  if (S.version === 2)
    return panel(
      'Проверки изменившейся части',
      `${callout(S.review2 ? 'Проверки Ч3 пройдены' : 'Требуется пересмотр', S.review2 ? 'Граф и интерфейс справочника согласованы с R-02 и SEC-01. Архитектор подтвердил пересмотр экспорта R-08.' : 'H1 сохраняет прежние результаты. Для новых входов нужны сравнение и проверка затронутых решений.', S.review2 ? 'ok' : 'warn')}<div class="actions">${btn('Открыть пересмотр', 'go', 'resume', 'primary')}</div>`,
    );
  const manual = S.manual,
    confirmed = S.assume === 'confirmed';
  const item = (name, status, c) =>
    `<div class="checkrow"><span>${name}</span>${pill(status, c)}</div>`;
  return `<div class="flow">${panel('Проверка рабочей редакции', `<div class="badges">${artifactBadge('A-07')}${tag(current())}${pill(S.checked ? 'Завершена' : 'Ожидает запуска', S.checked ? 'green' : 'orange')}</div><div class="checkrow"><span><b>1. Структура модели</b><br><small>ID, типы, обязательные свойства, ссылки</small></span>${pill('Пройдено', 'green')}</div><div class="checkrow"><span><b>2. Топология и смысл</b><br><small>Обязательные правила и отдельные гипотезы ИИ</small></span>${pill(S.checked ? (S.fixed ? 'Пройдено' : 'Нарушение') : 'Не проверено', S.checked ? (S.fixed ? 'green' : 'pink') : 'orange')}</div><div class="actions">${btn(S.checked ? 'Повторить проверки' : 'Запустить проверки', 'check', '', 'primary', 'shield')}</div>`)}
 ${
   S.checked
     ? panel(
         'Замечания к решению',
         `${S.fixed ? callout('R-02 · Срок завершения указан', 'Ч2 фиксирует готовность справочника до 06:15 UTC.', 'ok') : callout('Блокирует согласование · R-02', 'У потока «Получение справочника» задан старт в 06:00, но отсутствует крайний срок готовности. Незавершённая загрузка может задержать обработку продаж.' + '<div class="actions">' + sourceLink('R-02', 1) + btn('Рассмотреть исправление', 'fixreview', '', 'primary') + '</div>', 'error')}
 <div class="line"></div>${item('R-04 · Выбор даты и пустая сводка', manual ? 'Подтверждено человеком' : 'Ручная проверка', manual ? 'green' : 'orange')}<p class="desc tight">${manual ? REPORT.coverage : 'Не проверено (требует ручной верификации). Для итогового согласования укажите покрытие объектами.'}</p>${manual ? '' : btn('Проверить покрытие', 'manualreview')}
 <div class="line"></div>${item('N-01 · Гипотеза о производительности', confirmed ? 'Риск закрыт' : 'Подлежит верификации', confirmed ? 'green' : 'orange')}<p class="desc tight">${confirmed ? 'В A-01 и A-07 записано подтверждение по демонстрационному протоколу.' : REPORT.risk}</p>${confirmed ? '' : btn('Сверить результат замера', 'measure')}
 ${details('Полный журнал проверок', item('Уникальность ID и существование ссылок', 'Пройдено', 'green') + item('Корпоративный доступ и второй фактор · SEC-05', 'Пройдено', 'green') + item('Обязательные пути и роли источников', 'Пройдено', 'green') + item('Бизнес-прокси для клиентского профиля 24/7', 'Не применимо', 'neutral') + item('Срок готовности справочника · R-02', S.fixed ? 'Пройдено' : 'Нарушение', S.fixed ? 'green' : 'pink') + item('Риск превышения времени ответа · гипотеза ИИ', confirmed ? 'Снят человеком' : 'Требует проверки', confirmed ? 'green' : 'orange'))}`,
       )
     : ''
 }<div class="actions">${btn('К публикации', 'go', 'release', '', 'branch')}</div></div>`;
}
function decision(version) {
  if (!S.draft) {
    showDialog('Решение D2', '<p>Решение появится после принятия предложения П-01.</p>');
    return;
  }
  const changed = version !== '1' && S.repair === 'accepted';
  showDialog(
    'D2 · Загрузка справочника',
    `<div class="badges">${tag('SA-024')}${tag(changed ? 'D2@2' : 'D2@1')}${pill(S.version === 2 && !changed ? 'Требует пересмотра' : 'Принято', S.version === 2 && !changed ? 'orange' : 'green')}</div><p class="tight">Продажи поступают через Kafka. Полный справочник загружается ежедневно в ${changed ? '06:05' : '06:00'} UTC.</p><dl><dt>Причина</dt><dd>Источник предоставляет полный справочник к 05:45. Требования разделяют события продаж и ежедневное обновление.</dd><dt>Автор решения</dt><dd>Алексей Крылов · архитектор</dd><dt>Редакция</dt><dd>${changed ? 'Ч3 · BRD v2' : 'Ч1 · BRD v1'}</dd><dt>Альтернатива</dt><dd>Опрос продаж по HTTP потребовал бы отсутствующего интерфейса.</dd></dl><div class="actions">${sourceLink('R-02', changed ? 2 : 1)}${btn('Исходное обсуждение · M1', 'original', '', '', 'chat')}</div>`,
  );
}
function resume() {
  if (S.merged < 1)
    return panel(
      'Контекст второго чата',
      `<p class="desc">В задаче SA-024 два независимых обсуждения. ${S.draft ? 'D2 уже принят в рабочем черновике.' : 'Архитектурное решение ещё не принято.'} Пересмотр BRD открывается после согласования и слияния H1.</p><div class="actions">${S.draft ? btn('Ранее принятое решение', 'decision') : ''}${btn('Продолжить текущий этап', 'go', next()[1], 'primary')}</div>`,
    );
  const v2 = S.version === 2,
    accepted = S.repair === 'accepted';
  return `<div class="flow">${panel('Контекст после перерыва', `<div class="badges">${tag('SA-024 · Чат 02')}${tag('Опубликовано H' + S.pub)}${pill(v2 && S.approved < 2 ? 'Частичный пересмотр' : 'Согласовано', 'blue')}</div><dl><dt>Ранее решили</dt><dd>D2@1 · продажи через Kafka, справочник в 06:00 UTC. Причина — каталог источника и R-02@1.</dd><dt>Действующая база</dt><dd>${v2 ? 'BRD v2 · ' + current() : 'BRD v1 · согласованный снимок H1'}</dd><dt>Открыто</dt><dd>${!v2 ? 'Ожидается новая редакция BRD.' : S.review2 ? 'Затронутые проверки пройдены. ' + (S.merged === 2 ? 'H2 согласована.' : 'Требуется публикация или согласование Ч3.') : 'Проверить расписание R-02, кодировку R-08 и внешний вызов справочника.'}</dd><dt>Сохраняет силу</dt><dd>D3 · хранение в PostgreSQL по R-03. Источник и обоснование прежние.</dd></dl><div class="actions">${btn('Карточка D2', 'decision')}${btn('Исходное обсуждение', 'original', '', '', 'chat')}${btn('Открыть второй чат', 'chat', '2')}${btn('История H1', 'snapshot', '1')}</div>`)}
 ${
   !v2
     ? panel(
         'Новая версия требований',
         `<p class="desc">Примените подготовленную v2, чтобы увидеть изменения требований и состояние прежних согласований.</p><div class="actions">${btn('Загрузить BRD v2', 'upload', '2', 'primary', 'upload')}${btn('Выбрать локальный файл', 'file', '2')}</div>`,
       )
     : panel(
         'Сравнение BRD v1 → v2',
         table(
           ['Изменение', 'Прежний фрагмент', 'Новый фрагмент', 'Последствие'],
           [
             [
               pill('Изменено', 'orange'),
               sourceLink('R-02', 1) + '<p>Начало в 06:00</p>',
               sourceLink('R-02', 2) + '<p>Начало в 06:05</p>',
               'D2@1 и поток справочника требуют пересмотра.',
             ],
             [
               pill('Удалено', 'pink'),
               sourceLink('R-05', 1) + '<p>Экспорт в CSV</p>',
               '—',
               'Старая привязка выгрузки остаётся в H1.',
             ],
             [
               pill('Добавлено', 'green'),
               '—',
               sourceLink('R-08', 2) + '<p>Экспорт в CSV в UTF-8</p>',
               'Сводный отчёт и сервис формирования требуют подтверждения нового основания.',
             ],
           ],
         ) +
           '<p class="desc tight">Восемь требований сохранили исходный текст. Независимое согласование хранения сохраняется.</p>',
       )
 }
 ${v2 ? panel('Внешнее изменение модели', `<div class="badges">${tag('H1 → EXT-1')}${pill('Внешний снимок', 'blue')}</div><p class="desc tight">Подготовленный внешний снимок меняет интерфейс вызова источника справочника. Анализ только показывает последствия для действующей редакции.</p>${S.analyzed ? `${diff('H1 · HTTPS / 443', 'EXT-1 · HTTP / 80')}<p>Инициатор — Сервис загрузки данных. Конечная система — Система учёта подразделений. Незащищённый вызов нарушает ${sourceLink('SEC-01', 2)} и расходится с корпоративным каталогом.</p>${down('Различие снимков', 'downloads/external-change.json')}` : `<div class="actions">${btn('Сравнить внешний снимок', 'analyze', '', 'primary')}</div>`}`) : ''}
 ${S.analyzed ? panel('Пересмотр затронутой части', `${S.repair === 'none' ? '<p class="desc">Сохранить защищённый интерфейс, обновить расписание и основание экспорта.</p>' : diff('D2@1 · 06:00. Выгрузка по R-05. Внешний вариант предлагает HTTP/80.', 'D2@2 · 06:05–06:15. Оставить HTTPS/443. Указать UTF-8 для сводного отчёта по R-08.')}<div class="actions">${S.repair === 'none' || S.repair === 'rejected' ? btn(S.repair === 'rejected' ? 'Подготовить повторно' : 'Подготовить исправление', 'repair', '', 'primary') : S.repair === 'ready' ? btn('Принять исправление в Ч3', 'accept2', '', 'primary') + btn('Отклонить исправление', 'reject2', '', 'danger') : !S.review2 ? btn('Проверить изменённую часть', 'review2', '', 'primary') : btn('Публикация и согласование', 'go', 'release', 'primary')}${accepted ? btn('Открыть модель', 'go', 'model') : ''}</div>${S.repair === 'rejected' ? '<p class="desc">Предложение отклонено. Снимок H1 и черновик Ч2 сохранены.</p>' : ''}${S.review2 ? '<p class="desc tight">Проверены R-02, R-08 и SEC-01. Итоговое решение по редакции принимается отдельно.</p>' : ''}`) : ''}</div>`;
}
function release() {
  if (!S.draft)
    return empty(
      'Для публикации нужен принятый черновик',
      'Предложение приобретает собственную рабочую редакцию после явного решения архитектора.',
      'proposal',
      'К предложению',
    );
  const v = S.version,
    ready = v === 1 ? S.fixed : S.repair === 'accepted',
    published = S.pub === v,
    signed = S.approved === v,
    merged = S.merged === v;
  return `<div class="flow">${panel('Редакции задачи', `<dl><dt>Ветка</dt><dd class="code">task/SA-024</dd><dt>Рабочий черновик</dt><dd>${current()}</dd><dt>Опубликовано</dt><dd>${headLabel()}</dd><dt>Согласовано</dt><dd>${S.approved ? 'H' + S.approved + (S.approved < v ? ' · историческое согласование' : '') : 'Ожидает решения архитектора'}</dd></dl>${S.pub ? btn('Посмотреть снимок H' + S.pub, 'snapshot', S.pub) : ''}`)}
 ${panel('Публикация рабочей редакции', published ? callout('Опубликовано H' + v, 'Редакция доступна в истории ветки задачи.', 'ok') : `<p class="desc">Выберите принятую редакцию. Публикация меняет демонстрационный HEAD ветки задачи.</p><div class="actions"><label>Черновик <select id="draft-pick">${v === 1 ? (S.fixed ? '<option value="2">Ч2 · исправленный</option>' : '') + '<option value="1">Ч1 · первоначальный</option>' : ready ? '<option value="3">Ч3 · пересмотренный</option>' : '<option>Ожидается исправление</option>'}</select></label>${gated('Опубликовать редакцию', 'publish', v === 1 || ready, 'Сначала примите исправление в сценарии продолжения.')}</div><p class="desc tight">Ожидаемый HEAD · ${headLabel()}. Публикация Ч1 разрешена с замечанием R-02.</p>`)}
 ${panel('Итоговое согласование', `<p class="desc">Архитектор подтверждает конкретный опубликованный снимок по завершённым проверкам. Слияние выполняется отдельным действием.</p><div class="actions">${signed ? pill('Согласовано · H' + v, 'green') : gated(v === 2 ? 'Повторно согласовать H2' : 'Согласовать H1', 'approve', canApprove(), !published ? 'Опубликуйте исправленную редакцию.' : v === 2 ? 'Проверьте изменённую часть.' : 'Закройте замечание, подтвердите покрытие R-04 и проверьте N-01.')}${merged ? pill('Слияние выполнено', 'green') : gated('Имитировать слияние', 'merge', signed, 'Слияние доступно после итогового согласования.')}</div><div class="actions">${btn('Результаты проверок', 'go', 'checks')}${merged ? btn('Открыть итоговый комплект', 'go', 'kit', 'primary', 'box') : ''}</div>`)}
 </div>`;
}
function canApprove() {
  return (
    S.pub === S.version &&
    (S.version === 2
      ? S.review2
      : S.checked && S.checked && S.fixed && S.manual && S.assume === 'confirmed')
  );
}
function headLabel() {
  return S.pub ? 'H' + S.pub : S.early ? 'H0a · опубликован Ч1' : 'H0 · исходная база';
}
function kit() {
  const v = S.merged;
  return `<div class="flow">${panel(v ? 'Комплект согласованной редакции H' + v : 'Состав итогового комплекта', `<p class="desc">${v ? 'Семь артефактов из одного снимка модели. Архив включает обе схемы, их исходники и использованную версию BRD.' : 'Здесь появятся результаты одной согласованной редакции. Для открытия файлов опубликуйте, согласуйте и объедините снимок.'}</p>${v ? `<div class="actions">${down('Скачать комплект H' + v + ' · ZIP', 'downloads/reporting-H' + v + '.zip')}${btn('Сведения о снимке', 'snapshot', v)}</div>` : ''}`)}
 ${panel(
   'Артефакты A-01–A-07',
   table(
     ['ID', 'Содержимое', 'Формат', 'Действия'],
     REPORT.artifacts.map(([id, n, f]) => [
       artifactBadge(id),
       n,
       f.split('.').pop().toUpperCase(),
       v
         ? `<div class="actions">${btn('Просмотр', 'artifact', id, 'link')}${down('Скачать', artifactPath(f, v))}</div>`
         : pill('Ожидает согласования', 'neutral'),
     ]),
   ),
 )}<div class="actions">${v === 1 ? btn('Продолжить после перерыва', 'continue', '', 'primary', 'history') : btn('К публикации', 'go', 'release')}</div></div>`;
}
const artifactPath = (f, v) => (f.endsWith('.svg') ? 'assets/' + f : 'downloads/H' + v + '/' + f);
function snapshot(v) {
  showDialog(
    'Опубликованный снимок H' + v,
    `<dl><dt>Ветка задачи</dt><dd>task/SA-024</dd><dt>Источник</dt><dd>BRD v${v}</dd><dt>Черновик</dt><dd>Ч${v === 1 ? 2 : 3}</dd><dt>Справочник</dt><dd>${v === 1 ? '06:00' : '06:05'}–06:15 UTC · HTTPS/443</dd><dt>Состояние</dt><dd>${S.approved >= v ? 'Согласован архитектором' : 'Опубликован'}${S.version > v ? ' · историческая редакция' : ''}</dd></dl>${sourceLink('R-02', v)} ${S.merged >= v ? down('Комплект H' + v, 'downloads/reporting-H' + v + '.zip') : ''}`,
  );
}
