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
  projects: () => projects(false),
  project: () => projects(true),
};
function render() {
  theme();
  document.title = screens[S.page][0] + ' · SolutionArchitectAI';
  document.querySelector('#app').innerHTML = shell(pages[S.page]());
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
function newState(n, page) {
  const { theme, guide } = S;
  S = Object.assign(checkpoint(n), { theme, guide, page });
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
        commitAction('BRD v2 зарегистрирован. Согласование D2 требует пересмотра.', 'resume');
      }
    },
  );
}
function guidePanel() {
  showDialog(
    'Маршрут просмотра',
    `<p class="desc">На обзорном экране уже загружен BRD и извлечены требования. Полный маршрут начинается с открытия проекта.</p><ol class="walk"><li><b>Открыть задачу</b><p>Выберите проект системы отчётности и задачу «Спроектировать отчётность».</p></li><li><b>Разобрать BRD</b><p>Загрузите пример, откройте фрагмент и извлеките требования.</p></li><li><b>Ответить и сравнить</b><p>Уточните R-04, примите допущение по N-01. Обсудите П-01, запросите изменение и рассмотрите diff.</p></li><li><b>Проверить и согласовать</b><p>Посмотрите оба вида модели, исправьте замечание R-02, подтвердите покрытие и замер. Опубликуйте Ч2, согласуйте H1 и выполните слияние.</p></li><li><b>Вернуться после перерыва</b><p>Откройте второй чат, сравните версии BRD и внешний снимок, пересогласуйте H2.</p></li></ol><div class="actions">${btn('Начать с открытия проекта', 'jump', '0', 'primary')}${btn(S.guide ? 'Скрыть подсказку на обзоре' : 'Включить подсказку', 'guide')}${btn('Быстрые переходы', 'demo')}</div>`,
  );
}
function artifact(id) {
  const entry = REPORT.artifacts.find((a) => a[0] === id);
  if (!S.merged || !entry) return;
  const [, name, file] = entry,
    v = S.merged;
  let content;
  if (file.endsWith('.svg'))
    content = `<div class="canvas"><img alt="${name}" src="assets/${file}" style="width:100%"></div>${down('PlantUML', 'assets/' + file.replace('.svg', '.puml'))}`;
  else
    content = `<iframe class="artifact-frame" src="${artifactPath(file, v)}" title="${esc(name)} · H${v}"></iframe>`;
  showDialog(
    id + ' · ' + name,
    `<div class="headrow">${tag('Согласовано · H' + v)}${down('Скачать файл', artifactPath(file, v))}</div>${content}`,
    true,
  );
}
function chatReply(text, why = false) {
  const n = S.chat - 1;
  S.logs[n].push({ user: true, text });
  draftInput[n] = '';
  render();
  let answer =
    'В этом прототипе доступны подготовленные обсуждения по границе окна, расписанию загрузки, проверкам и изменению предложения. Перейдите к карточке, чтобы принять решение.';
  let link = ['Открыть предложение', 'go', 'proposal'];
  if (why || /расписан|справочник|Kafka/i.test(text)) {
    answer = S.draft
      ? 'В D2@1 архитектор выбрал Kafka для продаж и расписание 06:00 UTC для справочника. Каталог обещает полную версию к 05:45. Основание сохранено в первом чате, сообщение M1.'
      : 'Каталог предоставляет справочник к 05:45. R-02 требует запуска в 06:00 UTC. Действующего решения D2 пока нет.';
    if (S.version === 2)
      answer +=
        S.repair === 'accepted'
          ? ' В Ч3 принят новый старт 06:05 по BRD v2.'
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
    S.logs[n].push({ user: false, text: answer, link });
    render();
    const m = document.querySelector('.messages');
    if (m) m.scrollTop = m.scrollHeight;
  });
}
function fixReview() {
  showDialog(
    'Исправление замечания R-02',
    `<div class="badges">${tag('База Ч1 · ' + headLabel())}${pill('Domain · пройдено', 'green')}</div>${diff('Получение справочника · ежедневно в 06:00 UTC. Срок готовности отсутствует.', 'Добавить крайний срок 06:15 UTC и условие запуска продаж после готовности справочника.')}<p>Меняются свойства потока и загрузчика. Оба вида ссылаются на тот же объект.</p>${sourceLink('R-02', 1)}<div class="actions">${btn('Принять исправление в Ч2', 'fix', '', 'primary')}${btn('Отклонить', 'close')}</div>`,
  );
}
function original() {
  S.chat = 1;
  go('chat');
  showDialog(
    'Чат 01 · Исходное обсуждение M1',
    `${tag('BRD v1 · D2@1 · Ч1')}${message('Ассистент', REPORT.decisions[1].proposal + '. Система учёта предоставляет полный справочник к 05:45.')}${message('Архитектор', 'Принимаю D2. Продажи идут через Kafka, полный справочник — по расписанию в 06:00 UTC. Каталог предоставляет справочник к 05:45.')}${sourceLink('R-02', 1)}<div class="actions">${btn('Вернуться во второй чат', 'chat', '2')}${btn('Продолжение задачи', 'go', 'resume')}</div>`,
  );
}
const handlers = {
  go,
  navigation,
  questionlist: (filter) => {
    S.questionFilter = filter;
    go('questions');
  },
  artifactinfo: artifactInfo,
  demo: demoTools,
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
      tag('H0 → Ч1 · BRD v1') +
        diff(
          'В H0 заданы только корпоративные активы.',
          'Сервис загрузки данных читает продажи из Kafka и справочник по HTTPS/443 в 06:00 UTC.',
        ) +
        sourceLink('R-02', 1) +
        '<div class="actions">' +
        btn('Решение D2@1', 'decision', '1') +
        btn('Сообщение M1', 'original') +
        '</div>',
    );
  },
  artifact,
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
      modal.innerHTML = previous[0];
      modal.className = previous[1];
      modal.scrollTop = previous[2];
    }
  },
  theme: () =>
    showDialog(
      'Оформление рабочего места',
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
      { 0: 'projects', 2: 'home', 3: 'proposal', 4: 'checks', 5: 'release', 7: 'resume' }[n],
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
  opentask: () => {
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
    S.context = '';
    go('chat');
  },
  discuss: (v) => {
    const [kind, a, b] = v.split('|');
    S.context =
      kind === 'source'
        ? { label: b + ' · BRD v' + a, link: ['source', a + '|' + b] }
        : kind === 'object'
          ? { label: obj(a).properties.название, link: ['object', a] }
          : { label: viewName(Number(a)), link: ['view', a] };
    S.chat = S.version === 2 ? 2 : 1;
    go('chat');
    document.querySelector('textarea')?.focus();
  },
  askwhy: () => chatReply('Почему выбрали расписание загрузки справочника?', true),
  answer: () => {
    S.logs[0].push(notes.answer);
    S.answer = true;
    commitAction('Ответ на Q-01 сохранён в A-01', S.page === 'questions' ? 'questions' : 'chat');
  },
  assume: () => {
    S.logs[0].push(notes.assume);
    S.assume = 'accepted';
    commitAction(
      'Допущение Q-02 принято. В A-07 добавлен риск.',
      S.page === 'questions' ? 'questions' : 'chat',
    );
  },
  generate: () => {
    if (!S.extracted || openQuestions() || S.draft) return;
    run(
      'Подготовка предложения',
      'Сравнение событийной загрузки и опроса. Подготовка операций и оснований…',
      () => {
        S.logs[0].push(notes.proposal);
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
    run('Обновление предложения', 'Добавляю условие запуска и обновляю сравнение с H0…', () => {
      S.revised = true;
      S.proposal = 'revised';
      S.logs[0].push(
        { user: true, text: 'Уточни порядок запуска продаж после загрузки справочника.' },
        {
          user: false,
          text: 'В редакцию П-01 добавлено условие готовности справочника по R-02.',
          link: ['Сравнить П-01', 'go', 'proposal'],
        },
      );
      commitAction('П-01 обновлено. База H0 сохранена.', 'proposal');
    }),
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
    commitAction('П-01 отклонено. Модель и HEAD остаются H0.', 'proposal');
  },
  accept: () => {
    if (S.invalid || S.draft || !['ready', 'revised'].includes(S.proposal)) return;
    S.logs[0].push(notes.accepted);
    S.proposal = 'accepted';
    S.draft = 1;
    commitAction('Изменение принято в Ч1. Опубликованная база — H0.', 'proposal');
  },
  view: (v) => {
    S.view = Number(v);
    S.tab = 'diagram';
    S.zoom = '1';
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
    commitAction('Исправление принято в Ч2. Запустите повторную проверку.', 'checks');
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
      `<p>Подготовленный пример замера: 5 000 продаж за день, 20 подразделений, 10 одновременных аналитиков. Максимальное время формирования сводки и CSV — 4,2 с при целевом пределе 5 с.</p>${sourceLink('N-01', 1)}<p class="desc tight">Подтверждение обновит допущение в A-01 и связанный риск в A-07.</p><div class="actions">${btn('Подтвердить замер и закрыть риск', 'measured', '', 'primary')}</div>`,
    ),
  measured: () => {
    S.assume = 'confirmed';
    commitAction('N-01 подтверждено. Риск A-07 закрыт.', 'checks');
  },
  publish: () => {
    const n = Number(document.querySelector('#draft-pick').value);
    if (!n || n > S.draft) return;
    if (n === 1 && S.early) {
      toast('Ч1 уже опубликован. HEAD H0a.');
      return;
    }
    showDialog(
      'Опубликовать Ч' + n + '?',
      `<dl><dt>Выбранная редакция</dt><dd>Ч${n}</dd><dt>База ветки</dt><dd>${headLabel()}</dd><dt>Результат</dt><dd>Запись ${n === 1 ? 'H0a' : 'H' + (n - 1)} в ветке task/SA-024</dd></dl><div class="actions">${btn('Подтвердить публикацию', 'post', n, 'primary')}${btn('Отмена', 'close')}</div>`,
    );
  },
  post: (v) => {
    const n = Number(v);
    if (n === 1) S.early = true;
    else S.pub = n - 1;
    commitAction('Опубликована выбранная редакция Ч' + n + ' · ' + headLabel(), 'release');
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
    go('resume');
  },
  analyze: () =>
    run(
      'Анализ внешнего снимка',
      'Сравниваю вызов справочника в H1 и EXT-1 с SEC-01 и каталогом…',
      () => {
        S.analyzed = true;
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
    commitAction('Исправление принято в Ч3. HEAD остаётся H1.', 'resume');
  },
  review2: () =>
    showDialog(
      'Повторная проверка затронутой части',
      `<p>Подтвердите назначение R-08 для сводного отчёта. Проверка сопоставит старт 06:05 с R-02, HTTPS/443 с SEC-01, а также сохранность решения D3.</p><div class="actions">${sourceLink('R-08', 2)}${btn('Подтвердить покрытие и проверить', 'run2', '', 'primary')}</div>`,
    ),
  run2: () =>
    run(
      'Проверка Ч3',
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
  const el = e.target.closest('[data-act]');
  if (el && !el.disabled) {
    handlers[el.dataset.act]?.(el.dataset.val || '');
  }
});
document.addEventListener('submit', (e) => {
  if (e.target.id === 'compose') {
    e.preventDefault();
    const txt = e.target.elements.message.value.trim();
    if (txt) chatReply(txt);
    else toast('Введите сообщение архитектора.');
  }
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'req-search')
    document.querySelector('#req-rows').innerHTML = reqTable(e.target.value);
  if (e.target.name === 'message') draftInput[S.chat - 1] = e.target.value;
});
document.addEventListener('change', (e) => {
  if (e.target.hasAttribute('data-scale')) {
    S.zoom = e.target.value;
    const inDialog = modal.open;
    render();
    if (inDialog) showDialog(viewName(S.view), canvas(S.view, true), true, false);
  }
});
modal.addEventListener('cancel', (e) => {
  e.preventDefault();
  handlers.close();
});
document.addEventListener('keydown', (e) => {
  if (
    e.key === '/' &&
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
render();
