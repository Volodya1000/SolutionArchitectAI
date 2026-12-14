'use strict';
function issue(label, title, sub, act, value, color = 'orange') {
  return `<button class="issue" data-act="${act}" data-val="${value}"><span class="inline">${pill(label, color)}${icon('right')}</span><b>${title}</b><div class="desc">${sub}</div></button>`;
}
function performanceRisk() {
  return issue('Открытый риск · N-01', 'Время ответа ещё не измерено',
    'Проектирование можно продолжать. До согласования проверьте, укладывается ли отчёт в 5 секунд.',
    'question', '2');
}
function home() {
  const stages = designStages();
  const first = stages.findIndex((x) => !x[3]),
    done = stages.filter((x) => x[3]).length;
  const [actionTitle, actionSummary, actionLabel, action, value] = architectStep();
  const metric = (n, title, sym, c, page) =>
    `<button class="metric" data-act="${page === 'questions' ? 'questionlist' : 'go'}" data-val="${page === 'questions' ? 'open' : page}"><span><strong>${n}</strong><span class="label">${title}</span></span><span class="iconbox ${c}">${icon(sym)}</span></button>`;
  const recent = taskQuestions()
    .filter((q) => q.open && !(action === 'question' && q.id === value))
    .reverse()
    .slice(0, 2);
  const pending = recent.map((q) => issue(q.action, q.title, q.description, 'question', q.id, q.color));
  if (S.assume === 'accepted') pending.push(performanceRisk());
  if (S.invalid)
    pending.unshift(issue('Блокирует принятие', 'Отсутствует ссылка на интерфейс',
      'Исправьте запрос справочника в предложении.', 'go', 'proposal'));
  if (S.checked && !S.fixed)
    pending.unshift(issue('Блокирует согласование', 'Срок загрузки справочника',
      'Проверьте, к какому времени должен быть готов справочник.', 'go', 'checks'));
  const attention = pending.join('') || `<p class="desc">${action === 'question'
    ? 'Остался один вопрос. Он показан над счётчиками.'
    : !S.extracted ? 'Вопросы появятся после извлечения требований.'
      : 'Открытых вопросов по требованиям нет.'}</p>`;
  const total = REPORT.artifacts.length;
  return `<section class="hero"><img class="hero-art" src="assets/blueprint.svg" alt=""><div class="herotext"><div class="badges">${pill('<i class="dot"></i> ' + (S.merged === S.version ? 'Согласована' : 'В работе'))}</div><h2>Система формирования отчётности</h2><p>Архитектура загрузки продаж, формирования сводки и передачи отчёта внешнему получателю.</p></div></section>
 <section class="now-step" aria-labelledby="step-title"><span class="iconbox violet">${icon(action === 'question' ? 'chat' : 'route')}</span><div class="step-copy">${action === 'question' ? pill('Нужен ответ архитектора', 'orange') : '<small class="step-role">Ваш следующий шаг</small>'}<h2 id="step-title">${actionTitle}</h2><p>${actionSummary}</p></div>${btn(actionLabel, action, value, 'primary')}</section><div class="metrics">${metric(S.extracted ? reqs().length : 0, 'Требований в реестре', 'list', 'violet', 'req')}${metric(openQuestions(), 'Открытых вопросов', 'chat', 'orange', 'questions')}${metric(S.draft ? REPORT.views.length : 0, 'Схем в модели', 'split', 'blue', 'model')}${metric((S.merged ? total : 0) + '<small> из ' + total + '</small>', S.merged ? 'Артефактов в H' + S.merged : 'Согласованных артефактов', 'box', 'green', 'kit')}</div>
 <div class="columns"><section class="card"><div class="headrow"><h2>Ход проектирования</h2><span class="count">${done} из ${stages.length}</span></div><div class="progress">${stages.map((s, i) => `<i class="${s[3] ? 'done' : i === first ? 'current' : ''}"></i>`).join('')}</div>${stages.map(([t, d, pg, fin, sym], i) => `<button class="stage ${fin ? 'complete' : i === first ? 'active' : ''}" data-act="go" data-val="${pg}"><span class="stateicon">${icon(fin ? 'check' : sym)}</span><span><b>${t}</b>${fin ? '' : '<span class="desc">' + d + '</span>'}</span><span class="right">${fin ? 'Готово' : i === first ? 'В работе' : icon('right')}</span></button>`).join('')}</section>
 <div class="stack"><section class="card"><div class="headrow"><h2>${pending.length ? 'Требует внимания' : 'Состояние проекта'}</h2>${icon('activity')}</div>${attention}${S.extracted ? '<div class="attention-more">' + btn('Все вопросы (' + taskQuestions().length + ')', 'questionlist', 'all', 'link') + '</div>' : ''}</section>
 <section class="card"><div class="headrow"><h2>Обсуждения проекта</h2>${icon('chat')}</div>${row('Проектирование отчётности', 'Основной чат · требования и решения', 'chat', '1', 'chat')}${row('Продолжение работы', 'Контекст проекта и пересмотр редакции', 'chat', '2', 'history', 'blue')}</section></div></div>
 ${S.guide ? `<div class="hint guide">${icon('book')}<span><strong>Маршрут просмотра.</strong> Начните с вопросов или начните с загрузки BRD в деморежиме.</span><button class="plain" aria-label="Скрыть инструкцию" data-act="guide">${icon('x')}</button></div>` : ''}
 ${
   S.events.length
     ? '<div class="tight">' +
       details(
         'История проекта',
         S.events
           .slice()
           .reverse()
           .map((e) => '<p class="desc">' + esc(revisionText(e)) + '</p>')
           .join(''),
       ) +
       '</div>'
     : ''
 }`;
}
function projects() {
  return panel(
    'Доступные проекты',
    row(projectName, 'Открыть обзор проекта', 'openproject', '', 'folder'),
    btn('Новый проект', 'newproject', '', '', 'plus'),
  );
}
function newProjectForm() {
  const picker = document.querySelector('.project-picker[open]');
  if (picker) {
    picker.open = false;
    picker.querySelector('summary').focus();
  }
  showDialog(
    'Новый проект',
    `<form id="new-project" class="topic-form"><label>Название проекта<input name="projectName" required pattern=".*\\S.*" title="Введите название проекта" maxlength="100" placeholder="Например, Витрина продаж" autocomplete="off"></label><p class="desc">Это демонстрационная форма. Введённое название используется только для предпросмотра.</p><div class="actions"><button class="btn primary">Создать проект</button>${btn('Отмена', 'close')}</div></form>`,
  );
  modal.querySelector('[name="projectName"]').focus();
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
 ${supplementPanel()} ${panel('Обработка документа', `<p class="desc">При выборе файла сохраняется только его имя. Для разбора используется подготовленная копия BRD. Содержимое выбранного файла не читается.</p>${details('Версии и закрепление источника', 'Использованная версия остаётся доступна по ссылкам в решениях. Новая версия получает отдельные фрагменты и сравнение с предыдущей.')}${S.doc && v === 1 && S.merged < 1 ? '<div class="disabled-note">Версия v2 доступна на этапе продолжения после согласования H1.</div>' : ''}`)}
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
      )}${frags.map((s) => details(s, fragmentHtml(s))).join('')}${down('Скачать исходный BRD', 'downloads/BRD-v' + v + '.md')}`,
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
    `<div class="badges">${tag('BRD v' + v)}${tag(section)}${v !== S.version ? pill('Исторический источник', 'orange') : ''}</div>${REPORT.fragments[id] ? fragmentHtml(id) : '<blockquote>' + esc(quote) + '</blockquote>'}${details('Закреплённый источник', '<pre>BRD-v' + v + '.md\nSHA-256 ' + REPORT.hashes[v - 1] + '</pre>')}<div class="actions">${btn('Фрагменты документа', 'document', v)}${S.version === 2 && ['R-02', 'R-05', 'R-08'].includes(id) ? btn('Сравнить формулировки', 'reqdiff', id) : ''}${r ? btn('Обсудить требование', 'discuss', 'source|' + v + '|' + id) : ''}</div>`,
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
  const tabs = [
    ['functional', 'Функциональные'],
    ['nonfunctional', 'Нефункциональные'],
  ]
    .map(
      ([kind, title]) =>
        `<button aria-pressed="${S.reqKind === kind}" class="${S.reqKind === kind ? 'sel' : ''}" data-act="reqkind" data-val="${kind}">${title} <span>${reqs().filter((r) => r.kind === kind).length}</span></button>`,
    )
    .join('');
  return `<section class="panel" aria-label="Реестр требований">
    <div class="register-tools">
      <div class="tabs req-tabs" aria-label="Вид требований">${tabs}</div>
      <input class="search" id="req-search" type="search" aria-label="Поиск по ID, названию или тексту требования в текущей вкладке" placeholder="Поиск по ID, названию или тексту">
      ${tag('BRD v' + S.version)}
      ${S.version === 2 ? btn('Сравнить версии BRD', 'go', 'resume') : ''}
    </div>
    <div class="register" id="req-rows">${reqTable('')}</div>
  </section>`;
}
function requirementState(id) {
  const question = taskQuestions().find((q) => q.requirement === id);
  if (!question) return pill('Из документа', 'blue');
  if (question.open)
    return btn(id === 'R-04' ? 'Ответить на вопрос' : 'Рассмотреть допущение',
      'question', question.id, 'req-pending', 'help');
  if (id === 'R-04' && !S.manual) return pill('Ответ сохранён · нужна проверка', 'orange');
  if (id === 'N-01' && S.assume === 'accepted') return pill('Нужен замер', 'orange');
  return pill('Подтверждено человеком', 'green');
}
function reqTable(query) {
  const term = query.trim().toLowerCase();
  const req = reqs().filter(
    (r) => r.kind === S.reqKind && [r.id, r.title, r.text].some((field) => field.toLowerCase().includes(term)),
  );
  return req.length
    ? table(
        ['ID', 'Требование', 'Состояние', 'Источник и обсуждение'],
        req.map((r) => [
          tag(r.id),
          `<b>${r.title}</b><div class="desc">${esc(r.text)}</div>`,
          requirementState(r.id),
          `<div class="req-actions"><button type="button" class="req-source" data-act="source" data-val="${S.version}|${esc(r.id)}" aria-label="Открыть цитату ${esc(r.id)} из BRD версии ${S.version}">${icon('doc')}Открыть цитату</button><button type="button" class="req-discuss" data-act="discuss" data-val="source|${S.version}|${esc(r.id)}" aria-label="Обсудить требование ${esc(r.id)}">${icon('chat')}Обсудить</button></div>`,
        ]),
      )
    : '<p class="desc">В этой вкладке совпадений нет.</p>';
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
              : 'Ответственность и проверка зафиксированы в журнале решений.'),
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
  const title = first ? reportDateQuestion : 'Подтверждено ли время ответа?';
  const body = first
    ? 'В отчёте доступны продажи за последние 30 дней. Уточните для требования R-04, как сервис должен ответить на запрос за более ранний день.'
    : S.assume === 'confirmed'
      ? 'Архитектор подтвердил результат контрольного прогона для 10 одновременных аналитиков.'
      : 'Отчёт должен быть готов за 5 секунд. Замера для 10 одновременных аналитиков пока нет.';
  showDialog(
    (first ? 'Q-01' : 'Q-02') + ' · ' + title,
    `<p>${body}</p><div class="tight">${sourceLink(id, 1)}</div>${callout(first ? 'Подготовленный ответ архитектора' : 'Допущение и ответственность', first ? REPORT.q1 : REPORT.q2)}${first || S.assume === 'confirmed' ? '' : `<p class="desc tight">${REPORT.risk}</p>`}<div class="actions">${done ? pill(first ? 'Ответ сохранён' : S.assume === 'confirmed' ? 'Замер подтверждён' : 'Допущение принято · нужен замер', first || S.assume === 'confirmed' ? 'green' : 'orange') : btn(first ? 'Сохранить ответ' : 'Принять допущение', first ? 'answer' : 'assume', '', 'primary')}${!first && S.assume === 'accepted' && S.checked ? btn('К проверкам', 'go', 'checks') : ''}${done ? btn('К обсуждению', 'chat', '1') : ''}</div>`,
  );
}
const message = (who, body, extra = '', model = '') =>
  `<article class="msg ${who === 'Архитектор' ? 'user' : ''}"><span class="avatar">${who === 'Архитектор' ? 'Вы' : 'AI'}</span><div><div class="author"> ${who === 'Архитектор' ? 'Вы · Архитектор' : 'ИИ-ассистент'}${model ? ' · ' + esc(model) : ''}</div><p>${body}</p>${extra}</div></article>`;
function contextKey() {
  return S.context?.key || (Array.isArray(S.context?.link) ? S.context.link.join('|') : '');
}
function sketchFigure(sketch) {
  const { view, revision } = sketch;
  return `<figure class="sketch"><figcaption><b>${viewName(view)}</b><small>Эскиз загрузки · вариант ${revision}</small></figcaption><img src="assets/sketch-${assetStem(view)}-${revision}.svg" alt="${viewName(view)}. ${view === 0 ? 'Данные справочника идут из системы учёта к загрузчику.' : 'Загрузчик вызывает систему учёта.'} ${revision === 2 ? 'Указано условие готовности справочника.' : ''}"><div class="actions">${btn('Рассмотреть схему', 'showsketch', view + '|' + revision, 'link')}${revision === 2 ? btn('Сравнить эскизы', 'imagecompare', 'sketch|' + view, 'link', 'split') : ''}${revision === 1 && S.chat === 1 && !S.draft ? btn('Уточнить порядок загрузки', 'sketch', view + '|2', 'link') : ''}</div></figure>`;
}
function showSketch(value) {
  const [view, revision] = value.split('|').map(Number);
  showDialog(
    viewName(view) + ' · эскиз',
    `<div class="sketch-wide"><img src="assets/sketch-${assetStem(view)}-${revision}.svg" alt="${viewName(view)}"></div><p>${view === 0 ? 'Стрелки показывают движение справочника и продаж.' : 'Стрелки идут от инициатора запроса к вызываемой системе.'}</p><div class="actions">${revision === 2 ? btn('Сравнить эскизы', 'imagecompare', 'sketch|' + view, '', 'split') : ''}${down('Скачать эскиз', 'assets/sketch-' + assetStem(view) + '-' + revision + '.svg')}${btn('Полная схема примера', 'artifact', view === 0 ? 'A-03' : 'A-05')}</div>`,
    true,
  );
}
function requestSketch(value, prompt) {
  if (!S.extracted || S.chat !== 1) return;
  const [view, revision] = value.split('|').map(Number);
  const text =
    prompt ||
    (revision === 1
      ? 'Покажи эскиз: ' + viewName(view) + '.'
      : 'Покажи на схеме, когда можно начинать обработку продаж.');
  const answer =
    revision === 2
      ? 'Добавил условие R-02. Продажи ожидают в Kafka до готовности полного справочника. Этот вариант можно учесть при подготовке предложения.'
      : view === 0
        ? 'Вот два входящих потока. Справочник поступает от системы учёта, продажи поступают из Kafka.'
        : 'Инициатор обоих обращений — сервис загрузки данных. Он читает справочник по HTTPS и получает продажи через Kafka поверх TLS.';
  const topic = contextKey();
  S.logs[0].push({ user: true, text, topic });
  draftInput[0] = '';
  save();
  run('Подготовка эскиза', answer, () => {
    S.logs[0].push({
      user: false,
      model: modelConfig.model,
      text: answer,
      topic,
      sketch: { view, revision },
    });
    if (revision === 2 && !S.draft) S.sketchGuard = true;
    render();
    scrollConversation();
  });
}
function scrollConversation() {
  const list = document.querySelector('.messages');
  if (list) list.scrollTop = list.scrollHeight;
}
function chat() {
  const two = S.chat === 2,
    key = contextKey(),
    context = S.context;
  const ref = context?.link,
    selected = ref?.[0] === 'source' ? ref[1].split('|') : null;
  const requirement = selected && reqs(Number(selected[0])).find((r) => r.id === selected[1]);
  const purpose = two
    ? 'Сравните новые требования с принятыми решениями и проверьте изменения после публикации.'
    : S.draft
      ? 'Обсуждение и эскизы не меняют принятый черновик.'
      : 'Эскизы можно уточнять в чате. Модель изменится только после принятия предложения.';
  const intro = key
    ? message(
        'Ассистент',
        requirement
          ? 'Обсуждаем ' +
              esc(requirement.id) +
              ' по BRD v' +
              selected[0] +
              '. Что нужно уточнить для проектирования?'
          : 'Обсуждаем тему «' + esc(context.label) + '».',
      )
    : message(
        'Ассистент',
        two
          ? S.draft
            ? 'Решение о загрузке справочника связывает способ загрузки с доступностью источника. Можно открыть его основание или проверить изменения после публикации.'
            : 'Здесь сохраняется контекст пересмотра проекта. Первое решение появится после принятия предложения.'
          : !S.doc
            ? 'Сначала загрузите бизнес-требования к системе отчётности.'
            : !S.extracted
              ? 'Документ готов к чтению. Извлеките требования, чтобы перейти к вопросам и эскизам.'
              : openQuestions()
                ? 'Для начала уточним поведение отчёта за пределами 30-дневного окна и основание для оценки времени ответа.'
                : 'Уточнения сохранены. Можно обсудить оба представления модели и перейти к предложению.',
      );
  const actions = [];
  if (key) {
    if (requirement && ['R-04', 'N-01'].includes(requirement.id))
      actions.push(
        btn('Открыть связанный вопрос', 'question', requirement.id === 'R-04' ? '1' : '2'),
      );
    if (requirement) actions.push(btn('Уточнить смысл требования', 'askreq'));
    if (context.closed) actions.length = 0;
    actions.push(btn(context.closed ? 'Возобновить тему' : 'Завершить тему', 'toggletopic'));
    actions.push(btn('К обсуждению проекта', 'chat', S.chat, 'link'));
  } else if (two) {
    if (S.draft) actions.push(btn('Почему выбрали расписание?', 'askwhy'));
    if (S.pub)
      actions.push(
        btn(
          S.analyzed ? 'Открыть разбор коммита' : 'Проверить внешний коммит',
          S.analyzed ? 'go' : 'analyze',
          S.analyzed ? 'resume' : '',
        ),
      );
    actions.push(btn('Открыть сводку продолжения', 'go', 'resume'));
  } else if (!S.extracted)
    actions.push(
      btn(
        S.doc ? 'Извлечь требования' : 'Загрузить BRD',
        S.doc ? 'extract' : 'upload',
        S.doc ? '' : '1',
        'primary',
      ),
    );
  else {
    if (!S.answer) actions.push(btn('Ответить на вопрос о дате отчёта', 'question', '1'));
    if (S.assume === 'open') actions.push(btn('Рассмотреть допущение', 'question', '2'));
    if (S.answer || S.assume !== 'open')
      actions.push(btn('Подготовить дополнение к BRD', 'editnote'));
    actions.push(
      btn('Показать потоки данных', 'sketch', '0|1'),
      btn('Показать взаимодействия', 'sketch', '1|1'),
    );
    if (!S.draft && !openQuestions() && !['ready', 'revised'].includes(S.proposal))
      actions.push(btn('Подготовить предложение', 'generate', '', 'primary'));
    if (S.sketchGuard && !S.draft && S.proposal === 'ready')
      actions.push(btn('Учесть правку эскиза в предложении', 'revision'));
    if (S.draft || ['ready', 'revised'].includes(S.proposal))
      actions.push(
        btn(
          S.draft ? 'Открыть принятую модель' : 'Рассмотреть предложение',
          'go',
          S.draft ? 'model' : 'proposal',
          'primary',
        ),
      );
  }
  const msgs = S.logs[S.chat - 1]
    .filter((m) => (m.topic || '') === key)
    .map((m) =>
      message(
        m.user ? 'Архитектор' : 'Ассистент',
        esc(m.user ? m.text : revisionText(m.text)),
        m.sketch
          ? sketchFigure(m.sketch)
          : m.link
            ? btn(revisionText(m.link[0]), m.link[1], m.link[2] || '', 'link')
            : '',
        m.user ? '' : m.model,
      ),
    )
    .join('');
  const focus = key
    ? `<section class="thread-focus"><small>${context.closed ? 'Завершённая тема' : 'Предмет обсуждения'}</small><h3>${esc(requirement ? requirement.id + ' · ' + requirement.title : context.label)}</h3>${requirement ? '<p>' + esc(requirement.text) + '</p>' : ''}${ref ? btn('Открыть основание', ...ref, 'link') : ''}</section>`
    : '';
  const historyTools =
    '<div class="actions">' +
    btn('Новая тема', 'newtopic', '', '', 'chat') +
    btn('История обсуждений', 'history', '', '', 'history') +
    '</div>';
  return `<div class="discussion-tools"><div class="tabs"><button data-act="chat" data-val="1" class="${two ? '' : 'sel'}">Проектирование отчётности</button><button data-act="chat" data-val="2" class="${two ? 'sel' : ''}">Продолжение работы</button></div>${historyTools}</div><div class="chatgrid"><div class="stack"><section class="panel" aria-label="Диалог"><div class="chat-intro"><p class="desc">${purpose}</p>${chatModelButton()}</div>${focus}<div class="messages" aria-label="Сообщения">${intro}${msgs}</div><div class="chips tight">${actions.join('')}</div>${context?.closed ? '' : `<form class="composer" id="compose"><textarea name="message" aria-label="Сообщение архитектора" placeholder="${key ? 'Напишите об этом объекте…' : 'Попросите ассистента или уточните решение…'}" maxlength="1800">${esc(draftInput[S.chat - 1])}</textarea><div class="headrow"><span class="attachment-hint"><button type="button" class="iconbtn" aria-label="Прикрепить файл или изображение" aria-describedby="attachment-note" disabled>${icon('paperclip')}</button><small id="attachment-note">Вложения недоступны · ответы подготовлены</small></span><button class="btn primary">Отправить</button></div></form>`}</section></div><div class="stack">${panel('Контекст проекта', `<dl><dt>Проект</dt><dd>${projectName}</dd><dt>Рабочая модель</dt><dd>${current()}</dd><dt>Опубликовано</dt><dd>${headLabel()}</dd><dt>Источник</dt><dd>${S.doc ? 'BRD v' + S.version : 'Ожидает загрузки'}</dd></dl>${S.extracted ? btn('Вопросы проекта · ' + openQuestions() + ' открыто', 'questionlist', openQuestions() ? 'open' : 'all', 'link') : ''}${S.assume === 'accepted' ? '<div class="tight">' + performanceRisk() + '</div>' : ''}${S.draft ? row('Загрузка справочника', 'Принятое решение и исходное обсуждение', 'decision', '', 'history') : ''}`)}</div></div>`;
}
function proposal() {
  if (!S.extracted || openQuestions())
    return empty(
      'Для предложения нужны уточнения',
      'Подтвердите поведение сервиса по R-04 и решите, как учесть отсутствие замеров по N-01.',
      S.extracted ? 'questions' : 'docs',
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
      `${tag('П-01 · исходная модель')}${diff('В корпоративном каталоге определён интерфейс системы учёта подразделений.', 'Операция добавления связи «Запрос справочника» ссылается на отсутствующий интерфейс.')}${callout('Нарушение · отсутствующая ссылка', 'Место ошибки — запрос_справочника.interface_id. Кандидат сохранён для исправления. Для применения исправьте ссылку на интерфейс в каталоге.', 'error')}<div class="actions">${gated('Принять все решения в черновик', 'accept', false, 'Восстановите ссылку на интерфейс из каталога.')}${btn('Исправить ссылку в кандидате', 'repairref', '', 'primary')}${sourceLink('Корпоративный контекст', 1)}</div>`,
    );

  const sketches = [0, 1]
    .filter((view) =>
      S.logs[0].some((entry) => entry.sketch?.view === view && entry.sketch.revision === 2),
    )
    .map((view) =>
      btn('Сравнить эскизы · ' + viewName(view), 'imagecompare', 'sketch|' + view, '', 'split'),
    )
    .join('');
  const scope = accepted
    ? `Решения сохранены в черновике №1. ${S.pub || S.early ? 'Публикация выполняется отдельно.' : 'Публикаций пока нет.'}`
    : 'В черновик войдут два сервиса, рабочая база данных и связи на обеих схемах. Публикация выполняется отдельно.';
  return `<div class="flow">${panel('Загрузка продаж и справочника', `<div class="badges">${tag('П-01' + (S.revised ? ' · редакция 2' : ' · редакция 1'))}${pill(accepted ? 'Принято в черновик' : rejected ? 'Отклонено' : 'Предложение ИИ', accepted ? 'green' : rejected ? 'pink' : 'violet')}${tag('Исходная модель')}</div><p class="tight">Получать события продаж через корпоративный Kafka. Полный справочник запрашивать из системы учёта подразделений по расписанию.</p>${details('Основание и альтернатива', `<p>${REPORT.decisions[1].basis}. Система продаж публикует каждую завершённую продажу. Справочник доступен к 05:45 по HTTPS.</p><p>Альтернатива — опрашивать продажи по HTTP. В каталоге такой интерфейс отсутствует, а интервал опроса может нарушить минутную задержку. Kafka уже хранит события для повторного получения.</p>`)}${sourceGroup(['R-01', 'R-02', 'ARCH-01', 'Корпоративный контекст'], 1)}`)}
 ${panel(
   'Загрузка справочника и продаж · решение D2',
   `${diff('Нет потока в загрузчик. Режим чтения справочника не задан.', 'Kafka → Сервис загрузки данных. Полный справочник ежедневно в 06:00 UTC по HTTPS/443.' + (S.revised ? ' Обработку продаж начать после готовности справочника.' : ''))}
 ${sketches ? '<div class="actions">' + sketches + '</div>' : ''}
 ${details('Операции, представления и проверка кандидата', `<dl><dt>Добавить</dt><dd>Сервис загрузки данных, Сервис формирования отчётности и рабочую БД</dd><dt>Связи</dt><dd>Получение продаж, получение справочника и запрос справочника</dd><dt>Схемы</dt><dd>Потоки данных и межсистемные взаимодействия</dd><dt>Проверка Domain</dt><dd>Пройдена. ID уникальны, концы связей доступны, обязательные свойства заданы.</dd></dl>`)}
 ${accepted ? '' : details('Все решения и их основания', choices)}
 ${rejected ? '' : `<div class="proposal-scope"><h3>${accepted ? 'Предложение принято' : 'Что войдёт в черновик'}</h3>
 <p>${scope}</p>${S.assume === 'accepted' ? '<p class="proposal-risk">Открытый риск · N-01. Замер должен подтвердить, что отчёт формируется за 5 секунд.</p>' : ''}</div>`}
 ${rejected ? callout('Сохранена исходная модель', 'Причина отказа: ' + esc(S.rejection), 'warn') : ''}<div class="actions">${accepted ? btn('Открыть модель и схемы', 'go', 'model', 'primary', 'split') + btn('Перейти к проверкам', 'go', 'checks') : rejected ? btn('Подготовить повторно', 'generate', '', 'primary') : btn('Принять все ' + REPORT.decisions.length + ' решений в черновик', 'accept', '', 'primary', 'check') + btn('Запросить изменение', 'revise') + btn('Отклонить', 'reject', '', 'danger')}</div>`,
 )}
 ${accepted ? panel('Реестр решений', choices) : ''}</div>`;
}

const viewName = (i) => (i === 0 ? 'Потоки данных' : 'Межсистемные взаимодействия');
const assetStem = (i) => (i === 0 ? 'data-flow' : 'interactions');

const zoomLevels = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 3, 4];
function diagramViewer(i, scale, modelView = false, large = false) {
  const name = viewName(i),
    file = 'assets/' + assetStem(i);
  const width = i === 0 ? 1582 : 1237;
  const options = ['fit', ...zoomLevels.map(String)]
    .map(
      (v) =>
        `<option value="${v}" ${v === scale ? 'selected' : ''}>${v === 'fit' ? 'По ширине' : Math.round(Number(v) * 100) + '%'}</option>`,
    )
    .join('');
  const info = modelView
    ? `<div class="badges">${artifactBadge(i === 0 ? 'A-03' : 'A-05')}</div>`
    : '';
  const expand = modelView && !large ? ib('Развернуть схему', 'expand', 'expand') : '';
  return `<section class="diagram-viewer" data-model-view="${modelView}"><div class="diagram-tools">${info}<label>Масштаб <select data-zoom>${options}</select></label><small>Ctrl или ⌘ + колесо мыши</small>${btn('Код PlantUML', 'diagramcode', i, '', 'code')}${expand}</div><div class="canvas" tabindex="0" aria-label="Область просмотра схемы"><img draggable="false" alt="${name}" src="${file}.svg" style="width:${scale === 'fit' ? '100%' : Number(scale) * width + 'px'}"></div></section>`;
}
function diagramCode(value) {
  const i = Number(value);
  showDialog(
    'Код PlantUML · ' + viewName(i),
    `<textarea class="puml-source" aria-label="Исходный код PlantUML" spellcheck="false" readonly>${esc(REPORT.diagramSources[i])}</textarea><div class="actions">${btn('Скопировать код', 'copydiagram', '', 'primary', 'code')}${down('Скачать исходник .puml', 'assets/' + assetStem(i) + '.puml')}</div>`,
    true,
  );
}
async function copyDiagram() {
  const source = modal.querySelector('.puml-source');
  try {
    await navigator.clipboard.writeText(source.value);
  } catch {
    source.focus();
    source.select();
    if (!document.execCommand('copy'))
      return toast('Код выделен. Нажмите Ctrl+C или ⌘C, чтобы скопировать.');
  }
  toast('Код PlantUML скопирован');
}
function setDiagramZoom(viewer, scale, pointer) {
  const canvas = viewer.querySelector('.canvas'),
    img = canvas.querySelector('img');
  const before = img.getBoundingClientRect();
  if (!img.naturalWidth || !before.width) return;
  const x = pointer?.clientX ?? before.left,
    y = pointer?.clientY ?? before.top;
  const fractionX = (x - before.left) / before.width,
    fractionY = (y - before.top) / before.height;
  img.style.width = scale === 'fit' ? '100%' : img.naturalWidth * Number(scale) + 'px';
  const after = img.getBoundingClientRect();
  canvas.scrollLeft += after.left + fractionX * after.width - x;
  canvas.scrollTop += after.top + fractionY * after.height - y;
  viewer.querySelector('[data-zoom]').value = scale;
  if (viewer.dataset.modelView === 'true') {
    S.zoom = scale;
    save();
  }
}
function wheelDiagram(e) {
  const canvas = e.target.closest('.diagram-viewer .canvas');
  if (!canvas || !(e.ctrlKey || e.metaKey) || e.deltaY === 0) return;
  e.preventDefault();
  const img = canvas.querySelector('img');
  if (!img.naturalWidth) return;
  const current = img.getBoundingClientRect().width / img.naturalWidth;
  const next =
    e.deltaY < 0
      ? zoomLevels.find((v) => v > current + 0.001)
      : zoomLevels
          .slice()
          .reverse()
          .find((v) => v < current - 0.001);
  if (next !== undefined) setDiagramZoom(canvas.closest('.diagram-viewer'), String(next), e);
}
function canvas(i, large = false) {
  const file = 'assets/' + assetStem(i);
  return `${diagramViewer(i, S.zoom, true, large)}<p class="desc tight">${i === 0 ? 'Стрелка потока показывает движение данных. Справочник идёт от системы учёта подразделений к загрузчику.' : 'Стрелка взаимодействия указывает вызов. Сервис загрузки данных инициирует запрос к системе учёта подразделений по HTTPS/443.'}</p><div class="actions">${down('Скачать диаграмму в SVG', file + '.svg')}${down('Скачать PlantUML', file + '.puml')}${btn('Свойства загрузчика', 'object', 'загрузчик', '', 'model')}</div>`;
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
      'До принятия предложения можно запросить оба эскиза в обсуждении. После принятия здесь появятся полные схемы, матрицы и общие объекты.',
      'chat',
      'Открыть обсуждение',
    );
  const i = S.view;
  const nav = `<div class="tabs">${[
    ['diagram', 'Диаграмма'],
    ['matrix', 'Матрица связей'],
    ['catalog', 'Каталог объектов'],
  ]
    .map(
      ([v, t]) =>
        `<button class="${S.tab === v ? 'sel' : ''}" aria-pressed="${S.tab === v}" data-act="modeltab" data-val="${v}">${t}</button>`,
    )
    .join('')}</div>`;
  const catalog = REPORT.objects.filter((o) => (i === 0 ? o.kind === 'data' : o.kind !== 'data'));
  const status = S.pub === S.version && S.pub ? 'Опубликовано · H' + S.pub : current();
  const views = [0, 1].map((v) =>
    `<button class="tile ${v === i ? 'selected' : ''}" aria-pressed="${v === i}" data-act="view" data-val="${v}">
      <span class="iconbox ${v === 0 ? 'violet' : 'blue'}">${icon(v === 0 ? 'layers' : 'split')}</span>
      <span><b>${viewName(v)}</b><small>${v === 0 ? 'Каталог данных и направления потоков' : 'Каталог систем и технические вызовы'}</small></span>
      ${v === i ? '<span class="end">' + icon('check') + '</span>' : ''}
    </button>`).join('');
  return `<div class="flow"><section class="panel model-panel" aria-label="Представления модели">
    <div class="model-selector">
      <div class="model-location"><div class="crumb">${icon('folder')}Системы / Отчётность</div>${pill(status, 'blue')}</div>
      <div class="grid2">${views}</div>
    </div>
    ${nav}${
      S.tab === 'diagram' ? '' : artifactBadge(i === 0 ? 'A-02' : 'A-04')
    }${S.tab === 'diagram'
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
            )}
 </section>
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
  const version = S.repair === 'accepted' ? 2 : 1;
  const sources = [], otherRefs = [];
  for (const id of o.provenance.основания || []) {
    const code = id === 'R-05' && version === 2 ? 'R-08' : id;
    if (reqs(version).some((r) => r.id === code) || REPORT.rules[code]) sources.push(code);
    else otherRefs.push(tag(code));
  }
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
      `<pre>${o.id}</pre><p>Контроль · ${S.version === 2 && !S.review2 && ['загрузчик', 'сводный_отчет'].includes(o.alias) ? 'Требует проверки' : o.alias === 'загрузчик' && S.checked && !S.fixed ? 'Нарушение' : S.checked && S.fixed ? 'Подтверждено' : 'Требует проверки'}</p><p class="desc">${esc(o.provenance.тип)} · ${esc(o.provenance.фрагмент || 'Основания в закреплённом контексте')}</p>${sourceGroup(sources, version)}${otherRefs.length ? '<div class="chips">' + otherRefs.join('') + '</div>' : ''}`,
    )}<h3 class="tight">Используется в представлениях</h3>${uses.map(([v, i]) => row(viewName(i), 'Общий объект модели', 'view', i, 'split')).join('') || '<p class="desc">Объект доступен в каталоге этой редакции.</p>'}<div class="actions">${btn('Обсудить объект', 'discuss', 'object|' + o.id, '', 'chat')}</div>`,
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
      `${callout(S.review2 ? 'Проверки черновика №3 пройдены' : 'Требуется пересмотр', S.review2 ? 'Граф и интерфейс справочника согласованы с R-02 и SEC-01. Архитектор подтвердил пересмотр экспорта R-08.' : 'H1 сохраняет прежние результаты. Для новых входов нужны сравнение и проверка затронутых решений.', S.review2 ? 'ok' : 'warn')}<div class="actions">${btn('Открыть пересмотр', 'go', 'resume', 'primary')}${btn('Решение о загрузке справочника', 'decision', '', '', 'layers')}</div>`,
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
         `${S.fixed ? callout('R-02 · Срок завершения указан', 'Черновик №2 фиксирует готовность справочника до 06:15 UTC.<div class="actions">' + btn('Решение о загрузке справочника', 'decision', '1', '', 'layers') + '</div>', 'ok') : callout('Блокирует согласование · R-02', 'У потока «Получение справочника» задан старт в 06:00, но отсутствует крайний срок готовности. Незавершённая загрузка может задержать обработку продаж.' + '<div class="actions">' + sourceLink('R-02', 1) + btn('Рассмотреть исправление', 'fixreview', '', 'primary') + btn('Решение о загрузке справочника', 'decision', '1', '', 'layers') + '</div>', 'error')}
 <div class="line"></div>${item('R-04 · Выбор даты и пустая сводка', manual ? 'Подтверждено человеком' : 'Ручная проверка', manual ? 'green' : 'orange')}<p class="desc tight">${manual ? REPORT.coverage : 'Не проверено (требует ручной верификации). Для итогового согласования укажите покрытие объектами.'}</p>${manual ? '' : btn('Проверить покрытие', 'manualreview')}
 <div class="line"></div>${item('N-01 · Гипотеза о производительности', confirmed ? 'Риск закрыт' : 'Подлежит верификации', confirmed ? 'green' : 'orange')}<p class="desc tight">${confirmed ? 'В реестре уточнений и журнале проверок записано подтверждение по демонстрационному протоколу.' : REPORT.risk}</p>${confirmed ? '' : btn('Сверить результат замера', 'measure')}
 ${details('Полный журнал проверок', item('Уникальность ID и существование ссылок', 'Пройдено', 'green') + item('Корпоративный доступ и второй фактор · SEC-05', 'Пройдено', 'green') + item('Обязательные пути и роли источников', 'Пройдено', 'green') + item('Бизнес-прокси для клиентского профиля 24/7', 'Не применимо', 'neutral') + item('Срок готовности справочника · R-02', S.fixed ? 'Пройдено' : 'Нарушение', S.fixed ? 'green' : 'pink') + item('Риск превышения времени ответа · гипотеза ИИ', confirmed ? 'Снят человеком' : 'Требует проверки', confirmed ? 'green' : 'orange'))}`,
       )
     : ''
 }<div class="actions">${btn('К публикации', 'go', 'release', '', 'branch')}</div></div>`;
}
function decision(version) {
  if (!S.draft) {
    showDialog(
      'Решение №2 о загрузке справочника',
      '<p>Решение появится после принятия предложения П-01.</p>',
    );
    return;
  }
  const changed = version !== '1' && S.repair === 'accepted';
  showDialog(
    'Решение №2 · Загрузка справочника',
    `<div class="badges">${tag(changed ? 'решение №2, редакция 2' : 'решение №2, редакция 1')}${pill(S.version === 2 && !changed ? 'Требует пересмотра' : 'Принято', S.version === 2 && !changed ? 'orange' : 'green')}</div><p class="tight">Продажи поступают через Kafka. Полный справочник загружается ежедневно в ${changed ? '06:05' : '06:00'} UTC.</p><dl><dt>Причина</dt><dd>Источник предоставляет полный справочник к 05:45. Требования разделяют события продаж и ежедневное обновление.</dd><dt>Автор решения</dt><dd>Архитектор</dd><dt>Редакция</dt><dd>${changed ? 'Черновик №3 · BRD v2' : 'Черновик №1 · BRD v1'}</dd><dt>Альтернатива</dt><dd>Опрос продаж по HTTP потребовал бы отсутствующего интерфейса.</dd></dl><div class="actions">${sourceLink('R-02', changed ? 2 : 1)}${btn('Исходное обсуждение · M1', 'original', '', '', 'chat')}</div>`,
  );
}

function compareRequirement(key) {
  const schedule = key === 'R-02',
    beforeId = schedule ? 'R-02' : 'R-05',
    afterId = schedule ? 'R-02' : 'R-08';
  const before = reqs(1).find((r) => r.id === beforeId),
    after = reqs(2).find((r) => r.id === afterId);
  function side(r, version, change, mark) {
    const quote = esc(r.text);
    const text = change ? quote.replace(change, `<${mark}>${change}</${mark}>`) : quote;
    return `<section class="quote-version"><span class="overline">${version === 1 ? '− Было' : '＋ Стало'} · BRD v${version}</span><h3>${esc(r.title)}</h3><p>${text}</p>${sourceLink(r.id, version)}</section>`;
  }
  showDialog(
    schedule ? 'Изменение требования R-02' : 'Замена требования R-05 на R-08',
    `<p class="desc">${schedule ? 'Изменилось время начала загрузки. Срок завершения остался прежним.' : 'В новой версии требование об экспорте получило другой ID. В формулировку добавлено условие о кодировке.'}</p><div class="word-diff">${side(before, 1, schedule ? '06:00' : '', 'del')}${side(after, 2, schedule ? '06:05' : 'в кодировке UTF-8', 'ins')}</div>`,
    true,
  );
}

function resume() {
  if (S.merged < 1 && !S.pub)
    return panel(
      'Контекст второго чата',
      `<p class="desc">В этом проекте два независимых обсуждения. ${S.draft ? 'Решение о загрузке справочника уже принято в рабочем черновике.' : 'Архитектурное решение ещё не принято.'} Пересмотр BRD открывается после согласования и слияния H1.</p><div class="actions">${S.draft ? btn('Ранее принятое решение', 'decision') : ''}${btn('Продолжить текущий этап', 'go', next()[1], 'primary')}</div>`,
    );
  const v2 = S.version === 2,
    accepted = S.repair === 'accepted';
  return `<div class="flow">${panel('Контекст после перерыва', `<div class="badges">${tag('Продолжение работы')}${tag('Опубликовано H' + S.pub)}${pill(v2 && S.approved < 2 ? 'Частичный пересмотр' : S.approved ? 'Согласовано' : 'Опубликовано', 'blue')}</div><dl><dt>Принятое решение</dt><dd>В первой редакции решения «Загрузка справочника» архитектор выбрал Kafka для продаж и ежедневную загрузку справочника в 06:00 UTC. Источник готовит данные к 05:45. Основание — ${sourceLink('R-02', 1)}.</dd><dt>Действующая база</dt><dd>${v2 ? 'BRD v2 · ' + current() : 'BRD v1 · опубликованная редакция 1'}</dd><dt>Открыто</dt><dd>${!v2 ? 'Ожидается новая редакция BRD.' : S.review2 ? 'Затронутые проверки пройдены. ' + (S.merged === 2 ? 'H2 согласована.' : 'Требуется публикация или согласование черновика №3.') : 'Проверить расписание R-02, кодировку R-08 и внешний вызов справочника.'}</dd><dt>Сохраняет силу</dt><dd>Решение о хранении данных в PostgreSQL по R-03. Источник и обоснование прежние.</dd></dl><div class="actions">${btn('Решение о загрузке справочника', 'decision', '', '', 'layers')}${btn('Исходное обсуждение', 'original', '', '', 'chat')}${btn('Открыть второй чат', 'chat', '2')}${btn('История H1', 'snapshot', '1')}</div>`)}
 ${
   !v2
     ? panel(
         'Новая версия требований',
         `<p class="desc">Примените подготовленную v2, чтобы увидеть изменения требований и состояние прежних согласований.</p><div class="actions">${S.merged ? btn('Загрузить BRD v2', 'upload', '2', 'primary', 'upload') + btn('Выбрать локальный файл', 'file', '2') : btn('Согласовать текущую редакцию', 'go', 'release')}</div>`,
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
               'Решение о загрузке справочника требует пересмотра.<br>' +
                 btn('Сравнить текст', 'reqdiff', 'R-02', 'link'),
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
               'Проверьте новое основание экспорта.<br>' +
                 btn('Сравнить с прежним требованием', 'reqdiff', 'R-08', 'link'),
             ],
           ],
         ) +
           '<p class="desc tight">Восемь требований сохранили исходный текст. Независимое согласование хранения сохраняется.</p>',
       )
 }
 ${S.pub ? panel('Внешний коммит модели', `<div class="badges">${tag('H1 → EXT-1')}${pill('Внешний снимок', 'blue')}</div><p class="desc tight">Архитектор изменил вызов справочника во внешнем редакторе и передал правку в ветку проектирования. В демо используется сохранённый пример коммита. Анализ только показывает последствия для действующей редакции.</p>${S.analyzed ? `${diff('H1 · HTTPS / 443', 'EXT-1 · HTTP / 80')}<p>Инициатор — Сервис загрузки данных. Конечная система — Система учёта подразделений. Незащищённый вызов нарушает ${sourceLink('SEC-01', S.version)} и расходится с корпоративным каталогом.</p>${down('Различие снимков', 'downloads/external-change.json')}` : `<div class="actions">${btn('Сравнить внешний снимок', 'analyze', '', 'primary')}</div>`}`) : ''}
 ${v2 && S.analyzed ? panel('Пересмотр затронутой части', `${S.repair === 'none' ? '<p class="desc">Сохранить защищённый интерфейс, обновить расписание и основание экспорта.</p>' : diff('решение №2, редакция 1 · 06:00. Выгрузка по R-05. Внешний вариант предлагает HTTP/80.', 'решение №2, редакция 2 · 06:05–06:15. Оставить HTTPS/443. Указать UTF-8 для сводного отчёта по R-08.')}<div class="actions">${S.repair === 'none' || S.repair === 'rejected' ? btn(S.repair === 'rejected' ? 'Подготовить повторно' : 'Подготовить исправление', 'repair', '', 'primary') : S.repair === 'ready' ? btn('Принять исправление в черновик №3', 'accept2', '', 'primary') + btn('Отклонить исправление', 'reject2', '', 'danger') : !S.review2 ? btn('Проверить изменённую часть', 'review2', '', 'primary') : btn('Публикация и согласование', 'go', 'release', 'primary')}${accepted ? btn('Открыть модель', 'go', 'model') : ''}</div>${S.repair === 'rejected' ? '<p class="desc">Предложение отклонено. Снимок H1 и черновик №2 сохранены.</p>' : ''}${S.review2 ? '<p class="desc tight">Проверены R-02, R-08 и SEC-01. Итоговое решение по редакции принимается отдельно.</p>' : ''}`) : ''}</div>`;
}
const repositoryUrl = 'https://gitlab.example/architecture/model';
function repositoryView() {
  const picker = document.querySelector('.project-picker');
  if (picker) picker.open = false;
  showDialog(
    'Репозиторий модели',
    `<dl><dt>Платформа</dt><dd>GitLab · демонстрационное подключение</dd><dt>Адрес репозитория</dt><dd>${btn(repositoryUrl, 'repositorytree', 'work', 'link repository-url', 'branch')}</dd><dt>Основная ветка</dt><dd><code>main</code> · согласованная архитектура</dd><dt>Рабочая ветка</dt><dd><code>task/SA-024</code> · проектирование отчётности</dd></dl><p class="desc">Адрес открывает локальное представление репозитория. Содержимое рабочей ветки обновляется при публикации черновика, основной — после слияния.</p>`,
  );
}
function repositoryTree(branch) {
  const main = branch === 'main';
  const revision = main ? S.merged : S.pub;
  const early = !main && !revision && S.early;
  const files = revision
    ? `<h3>Файлы редакции ${revision}</h3><div class="repo-files">${[
        ['model.json', 'downloads/H' + revision + '/model.json'],
        ['data-flow.svg', 'assets/data-flow.svg'],
        ['interactions.svg', 'assets/interactions.svg'],
        ['data-flow.puml', 'assets/data-flow.puml'],
        ['interactions.puml', 'assets/interactions.puml'],
        ['BRD-v' + revision + '.md', 'downloads/BRD-v' + revision + '.md'],
      ]
        .map(([label, path]) => down(label, path))
        .join(
          '',
        )}</div><div class="actions">${btn('Сведения о редакции', 'snapshot', revision)}</div>`
    : `<p>${early ? 'В рабочей ветке опубликован черновик №1 с открытым замечанием R-02.' : main ? 'Исходная корпоративная модель. Первый согласованный результат появится здесь после слияния.' : 'Ветка создана от исходной модели. После публикации здесь появятся файлы редакции.'}</p>`;
  showDialog(
    'GitLab · architecture/model',
    `<p class="desc">Демонстрационный репозиторий модели</p><div class="tabs" role="group" aria-label="Ветка репозитория">${[
      ['work', 'task/SA-024'],
      ['main', 'main'],
    ]
      .map(
        ([value, label]) =>
          `<button data-act="repositorytree" data-val="${value}" aria-pressed="${value === branch}" class="${value === branch ? 'sel' : ''}">${label}</button>`,
      )
      .join('')}</div>${files}`,
    false,
    !modal.querySelector('[aria-label="Ветка репозитория"]'),
  );
}
function release() {
  if (!S.draft)
    return (
      empty(
        'Для публикации нужен принятый черновик',
        'Предложение приобретает собственную рабочую редакцию после явного решения архитектора.',
        'proposal',
        'К предложению',
      ) + btn('Репозиторий модели', 'repository', '', '', 'branch')
    );
  const v = S.version,
    ready = v === 1 ? S.fixed : S.repair === 'accepted',
    published = S.pub === v,
    signed = S.approved === v,
    merged = S.merged === v;
  return `<div class="flow">${panel('Редакции проекта', `<dl><dt>Репозиторий модели</dt><dd>${btn(repositoryUrl, 'repositorytree', 'work', 'link repository-url', 'branch')}</dd><dt>Ветка</dt><dd class="code">task/SA-024</dd><dt>Рабочий черновик</dt><dd>${current()}</dd><dt>Опубликовано</dt><dd>${headLabel()}</dd><dt>Согласовано</dt><dd>${S.approved ? 'H' + S.approved + (S.approved < v ? ' · историческое согласование' : '') : 'Ожидает решения архитектора'}</dd></dl>${S.pub ? btn('Посмотреть снимок редакции ' + S.pub, 'snapshot', S.pub) : ''}${S.pub || S.early ? details('Файлы ветки проектирования', '<p>Подготовленные представления одной модели. Публикация и внешние коммиты имитируются.</p><div class="actions">' + down('Потоки · SVG', 'assets/data-flow.svg') + down('Потоки · PlantUML', 'assets/data-flow.puml') + down('Взаимодействия · SVG', 'assets/interactions.svg') + down('Взаимодействия · PlantUML', 'assets/interactions.puml') + '</div>') : ''}`)}
 ${panel('Публикация рабочей редакции', published ? callout('Опубликовано H' + v, 'Редакция доступна в истории ветки проектирования.', 'ok') : `<p class="desc">Выберите принятую редакцию. Публикация меняет демонстрационный HEAD ветки проектирования.</p><div class="actions"><label>Черновик <select id="draft-pick">${v === 1 ? (S.fixed ? '<option value="2">Черновик №2 · исправленный</option>' : '') + '<option value="1">Черновик №1 · первоначальный</option>' : ready ? '<option value="3">Черновик №3 · пересмотренный</option>' : '<option>Ожидается исправление</option>'}</select></label>${gated('Опубликовать редакцию', 'publish', v === 1 || ready, 'Сначала примите исправление в сценарии продолжения.')}</div><p class="desc tight">Ожидаемый HEAD · ${headLabel()}. Публикация черновика №1 разрешена с замечанием R-02.</p>`)}
 ${panel('Итоговое согласование', `<p class="desc">Архитектор подтверждает конкретный опубликованный снимок по завершённым проверкам. Слияние выполняется отдельным действием.</p><div class="actions">${signed ? pill('Согласовано · H' + v, 'green') : gated(v === 2 ? 'Повторно согласовать H2' : 'Согласовать H1', 'approve', canApprove(), !published ? 'Опубликуйте исправленную редакцию.' : v === 2 ? 'Проверьте изменённую часть.' : 'Закройте замечание, подтвердите покрытие R-04 и проверьте N-01.')}${merged ? pill('Слияние выполнено', 'green') : gated('Имитировать слияние', 'merge', signed, 'Слияние доступно после итогового согласования.')}</div><div class="actions">${btn('Результаты проверок', 'go', 'checks')}${merged ? btn('Открыть итоговые артефакты', 'go', 'kit', 'primary', 'box') : ''}</div>`)}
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
  return S.pub ? 'Редакция ' + S.pub : S.early ? 'Первоначальный черновик' : 'Публикаций пока нет';
}
function kit() {
  const v = S.merged;
  return `<div class="flow">${panel(v ? 'Артефакты согласованной редакции ' + v : 'Результаты проектирования', `<p class="desc">${v ? 'Файлы относятся к одной согласованной редакции. Архив включает обе схемы, исходники и использованный BRD.' : 'До согласования открыт предпросмотр файлов демонстрационного проекта. После слияния здесь будет комплект согласованной редакции.'}</p>${v ? '<div class="actions">' + down('Скачать комплект H' + v + ' · ZIP', 'downloads/reporting-H' + v + '.zip') + btn('Сведения о снимке', 'snapshot', v) + '</div>' : ''}`)}
  ${panel('Артефакты', `<div class="artifact-list">${REPORT.artifacts.map(([id, name, file]) => `<button class="artifact-entry" data-act="artifact" data-val="${id}"><span class="iconbox ${file.endsWith('.svg') ? 'blue' : 'violet'}">${icon(file.endsWith('.svg') ? 'split' : file.endsWith('.json') ? 'model' : 'doc')}</span><span><b>${esc(name)}</b><small>${v ? 'Согласованная редакция ' + v : 'Предпросмотр'}</small></span><span class="filetype">${file.split('.').pop().toUpperCase()}</span>${icon('right')}</button>`).join('')}</div>`)}
  <div class="actions">${v === 1 ? btn('Продолжить после перерыва', 'continue', '', 'primary', 'history') : btn('К публикации', 'go', 'release')}</div></div>`;
}
const artifactPath = (f, v) => (f.endsWith('.svg') ? 'assets/' + f : 'downloads/H' + v + '/' + f);
function snapshot(v) {
  showDialog(
    'Опубликованный снимок H' + v,
    `<dl><dt>Ветка проектирования</dt><dd>task/SA-024</dd><dt>Источник</dt><dd>BRD v${v}</dd><dt>Черновик</dt><dd>Черновик №${v === 1 ? 2 : 3}</dd><dt>Справочник</dt><dd>${v === 1 ? '06:00' : '06:05'}–06:15 UTC · HTTPS/443</dd><dt>Состояние</dt><dd>${S.approved >= v ? 'Согласован архитектором' : 'Опубликован'}${S.version > v ? ' · историческая редакция' : ''}</dd></dl>${sourceLink('R-02', v)} ${S.merged >= v ? down('Комплект H' + v, 'downloads/reporting-H' + v + '.zip') : ''}`,
  );
}
