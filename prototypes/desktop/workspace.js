'use strict';
const pages = {
  home,
  docs: docScreen,
  req: requirements,
  questions,
  chat,
  proposal,
  model,
  checks: checkScreen,
  release,
  kit,
  resume,
  projects,
  providers: modelSettings,
};
function render() {
  theme();
  document.title = screens[S.page][0] + ' · SolutionArchitectAI';
  const app = document.querySelector('#app');
  app.classList.toggle('sidebar-hidden', S.sidebarCollapsed);
  app.innerHTML = shell(pages[S.page]());
  save();
}
let op = null,
  failNext = false,
  draftInput = ['', ''];
function logEvent(text) {
  S.events.push(text);
}
function say(text) {
  render();
  toast(text);
}
function commitAction(event, page) {
  logEvent(event);
  go(page);
  toast(event);
}
function commitQuestion(event, requirement) {
  const search = document.querySelector('#req-search');
  if (!search) return commitAction(event, S.page);
  const query = search.value;
  const tableScroll = document.querySelector('#req-rows .tablebox')?.scrollTop;
  const pageScroll = document.querySelector('#main').scrollTop;
  commitAction(event, S.page);
  document.querySelector('#req-search').value = query;
  document.querySelector('#req-rows').innerHTML = reqTable(query);
  const table = document.querySelector('#req-rows .tablebox');
  if (table) table.scrollTop = tableScroll ?? 0;
  document.querySelector('#main').scrollTop = pageScroll;
  document.querySelector(`.req-source[data-val="${S.version}|${requirement}"]`)?.focus({ preventScroll: true });
}
function newState(n, page) {
  const { theme, guide, demoIntroSeen, sidebarCollapsed } = S;
  S = Object.assign(checkpoint(n), { theme, guide, demoIntroSeen, sidebarCollapsed, page });
  failNext = false;
  draftInput = ['', ''];
  go(page);
}
function statusDialog(title, body) {
  showDialog(title, body, false, false);
}
function run(label, partial, finish) {
  closeDialog();
  op = { label, partial, finish, timer: null, interval: null, status: 'running' };
  const active = op;
  let shown = 0;
  statusDialog(
    label,
    `<div class="badges">${pill('Выполняется', 'blue')} ${tag('Демооперация')}</div><div class="op"></div><p id="partial" class="desc" aria-live="off"></p><div class="actions">${btn('Отменить операцию', 'cancel')}</div>`,
  );
  const stream = document.querySelector('#partial');
  active.interval = setInterval(() => {
    shown += 8;
    stream.textContent = partial.slice(0, shown);
  }, 75);
  active.timer = setTimeout(() => {
    clearInterval(active.interval);
    if (failNext) {
      failNext = false;
      stopOperation('error');
      return;
    }
    op = null;
    closeDialog();
    finish();
  }, 1250);
}
function stopOperation(status) {
  if (!op) return;
  clearTimeout(op.timer);
  clearInterval(op.interval);
  op.status = status;
  statusDialog(
    op.label,
    `${callout(status === 'error' ? 'Ошибка демонстрационной операции' : 'Операция отменена', status === 'error' ? 'Имитирован сбой обработки. Доступна повторная попытка с теми же входными данными.' : 'Текущая редакция сохранена. Можно запустить операцию снова.', status === 'error' ? 'error' : 'warn')}<p class="desc tight">Промежуточный вывод · ${esc(document.querySelector('#partial')?.textContent || 'Ожидание результата')}</p><div class="actions">${btn('Повторить попытку', 'retry', '', 'primary')}${btn('Вернуться к работе', 'close')}</div>`,
  );
}
function uploadVersion(v, filename) {
  if ((v === 1 && S.doc) || (v === 2 && (S.version === 2 || !S.merged))) return;
  run(
    'Обработка BRD v' + v,
    'Подготовка разделов, регистрация версии и привязка фрагментов документа…',
    () => {
      if (v === 1) {
        S.doc = true;
        S.name = filename;
        commitAction('Загружен BRD v1', 'docs');
      } else {
        S.version = 2;
        S.name2 = filename;
        S.chat = 2;
        S.context = null;
        commitAction('BRD v2 зарегистрирован. Согласование D2 требует пересмотра.', 'resume');
      }
    },
  );
}
function guidePanel() {
  showDialog(
    'Маршрут просмотра',
    `<p class="desc">На обзорном экране уже загружен BRD и извлечены требования. Полный маршрут начинается с открытия проекта.</p><ol class="walk"><li><b>Открыть проект</b><p>Выберите систему формирования отчётности. Откроется обзор проектирования.</p></li><li><b>Разобрать BRD</b><p>Загрузите пример, откройте фрагмент и извлеките требования.</p></li><li><b>Ответить и сравнить</b><p>Уточните R-04, примите допущение по N-01. Сохраните дополнение к BRD. Попросите ассистента показать потоки и взаимодействия. Уточните порядок загрузки, затем подготовьте предложение и сравните изменения.</p></li><li><b>Проверить и согласовать</b><p>Посмотрите обе схемы, исправьте замечание R-02, подтвердите покрытие и замер. Выберите исправленный черновик, опубликуйте его, согласуйте результат и выполните слияние.</p></li><li><b>Вернуться после перерыва</b><p>Откройте второй чат, сравните версии BRD и внешний снимок, пересогласуйте H2.</p></li></ol><div class="actions">${btn('Начать с открытия проекта', 'jump', '0', 'primary')}${btn(S.guide ? 'Скрыть подсказку на обзоре' : 'Включить подсказку', 'guide')}${btn('Быстрые переходы', 'demo')}</div>`,
  );
}

function artifact(value, remember = true) {
  const [id, requested, mode] = value.split('|');
  const entry = REPORT.artifacts.find((a) => a[0] === id);
  if (!entry) return;
  const [, name, file] = entry;
  const v = requested === '1' ? 1 : S.merged || 1;
  const diagram = file.endsWith('.svg'),
    model = file.endsWith('.json');
  const label = diagram
    ? 'Скачать диаграмму в SVG'
    : model
      ? 'Скачать модель в JSON'
      : 'Скачать таблицу в HTML';
  const comparing = S.merged === 2 && mode === 'diff' && !diagram && !model;
  const revision =
    S.merged === 2
      ? `<label>Согласованная редакция <select data-artifact-version="${id}" ${comparing ? 'disabled title="В сравнении показаны обе редакции"' : ''} aria-label="Редакция артефакта"><option value="1" ${v === 1 ? 'selected' : ''}>1 · BRD v1</option><option value="2" ${v === 2 ? 'selected' : ''}>2 · BRD v2</option></select></label>`
      : S.merged
        ? pill('Согласованная редакция ' + v, 'green')
        : pill('Предпросмотр', 'neutral');
  let content;
  if (diagram) {
    const i = file === 'data-flow.svg' ? 0 : 1;
    content =
      diagramViewer(i, 'fit') +
      '<div class="actions">' +
      down('Скачать PlantUML', 'assets/' + assetStem(i) + '.puml') +
      '</div>';
  } else if (model) {
    const kinds = {
      architecture_object: 'Архитектурный объект',
      interface: 'Интерфейс',
      data: 'Набор данных',
    };
    content =
      '<p>В модели ' +
      REPORT.objects.length +
      ' объектов. В JSON также сохранены связи и ссылки на источники.</p>' +
      table(
        ['Объект', 'Тип'],
        REPORT.objects.map((o) => [esc(o.properties.название || o.alias), esc(kinds[o.kind])]),
      );
  } else {
    content = `<p class="desc">HTML — веб-страница с таблицами. Скачанный файл открывается в браузере без интернета.</p><iframe class="artifact-frame" src="${comparing ? artifactPath(file, 2) + '#compare' : artifactPath(file, v)}" title="${esc(name)} · ${comparing ? 'сравнение редакций' : 'редакция ' + v}"></iframe>`;
  }
  let compareButton = '';
  if (S.merged === 2 && !model) {
    compareButton = diagram
      ? btn(
          'Сравнить изображения',
          'imagecompare',
          'signed|' + (file === 'data-flow.svg' ? 0 : 1),
          '',
          'split',
        )
      : `<button class="btn" aria-pressed="${comparing}" data-act="tablecompare" data-val="${id}|${v}${comparing ? '' : '|diff'}">${icon('split')}Подсветить изменения</button>`;
  }
  const revisionNote =
    diagram && S.merged === 2
      ? '<p class="desc">В обеих редакциях схема одинакова. Новые условия расписания и экспорта отражены в свойствах модели.</p>'
      : '';
  showDialog(
    name,
    `<div class="artifact-toolbar">${revision}${compareButton}${btn('Источник · BRD v' + v, 'document', v, 'link', 'doc')}${down(comparing ? label + ' · редакция ' + v : label, artifactPath(file, v))}</div>${revisionNote}${comparing && id === 'A-04' ? '<p class="desc">Обе таблицы совпадают. Изменения расписания и кодировки можно увидеть в другом артефакте. ' + btn('Сравнить каталог данных', 'artifact', 'A-02|2|diff', 'link') + '</p>' : ''}${content}`,
    true,
    remember,
  );
}

function chatReply(text, why = false) {
  const n = S.chat - 1;
  const topic = contextKey();
  const selected = S.context?.link?.[0] === 'source' ? S.context.link[1].split('|') : null;
  const requirement = selected && reqs(Number(selected[0])).find((r) => r.id === selected[1]);
  if (!topic && !n && S.extracted && /эскиз|схем|диаграмм|перерисуй/i.test(text)) {
    const last = S.logs[0].filter((m) => m.sketch).at(-1)?.sketch;
    const view = /взаимодейств|вызов|интеграц/i.test(text)
      ? 1
      : /поток|данны/i.test(text)
        ? 0
        : last?.view || 0;
    const rev = /уточни|поменяй|готовност|перерисуй|измени/i.test(text) ? 2 : 1;
    return requestSketch(view + '|' + rev, text);
  }
  S.logs[n].push({ user: true, text, topic });
  draftInput[n] = '';
  render();
  let answer =
    'В этом прототипе доступны подготовленные обсуждения по выбору даты отчёта, расписанию загрузки, проверкам и изменению предложения. Перейдите к карточке, чтобы принять решение.';
  let link = ['Открыть предложение', 'go', 'proposal'];
  if (requirement) {
    answer =
      requirement.id === 'R-04'
        ? S.answer
          ? REPORT.q1
          : 'Нужно решить, какой ответ показать аналитику при выборе даты вне 30-дневного окна.'
        : requirement.id === 'N-01'
          ? REPORT.risk
          : 'Для «' +
            requirement.title +
            '» используем формулировку из BRD v' +
            selected[0] +
            '. Уточнение архитектора можно закрепить в дополнении к этой версии.';
    link = ['Открыть цитату из BRD', 'source', selected.join('|')];
  } else if (!n && /дополни|уточнение к BRD/i.test(text) && S.doc) {
    answer =
      'Откройте текст, составленный из сохранённых ответов. Его можно отредактировать и сохранить как дополнение к BRD.';
    link = ['Подготовить дополнение', 'editnote'];
  } else if (why || /расписан|справочник|Kafka/i.test(text)) {
    answer = S.draft
      ? 'В первой редакции решения D2 архитектор выбрал Kafka для продаж и расписание 06:00 UTC для справочника. Каталог обещает полную версию к 05:45. Основание сохранено в первом чате, сообщение M1.'
      : 'Каталог предоставляет справочник к 05:45. R-02 требует запуска в 06:00 UTC. Действующего решения D2 пока нет.';
    if (S.version === 2)
      answer +=
        S.repair === 'accepted'
          ? ' В черновике №3 принят новый старт 06:05 по BRD v2.'
          : ' BRD v2 задаёт 06:05. Прежнее согласование D2 нуждается в пересмотре.';
    link = S.draft
      ? ['D2 · решение и основание', 'decision']
      : ['Открыть R-02', 'source', '1|R-02'];
  } else if (/дат|окн|R-04/i.test(text)) {
    answer = S.answer
      ? REPORT.q1
      : 'В BRD отсутствует ответ для даты вне 30-дневного окна. Требуется решение архитектора по Q-01.';
    link = ['К вопросу Q-01', 'question', '1'];
  } else if (/проверк|риск|N-01/i.test(text)) {
    answer = REPORT.risk;
    link = ['Открыть проверки', 'go', 'checks'];
  } else if (/схем|диаграмм/i.test(text)) {
    answer =
      'Направление потока справочника противоположно направлению вызова. Откройте оба представления и сравните один объект загрузчика.';
    link = ['Модель и схемы', 'go', 'model'];
  }
  run('Ответ ассистента', answer, () => {
    S.logs[n].push({ user: false, model: modelConfig.model, text: answer, link, topic });
    render();
    const m = document.querySelector('.messages');
    if (m) m.scrollTop = m.scrollHeight;
  });
}
function fixReview() {
  showDialog(
    'Исправление замечания R-02',
    `<div class="badges">${tag('База — черновик №1 · ' + headLabel())}${pill('Domain · пройдено', 'green')}</div>${diff('Получение справочника · ежедневно в 06:00 UTC. Срок готовности отсутствует.', 'Добавить крайний срок 06:15 UTC и условие запуска продаж после готовности справочника.')}<p>Меняются свойства потока и загрузчика. Оба вида ссылаются на тот же объект.</p>${sourceLink('R-02', 1)}<div class="actions">${btn('Принять исправление в черновик №2', 'fix', '', 'primary')}${btn('Отклонить', 'close')}</div>`,
  );
}
function original() {
  S.chat = 1;
  S.context = null;
  go('chat');
  showDialog(
    'Чат 01 · Исходное обсуждение M1',
    `${tag('BRD v1 · решение D2, редакция 1 · Черновик №1')}${message('Ассистент', REPORT.decisions[1].proposal + '. Система учёта предоставляет полный справочник к 05:45.')}${message('Архитектор', 'Принимаю D2. Продажи идут через Kafka, полный справочник — по расписанию в 06:00 UTC. Каталог предоставляет справочник к 05:45.')}${sourceLink('R-02', 1)}<div class="actions">${btn('Вернуться во второй чат', 'chat', '2')}${btn('Продолжение проекта', 'go', 'resume')}</div>`,
  );
}
const handlers = {
  go,
  navigation,
  questionlist: (filter) => {
    S.questionFilter = filter;
    go('questions');
  },
  reqkind: (v) => {
    S.reqKind = v;
    render();
  },
  sketch: requestSketch,
  showsketch: showSketch,
  askreq: () => chatReply('Какие условия нужно учесть для этого требования?'),
  editnote: editNote,
  savenote: saveNote,
  readnote: readNote,
  artifactinfo: artifactInfo,
  demo: demoTools,
  intro: demoIntro,
  guidepanel: guidePanel,
  document: documentView,
  source,
  question,
  object: objectView,
  decision,
  original,
  proposalref: () => {
    if (S.version === 1) {
      go('proposal');
      return;
    }
    showDialog(
      'П-01 · Историческое предложение',
      tag('Исходная модель → Черновик №1 · BRD v1') +
        diff(
          'В исходной модели заданы только корпоративные активы.',
          'Сервис загрузки данных читает продажи из Kafka и справочник по HTTPS/443 в 06:00 UTC.',
        ) +
        sourceLink('R-02', 1) +
        '<div class="actions">' +
        btn('Решение D2 · редакция 1', 'decision', '1') +
        btn('Сообщение M1', 'original') +
        '</div>',
    );
  },
  artifact,
  imagecompare: compareImages,
  tablecompare: (value) => {
    artifact(value, false);
    modal.querySelector('[data-act="tablecompare"]').focus();
  },
  reqdiff: compareRequirement,
  diagramcode: diagramCode,
  copydiagram: copyDiagram,
  snapshot: (v) => snapshot(Number(v)),
  close: () => {
    if (op?.status === 'running') {
      stopOperation('cancelled');
      return;
    }
    op = null;
    closeDialog();
  },
  dialogback: () => {
    const previous = dialogStack.pop();
    if (previous) {
      modal.replaceChildren(...previous.nodes);
      modal.className = previous.className;
      modal.scrollTop = previous.scroll;
      if (previous.position) modal.querySelector('.canvas').scrollTo(previous.position);
      const focus = modal.contains(previous.focus) ? previous.focus : modal.querySelector('[data-act="close"]');
      focus.focus({ preventScroll: true });
    }
  },
  theme: () =>
    showDialog(
      'Оформление',
      `<p class="desc">Выбор темы сохраняется для следующих сеансов.</p><div class="actions">${[
        ['system', 'Системная'],
        ['light', 'Светлая'],
        ['dark', 'Тёмная'],
      ]
        .map(([v, t]) => btn(t, 'settheme', v, v === S.theme ? 'primary' : ''))
        .join('')}</div>`,
    ),
  settheme: (v) => {
    S.theme = v;
    closeDialog();
    render();
  },
  guide: () => {
    S.guide = !S.guide;
    closeDialog();
    say(S.guide ? 'Подсказка включена' : 'Подсказка скрыта');
  },
  jump: (v) => {
    const n = Number(v);
    if (n === 8) {
      newState(3, 'proposal');
      S.invalid = true;
      render();
      return;
    }
    newState(
      n,
      { 0: 'projects', 2: 'home', 3: 'proposal', 4: 'checks', 5: 'release', 7: 'resume', 9: 'kit' }[
        n
      ],
    );
  },
  reset: () =>
    showDialog(
      'Сбросить прохождение?',
      `<p>Локальные действия будут сброшены. Откроется исходный обзор с подготовленными требованиями.</p><div class="actions">${btn('Сбросить и открыть обзор', 'confirmreset', '', 'primary')}${btn('Отмена', 'close')}</div>`,
    ),
  confirmreset: () => newState(2, 'home'),
  arm: () => {
    failNext = true;
    closeDialog();
    toast('Следующая длительная операция завершится демонстрационной ошибкой.');
  },
  newproject: newProjectForm,
  openproject: () => {
    S.taskOpen = true;
    go('home');
  },
  upload: (v) => uploadVersion(Number(v), 'BRD-v' + v + '.md'),
  file: (v) => {
    const version = Number(v);
    const input = document.createElement('input');
    input.type = 'file';
    input.onchange = () => {
      if (input.files[0]) uploadVersion(version, input.files[0].name);
    };
    input.click();
  },
  extract: () => {
    if (S.doc && !S.extracted)
      run(
        'Извлечение требований',
        'Сопоставление цитат, группировка по назначению, регистрация вопросов…',
        () => {
          S.extracted = true;
          commitAction('Извлечены 10 требований и открыты 2 вопроса', 'req');
        },
      );
  },
  chat: (v) => {
    S.chat = Number(v);
    draftInput[S.chat - 1] = '';
    S.context = null;
    go('chat');
  },
  discuss: (key) => {
    const topic = linkedTopic(key, S.version === 2 ? 2 : 1);
    if (topic) openTopic(saveTopic(topic));
  },
  history: discussionHistory,
  newtopic: newTopicDialog,
  opentopic: (index) => openTopic(S.topics[Number(index)]),
  toggletopic: toggleTopic,
  chatmodel: () => {
    inspectedProvider = modelConfig.active;
    go('providers');
  },
  providerform: providerForm,
  inspectprovider: (index) => {
    inspectedProvider = Number(index);
    render();
  },
  refreshmodels: () =>
    run('Получение списка моделей', 'Чтение подготовленного списка моделей…', () =>
      say('Список моделей обновлён.'),
    ),
  selectmodel: selectModel,
  repository: repositoryView,
  repositorytree: repositoryTree,
  sidebar: () => {
    S.sidebarCollapsed = !S.sidebarCollapsed;
    document.querySelector('#app').classList.toggle('sidebar-hidden', S.sidebarCollapsed);
    const toggle = document.querySelector('[data-act="sidebar"]');
    const label = (S.sidebarCollapsed ? 'Развернуть' : 'Свернуть') + ' боковое меню';
    toggle.setAttribute('aria-expanded', String(!S.sidebarCollapsed));
    toggle.setAttribute('aria-label', label);
    toggle.title = label;
    save();
  },
  askwhy: () => chatReply('Почему выбрали расписание загрузки справочника?', true),
  answer: () => {
    S.logs[0].push(notes.answer);
    S.answer = true;
    commitQuestion('Ответ на Q-01 сохранён в реестре уточнений', 'R-04');
  },
  assume: () => {
    S.logs[0].push(notes.assume);
    S.assume = 'accepted';
    commitQuestion('Допущение Q-02 принято. Риск добавлен в журнал решений.', 'N-01');
  },
  generate: () => {
    if (!S.extracted || openQuestions() || S.draft) return;
    run(
      'Подготовка предложения',
      'Сравнение событийной загрузки и опроса. Подготовка операций и оснований…',
      () => {
        S.logs[0].push({ ...notes.proposal, model: modelConfig.model });
        if (S.sketchGuard) S.revised = true;
        S.proposal = S.revised ? 'revised' : 'ready';
        commitAction('Подготовлено предложение П-01', 'proposal');
      },
    );
  },
  revise: () =>
    showDialog(
      'Обсудить изменение предложения',
      `${message('Архитектор', 'Уточни порядок старта. Как предотвратить обработку продаж до готовности справочника?')}${message('Ассистент', 'Добавлю условие запуска загрузчика по R-02. До готовности справочника продажи остаются в брокере.')}${sourceLink('R-02', 1)}<div class="actions">${btn('Подготовить обновлённое сравнение', 'revision', '', 'primary')}</div>`,
    ),
  repairref: () => {
    S.invalid = false;
    S.revised = true;
    S.proposal = 'revised';
    commitAction('Ссылка восстановлена из корпоративного каталога. Кандидат проверен.', 'proposal');
  },
  revision: () =>
    run(
      'Обновление предложения',
      'Добавляю условие запуска и обновляю сравнение с исходной моделью…',
      () => {
        S.revised = true;
        S.proposal = 'revised';
        S.logs[0].push(
          { user: true, text: 'Уточни порядок запуска продаж после загрузки справочника.' },
          {
            user: false,
            model: modelConfig.model,
            text: 'В редакцию П-01 добавлено условие готовности справочника по R-02.',
            link: ['Сравнить П-01', 'go', 'proposal'],
          },
        );
        commitAction('П-01 обновлено. Исходная модель сохранена.', 'proposal');
      },
    ),
  reject: () =>
    showDialog(
      'Отклонить предложение П-01',
      `<label>Основание отказа<textarea id="reason" maxlength="450">Уточнить условия готовности справочника перед запуском продаж.</textarea></label><div class="actions">${btn('Зафиксировать отказ', 'rejectconfirm', '', 'danger')}${btn('Отмена', 'close')}</div>`,
    ),
  rejectconfirm: () => {
    const why = document.querySelector('#reason').value.trim();
    if (!why) {
      toast('Укажите основание отказа.');
      return;
    }
    S.rejection = why;
    S.proposal = 'rejected';
    S.logs[0].push({ user: true, text: 'Отклоняю П-01. ' + why });
    commitAction('П-01 отклонено. Исходная модель сохранена.', 'proposal');
  },
  accept: () => {
    if (S.invalid || S.draft || !['ready', 'revised'].includes(S.proposal)) return;
    S.logs[0].push(notes.accepted);
    S.proposal = 'accepted';
    S.draft = 1;
    commitAction(
      'Изменение принято в черновик №1. Опубликованная база — исходная модель.',
      'proposal',
    );
  },
  view: (v) => {
    S.view = Number(v);
    S.tab = 'diagram';
    S.zoom = initialZoom();
    go('model');
  },
  modeltab: (v) => {
    S.tab = v;
    render();
  },
  expand: () => showDialog(viewName(S.view), canvas(S.view, true), true),
  check: () =>
    run(
      'Проверка рабочей редакции',
      'Проверяю структурные условия, обязательные пути, расписание и ручное покрытие…',
      () => {
        S.checked = true;
        commitAction('Результаты проверки ' + current() + ' сохранены', 'checks');
      },
    ),
  fixreview: fixReview,
  fix: () => {
    S.fixed = true;
    S.draft = 2;
    S.checked = false;
    commitAction('Исправление принято в черновик №2. Запустите повторную проверку.', 'checks');
  },
  manualreview: () =>
    showDialog(
      'Ручная верификация R-04',
      `<p>Сервис читает продажи и справочник из данных отчётности. Архитектор проверяет выбор допустимого дня и пустую сводку.</p>${sourceLink('R-04', 1)}<div class="line"></div><label class="choice"><input type="checkbox" id="coverage"> Подтверждаю покрытие связью чтения «Сервис формирования отчётности → Данные отчётности»</label><div class="actions">${btn('Сохранить покрытие', 'manual', '', 'primary')}</div>`,
    ),
  manual: () => {
    if (!document.querySelector('#coverage').checked) {
      toast('Отметьте проверенную связь покрытия.');
      return;
    }
    S.manual = true;
    commitAction('R-04 подтверждено человеком', 'checks');
  },
  measure: () =>
    showDialog(
      'N-01 · Протокол контрольного прогона',
      `<p>Подготовленный пример замера: 5 000 продаж за день, 20 подразделений, 10 одновременных аналитиков. Максимальное время формирования сводки и CSV — 4,2 с при целевом пределе 5 с.</p>${sourceLink('N-01', 1)}<p class="desc tight">Подтверждение обновит допущение в реестре уточнений и связанный риск в журнале решений.</p><div class="actions">${btn('Подтвердить замер и закрыть риск', 'measured', '', 'primary')}</div>`,
    ),
  measured: () => {
    S.assume = 'confirmed';
    commitAction('N-01 подтверждено. Риск задержки закрыт.', 'checks');
  },
  publish: () => {
    const n = Number(document.querySelector('#draft-pick').value);
    if (!n || n > S.draft) return;
    if (n === 1 && S.early) {
      toast('Черновик №1 уже опубликован в ветке проектирования.');
      return;
    }
    showDialog(
      'Опубликовать черновик №' + n + '?',
      `<dl><dt>Выбранная редакция</dt><dd>Черновик №${n}</dd><dt>База ветки</dt><dd>${headLabel()}</dd><dt>Результат</dt><dd>Запись ${n === 1 ? 'публикация черновика 1' : 'H' + (n - 1)} в ветке task/SA-024</dd></dl><div class="actions">${btn('Подтвердить публикацию', 'post', n, 'primary')}${btn('Отмена', 'close')}</div>`,
    );
  },
  post: (v) => {
    const n = Number(v);
    if (n === 1) S.early = true;
    else S.pub = n - 1;
    commitAction(
      'Опубликована рабочая редакция из черновика №' + n + ' · ' + headLabel(),
      'release',
    );
  },
  approve: () => {
    if (!canApprove()) return;
    S.approved = S.version;
    commitAction('Архитектор согласовал H' + S.approved, 'release');
  },
  merge: () => {
    if (S.approved !== S.version) return;
    run(
      'Слияние согласованного снимка',
      'Сверка разрешения, проверок и содержимого согласованной редакции…',
      () => {
        S.merged = S.version;
        commitAction('Слияние H' + S.version + ' выполнено в демонстрационной модели', 'kit');
      },
    );
  },
  continue: () => {
    S.chat = 2;
    S.context = null;
    go('resume');
  },
  analyze: () =>
    run(
      'Анализ внешнего снимка',
      'Сравниваю вызов справочника в H1 и EXT-1 с SEC-01 и каталогом…',
      () => {
        S.analyzed = true;
        S.logs[1].push({
          user: false,
          model: modelConfig.model,
          text: 'Внешний коммит заменил HTTPS/443 на HTTP/80 в вызове справочника. Это нарушает SEC-01. Рекомендую сохранить защищённый интерфейс.',
          link: ['Сравнить с исходным вызовом', 'go', 'resume'],
        });
        commitAction('Внешнее изменение разобрано без записи в модель', 'resume');
      },
    ),
  repair: () =>
    run(
      'Подготовка исправления',
      'Готовлю расписание 06:05, защищённый вызов и ссылку на R-08…',
      () => {
        S.repair = 'ready';
        commitAction('Исправление к H1 готово к рассмотрению', 'resume');
      },
    ),
  reject2: () => {
    S.repair = 'rejected';
    commitAction('Исправление отклонено. Модель не изменена.', 'resume');
  },
  accept2: () => {
    if (S.repair !== 'ready') return;
    S.repair = 'accepted';
    S.draft = 3;
    commitAction('Исправление принято в черновик №3. HEAD остаётся H1.', 'resume');
  },
  review2: () =>
    showDialog(
      'Повторная проверка затронутой части',
      `<p>Подтвердите назначение R-08 для сводного отчёта. Проверка сопоставит старт 06:05 с R-02, HTTPS/443 с SEC-01, а также сохранность решения D3.</p><div class="actions">${sourceLink('R-08', 2)}${btn('Подтвердить покрытие и проверить', 'run2', '', 'primary')}</div>`,
    ),
  run2: () =>
    run(
      'Проверка черновика №3',
      'Сверка расписания, кодировки UTF-8 и интерфейса. Независимые решения сохранены…',
      () => {
        S.review2 = true;
        commitAction('Изменённая часть проверена для BRD v2', 'resume');
      },
    ),
  cancel: () => stopOperation('cancelled'),
  retry: () => {
    if (op) run(op.label, op.partial, op.finish);
  },
};
document.addEventListener('click', (e) => {
  const picker = document.querySelector('.project-picker[open]');
  if (picker && !picker.contains(e.target)) picker.open = false;
  const el = e.target.closest('[data-act]');
  if (el && !el.disabled) {
    handlers[el.dataset.act]?.(el.dataset.val || '');
  }
});
document.addEventListener('submit', (e) => {
  if (e.target.id === 'new-project') {
    e.preventDefault();
    const name = e.target.elements.projectName.value.trim();
    closeDialog();
    toast('Деморежим · «' + name + '» · без сохранения');
    return;
  }
  if (e.target.id === 'provider-form') {
    e.preventDefault();
    storeProvider(e.target);
    return;
  }
  if (e.target.id === 'new-topic') {
    e.preventDefault();
    createTopic(e.target.elements.subject.value);
    return;
  }
  if (e.target.id === 'compose') {
    e.preventDefault();
    const txt = e.target.elements.message.value.trim();
    if (txt) chatReply(txt);
    else toast('Введите сообщение архитектора.');
  }
});
document.addEventListener('input', (e) => {
  if (e.target.closest('#provider-form')) e.target.setCustomValidity('');
  if (e.target.id === 'req-search')
    document.querySelector('#req-rows').innerHTML = reqTable(e.target.value);
  if (e.target.name === 'message') draftInput[S.chat - 1] = e.target.value;
});
document.addEventListener('change', (e) => {
  if (e.target.matches('[data-zoom]'))
    setDiagramZoom(e.target.closest('.diagram-viewer'), e.target.value);
  if (e.target.matches('[data-artifact-version]'))
    artifact(e.target.dataset.artifactVersion + '|' + e.target.value, false);
});
document.addEventListener('wheel', wheelDiagram, { passive: false });
modal.addEventListener('cancel', (e) => {
  e.preventDefault();
  const picker = modal.querySelector('.project-picker[open]');
  if (picker) {
    picker.open = false;
    picker.querySelector('summary').focus();
  } else handlers.close();
});
document.addEventListener('focusin', (e) => {
  const picker = document.querySelector('.project-picker[open]');
  if (picker && !picker.contains(e.target)) picker.open = false;
});
document.addEventListener('keydown', (e) => {
  const picker = document.querySelector('.project-picker[open]');
  if (e.key === 'Escape' && picker && !modal.open) {
    picker.open = false;
    picker.querySelector('summary').focus();
    return;
  }
  if (
    e.key === '/' &&
    inProject() &&
    !modal.open &&
    !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)
  ) {
    e.preventDefault();
    go('req');
    document.querySelector('#req-search')?.focus();
  }
});
matchMedia('(prefers-color-scheme:dark)').addEventListener('change', () => {
  if (S.theme === 'system') render();
});
restoreTopics();
render();
if (!S.demoIntroSeen && S.guide) {
  demoIntro();
  S.demoIntroSeen = true;
  save();
}
