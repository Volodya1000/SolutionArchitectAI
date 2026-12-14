'use strict';
const paths = {
  code: '<path d="m8 7-5 5 5 5m8-10 5 5-5 5m-3-15-2 20"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  folder: '<path d="M3 7V5h6l2 2h10v12H3z"/>',
  doc: '<path d="M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h6"/>',
  list: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="m7 9 1 1 2-3m2 2h5m-10 6 1 1 2-3m2 2h5"/>',
  chat: '<path d="M21 11a8 8 0 0 1-8 8H8l-5 3 1-6a8 8 0 0 1 7-12h2a8 8 0 0 1 8 7z"/><path d="M8 10h8m-8 4h5"/>',
  model: '<path d="m12 2 9 5-9 5-9-5zM3 7v10l9 5 9-5V7m-9 5v10"/>',
  layers: '<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
  shield: '<path d="m12 2 8 3v7c0 5-5 8-8 10-3-2-8-5-8-10V5z"/><path d="m8 12 3 3 5-6"/>',
  box: '<path d="m3 7 9-5 9 5v11l-9 4-9-4zM3 7l9 5 9-5m-9 5v10m-5-18 10 5"/>',
  branch:
    '<circle cx="7" cy="5" r="2"/><circle cx="7" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M7 7v10m0-2c8 0 11-2 11-6"/>',
  route:
    '<circle cx="5" cy="6" r="2"/><circle cx="19" cy="18" r="2"/><path d="M7 6h8a3 3 0 1 1 0 6H9a3 3 0 0 0 0 6h8"/>',
  hash: '<path d="m10 3-3 18m10-18-3 18M4 9h17M3 15h17"/>',
  right: '<path d="m9 5 7 7-7 7"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  back: '<path d="M20 12H5m6 6-6-6 6-6"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/>',
  moon: '<path d="M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z"/>',
  book: '<path d="M3 4q6-2 9 2 3-4 9-2v15q-5-2-9 2-4-4-9-2zM12 6v14"/>',
  warning: '<path d="m12 3 10 17H2zM12 9v5m0 2v1"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 5 2c-1 1-2 1-2 3m0 2v1"/>',
  flash: '<path d="m13 2-9 12h7l-1 8 10-13h-8z"/>',
  split:
    '<rect x="9" y="2" width="6" height="5" rx="1"/><rect x="2" y="17" width="6" height="5" rx="1"/><rect x="16" y="17" width="6" height="5" rx="1"/><path d="M12 7v4H5v6m7-6h7v6"/>',
  dots: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  x: '<path d="m6 6 12 12M18 6 6 18"/>',
  download: '<path d="M12 2v14m-5-5 5 5 5-5M4 16v5h16v-5"/>',
  upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 17v4h16v-4"/>',
  activity: '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
  eye: '<path d="M2 12q10-15 20 0-10 15-20 0z"/><circle cx="12" cy="12" r="3"/>',
  paperclip: '<path d="m8 13 7-7a3 3 0 0 1 4 4l-9 9a5 5 0 0 1-7-7l10-10m-6 13 9-9"/>',
  sidebar: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  sliders: '<path d="M4 6h16M4 12h16M4 18h16m-12-15v6m8 0v6m-6 0v6"/>',
  person: '<circle cx="12" cy="7" r="4"/><path d="M4 21c0-9 16-9 16 0"/>',
  history: '<path d="M3 11a9 9 0 1 1 2 7M3 4v7h7m2-5v6l4 2"/>',
  spark: '<path d="m12 3 2 6 6 3-6 2-2 7-3-7-6-2 6-3z"/>',
  expand: '<path d="M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6"/>',
};
const icon = (name) =>
  '<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
  (paths[name] || paths.doc) +
  '</svg>';
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const btn = (label, act, value = '', css = '', symbol = '') =>
  `<button type="button" class="btn ${css}" data-act="${act}" data-val="${esc(value)}">${symbol ? icon(symbol) : ''}${esc(label)}</button>`;
const ib = (label, act, symbol) =>
  `<button class="iconbtn" aria-label="${label}" title="${label}" data-act="${act}">${icon(symbol)}</button>`;
const pill = (s, c = 'violet') => `<span class="pill ${c}">${s}</span>`;
const tag = (s) => `<span class="tag">${esc(s)}</span>`;
const artifactDescriptions = {
  'A-01':
    'Реестр связывает требования с фрагментами BRD, ответами архитектора и принятыми допущениями.',
  'A-02':
    'Каталог описывает наборы данных. Матрица показывает их источники, получателей и периодичность передачи.',
  'A-03':
    'Схема показывает, откуда приходят данные, куда передаются и какие сервисы их читают или записывают. Стрелка потока указывает направление движения данных.',
  'A-04':
    'Каталог систем и матрица вызовов указывают инициатора, интерфейс, протокол, защиту и связанные потоки.',
  'A-05':
    'Схема показывает, кто вызывает другую систему и по какому защищённому интерфейсу. Стрелка указывает направление вызова.',
  'A-06':
    'Общая модель содержит объекты, связи, свойства, представления и ссылки на источники. У объекта один ID во всех видах.',
  'A-07':
    'Здесь собраны основания решений, альтернативы, риски допущений и результаты автоматических и ручных проверок.',
};
const isDiagram = (id) => id === 'A-03' || id === 'A-05';
function artifactBadge(id) {
  return btn(isDiagram(id) ? 'Как читать схему' : 'Об артефакте', 'artifactinfo', id, 'link', 'help');
}
function artifactInfo(id) {
  const [, name, file] = REPORT.artifacts.find((a) => a[0] === id);
  if (isDiagram(id)) {
    showDialog(
      name,
      `<p>${artifactDescriptions[id]}</p>
       <p><b>ArchiMate</b> — язык описания архитектуры. Он задаёт условные обозначения элементов и связей на этой схеме.</p>
       <p class="desc tight">Код схемы написан на PlantUML. В итоговом комплекте схема сохранена в формате ${file.split('.').pop().toUpperCase()}.</p>
       ${modal.open ? '' : btn('Вернуться к схеме', 'close')}`,
    );
    return;
  }
  showDialog(
    name,
    '<p>' +
      artifactDescriptions[id] +
      '</p><p class="desc tight">Формат в итоговом комплекте · ' +
      file.split('.').pop().toUpperCase() +
      '</p>' +
      btn('Открыть артефакт', 'artifact', id),
  );
}
const down = (s, path) => `<a class="btn" download href="${path}">${icon('download')}${esc(s)}</a>`;
const callout = (title, body, c = '') =>
  `<div class="callout ${c}"><h3>${title}</h3><div>${body}</div></div>`;
const panel = (title, body, meta = '') =>
  `<section class="panel"><div class="headrow"><h2>${title}</h2>${meta}</div>${body}</section>`;
const row = (title, desc, act, val = '', sym = 'doc', col = 'violet') =>
  `<button class="rowbtn" data-act="${act}" data-val="${esc(val)}"><span class="iconbox ${col}">${icon(sym)}</span><span><b>${title}</b><small class="desc">${desc}</small></span><span class="end">${icon('right')}</span></button>`;
const table = (heads, rows) =>
  `<div class="tablebox"><table><thead><tr>${heads.map((h) => '<th>' + h + '</th>').join('')}</tr></thead><tbody>${rows.map((r) => '<tr>' + r.map((v) => '<td>' + v + '</td>').join('') + '</tr>').join('')}</tbody></table></div>`;
const diff = (before, after) =>
  `<div class="diff">
    <div><div class="overline">− Было</div><div class="pink">${before}</div></div>
    <div><div class="overline">+ Предлагается</div><div class="green">${after}</div></div>
  </div>`;
const details = (title, body) => `<details><summary>${title}</summary><div>${body}</div></details>`;
const gated = (label, act, ok, reason, val = '') =>
  ok
    ? btn(label, act, val, 'primary')
    : `<button class="btn" disabled>${label}</button><p class="disabled-note">${reason}</p>`;
const obj = (id) => REPORT.objects.find((o) => o.id === id || o.alias === id);
const objectLink = (id) => btn(obj(id).properties.название, 'object', obj(id).id, 'link');
const sourceLink = (id, v) => btn(id + ' · BRD v' + v, 'source', v + '|' + id, 'link', 'doc');
function sourceGroup(ids, version) {
  if (!ids.length) return '';
  const label = 'Источники · BRD v' + version;
  return `<div class="chips" role="group" aria-label="${label}">${tag(label)}${ids
    .map((id) => btn(id, 'source', version + '|' + id, 'link', 'doc'))
    .join('')}</div>`;
}
const screens = {
  home: ['Обзор проектирования', 'grid'],
  docs: ['Документы', 'doc'],
  req: ['Требования', 'list'],
  questions: ['Вопросы', 'help'],
  chat: ['Обсуждения', 'chat'],
  proposal: ['Предложения', 'layers'],
  model: ['Модель и схемы', 'split'],
  checks: ['Проверки', 'shield'],
  release: ['Публикация', 'branch'],
  kit: ['Итоговые артефакты', 'box'],
  projects: ['Проекты', 'folder'],
  providers: ['Настройки моделей', 'sliders'],
  resume: ['Продолжение проекта', 'history'],
};
const key = 'solutionarchitect.desktop.v1';
function initialZoom() {
  return matchMedia('(min-width: 1100px)').matches ? 'fit' : '1';
}
function fresh() {
  return {
    page: 'home',
    doc: false,
    extracted: false,
    name: 'BRD-v1.md',
    name2: 'BRD-v2.md',
    answer: false,
    assume: 'open',
    proposal: 'none',
    revised: false,
    rejection: '',
    draft: 0,
    checked: false,
    fixed: false,
    manual: false,
    pub: 0,
    approved: 0,
    merged: 0,
    version: 1,
    analyzed: false,
    repair: 'none',
    review2: false,
    chat: 1,
    logs: [[], []],
    topics: [],
    sidebarCollapsed: false,
    events: [],
    theme: 'system',
    guide: true,
    demoIntroSeen: false,
    questionFilter: 'open',
    reqKind: 'functional',
    supplements: {},
    sketchGuard: false,
    view: 0,
    tab: 'diagram',
    zoom: initialZoom(),
    context: null,
    taskOpen: false,
  };
}
const notes = {
  answer: { user: true, text: REPORT.q1, link: ['R-04 · источник', 'source', '1|R-04'] },
  assume: {
    user: true,
    text: 'Принимаю допущение N-01 до контрольного прогона. Ответственный — архитектор. Зафиксировать риск задержки.',
    link: ['N-01 · источник', 'source', '1|N-01'],
  },
  proposal: {
    user: false,
    text: 'П-01 · Для продаж предложен корпоративный Kafka, для справочника — чтение по расписанию. HTTP-опрос продаж потребовал бы нового интерфейса.',
    link: ['Открыть П-01 и сравнение', 'proposalref'],
  },
  accepted: {
    user: true,
    text: 'M1 · Принимаю предложение П-01 целиком. По решению D2 продажи идут через Kafka, полный справочник — по расписанию в 06:00 UTC. Каталог предоставляет справочник к 05:45.',
    link: ['D2 · решение и основание', 'decision', '1'],
  },
};
function checkpoint(n) {
  const x = fresh();
  x.taskOpen = n > 0;
  x.doc = n >= 1;
  x.extracted = n >= 2;
  if (n >= 1) x.events.push('Загружен BRD v1');
  if (n >= 2) x.events.push('Извлечены 10 требований');
  if (n >= 3) {
    x.answer = true;
    x.assume = 'accepted';
    x.proposal = 'ready';
    x.events.push('Подготовлено предложение П-01');
    x.logs[0].push(notes.answer, notes.assume, notes.proposal);
  }
  if (n >= 4) {
    x.proposal = 'accepted';
    x.draft = 1;
    x.revised = true;
    x.checked = true;
    x.events.push('Принят черновик №1');
    x.logs[0].push(notes.accepted);
  }
  if (n >= 5) {
    x.draft = 2;
    x.fixed = true;
    x.manual = true;
    x.assume = 'confirmed';
    x.events.push('Проверки черновика №2 завершены');
  }
  if (n >= 6) x.pub = 1;
  if (n >= 7) {
    x.approved = 1;
    x.merged = 1;
    x.chat = 2;
    x.events.push('Согласована и объединена редакция H1');
  }
  if (n === 9) {
    Object.assign(x, {
      version: 2,
      analyzed: true,
      repair: 'accepted',
      draft: 3,
      review2: true,
      pub: 2,
      approved: 2,
      merged: 2,
    });
    x.events.push('BRD v2 зарегистрирован', 'Согласована и объединена редакция H2');
  }
  return x;
}
let S;
try {
  S = Object.assign(fresh(), JSON.parse(localStorage.getItem(key)) || checkpoint(2));
} catch {
  S = checkpoint(2);
}
if (typeof S.context !== 'object') S.context = null;
if (S.page === 'project') {
  S.page = 'home';
  S.taskOpen = true;
}
if (!screens[S.page]) S.page = 'home';
// Older demo sessions use compact revision labels in generated messages and history.
function revisionText(text) {
  return text
    .replace(/Ч([1-3])(?!\d)/g, 'черновик №$1')
    .replace(/черновик черновик/gi, 'черновик')
    .replace(/D2@([12])/g, 'D2 (редакция $1)')
    .replace(/R-02@1/g, 'R-02 из BRD v1');
}
function save() {
  try {
    localStorage.setItem(key, JSON.stringify(S));
  } catch {
    toast('Хранилище браузера недоступно. Прогресс сохранится до закрытия вкладки.');
  }
}
function theme() {
  document.documentElement.dataset.theme =
    S.theme === 'system'
      ? matchMedia('(prefers-color-scheme:dark)').matches
        ? 'dark'
        : 'light'
      : S.theme;
}
const reqs = (v = S.version) => (v === 2 ? REPORT.req2 : REPORT.req);
// The fixture is in registration order. Both the counter and the list use these records.
function taskQuestions() {
  if (!S.extracted) return [];
  return [
    {
      id: '1',
      code: 'Q-01',
      requirement: 'R-04',
      title: 'Дата отчёта старше 30 дней',
      action: 'Нужен ответ архитектора',
      description: 'Решите, что показать аналитику при выборе такой даты.',
      open: !S.answer,
      closed: 'Ответ сохранён',
      color: 'orange',
    },
    {
      id: '2',
      code: 'Q-02',
      requirement: 'N-01',
      title: 'Время формирования сводки',
      action: 'Рассмотреть допущение',
      description: 'Замера ещё нет. Решите, можно ли проектировать до проверки времени ответа.',
      open: S.assume === 'open',
      closed: S.assume === 'confirmed' ? 'Замер подтверждён' : 'Допущение принято',
      color: 'blue',
    },
  ];
}
const openQuestions = () => taskQuestions().filter((q) => q.open).length;
const current = () =>
  S.version === 2 && S.repair !== 'accepted'
    ? 'Редакция 1'
    : S.draft
      ? 'Черновик №' + S.draft
      : 'Исходная модель';

function go(page) {
  S.page = page;
  closeDialog();
  render();
  const w = document.querySelector('.workspace');
  if (w) w.scrollTop = 0;
  document.querySelector('h1')?.focus({ preventScroll: true });
}
function toast(msg) {
  const box = document.querySelector('#toast');
  box.textContent = msg;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (box.textContent = ''), 3400);
}
const modal = document.querySelector('#dialog');
let dialogStack = [];
function showDialog(title, html, wide = false, remember = true) {
  if (remember && modal.open) {
    const focus = document.activeElement;
    const canvas = modal.querySelector('.canvas');
    const position = canvas && { left: canvas.scrollLeft, top: canvas.scrollTop };
    dialogStack.push({ nodes: [...modal.childNodes], className: modal.className, scroll: modal.scrollTop, focus, position });
  }
  modal.className = wide ? 'wide' : '';
  modal.innerHTML = `<header class="dhead"><h2 id="dialog-title">${title}</h2>${ib('Закрыть', 'close', 'x')}</header><div class="dbody">${dialogStack.length ? btn('Назад', 'dialogback', '', 'link', 'back') : ''}${html}</div>`;
  if (!modal.open) modal.showModal();
  else modal.querySelector('[data-act="dialogback"], [data-act="close"]').focus();
  modal.scrollTop = 0;
}
function closeDialog() {
  if (modal.open) modal.close();
  dialogStack = [];
}
function demoIntro() {
  closeDialog();
  document.querySelector('.top [data-act="demo"]').focus({ preventScroll: true });
  showDialog(
    'Как смотреть прототип',
    `<div class="demo-intro"><p>Вы можете открыть один и тот же проект на разных этапах проектирования. С выбором этапа меняются содержимое вкладок и доступные действия архитектора.</p>
    <ul><li><b>Предложение на рассмотрении.</b> Сравните варианты и примите или отклоните предложение ИИ.</li><li><b>Две согласованные редакции.</b> Откройте готовые диаграммы и сравните результаты по двум версиям BRD.</li></ul>
    <p>Чтобы сменить этап во время просмотра, нажмите <strong>«Этапы демо»</strong> вверху справа.</p>
    <div class="actions">${btn('Выбрать этап', 'demo', '', 'primary', 'sliders')}${btn('Продолжить просмотр', 'close')}</div></div>`,
  );
  modal.querySelector('[data-act="demo"]').focus();
}
function demoTools() {
  closeDialog();
  showDialog(
    'Этапы демо',
    `<p class="desc">Выберите этап, чтобы открыть проект в соответствующем состоянии. Выбор заменит текущий прогресс в этом браузере.</p><div class="grid2">${[
      ['С открытия проекта', 0],
      ['Извлечённые требования', 2],
      ['Предложение на рассмотрении', 3],
      ['Кандидат с отсутствующей ссылкой', 8],
      ['Блокирующее замечание', 4],
      ['Публикация черновика', 5],
      ['Возвращение после перерыва', 7],
      ['Две согласованные редакции', 9],
    ]
      .map(([t, n]) => btn(t, 'jump', n))
      .join(
        '',
      )}</div><div class="line"></div><div class="actions">${btn('Как смотреть прототип', 'intro')}${btn(S.guide ? 'Скрыть инструкцию' : 'Показать инструкцию', 'guide')}${btn('Ошибка следующей операции', 'arm')}${btn('Сбросить прохождение', 'reset', '', 'danger')}</div><p class="desc tight">Сбой можно воспроизвести при загрузке, извлечении, ответе в чате или проверке.</p><a class="btn" href="alternative.html?theme=${S.theme}">${icon('grid')}Сравнить компоновки</a>`,
  );
}

const projectName = 'Система формирования отчётности';
const designSections = ['docs', 'req', 'questions', 'chat', 'proposal'];
const architectureSections = ['model', 'checks', 'release', 'kit'];
function inProject() {
  return S.page === 'providers' ? S.taskOpen : S.page !== 'projects';
}
function projectPicker() {
  const selected = inProject() || S.taskOpen;
  return `<details class="project-picker"><summary><span class="picker-icon">${icon('folder')}</span><span class="picker-value"><small>Текущий проект</small><b>${selected ? projectName : 'Выберите проект'}</b></span>${icon('down')}</summary><div class="project-options"><small>Доступные проекты</small><button class="project-option" data-act="openproject"><span><b>${projectName}</b><small>Открыть обзор проекта</small></span>${selected ? icon('check') : ''}</button>${btn('Новый проект', 'newproject', '', '', 'plus')}${selected ? btn('Репозиторий модели', 'repository', '', 'link', 'branch') : ''}${S.page === 'projects' ? '' : btn('Все проекты', 'go', 'projects', 'link')}</div></details>`;
}
function navigation() {
  showDialog(
    'Меню',
    projectPicker() +
      '<nav class="phone-links" aria-label="Разделы проекта">' +
      (inProject() ? menuSections((id) => sectionButton(id, true)) : '') +
      sectionButton('providers', true) +
      '</nav>',
  );
}
function sectionButton(id, mobile = false) {
  const active = S.page === id || (S.page === 'resume' && id === 'chat');
  const count = id === 'questions' ? openQuestions() : 0;
  return `<button class="${mobile ? 'btn' : 'navitem'} ${active ? (mobile ? 'primary' : 'on') : ''}" ${active ? 'aria-current="page"' : ''} data-act="go" data-val="${id}">${icon(screens[id][1])}${screens[id][0]}${count ? '<small class="question-count" aria-label="Открытых вопросов: ' + count + '">' + count + '</small>' : ''}</button>`;
}
function menuSections(link) {
  return (
    link('home') +
    '<div class="navlabel">Требования и решения</div>' +
    designSections.map(link).join('') +
    '<div class="navlabel">Архитектура</div>' +
    architectureSections.map(link).join('')
  );
}
function shell(body) {
  const task = inProject();
  const taskNav = task
    ? `<nav aria-label="Разделы проекта">${menuSections((id) => sectionButton(id))}</nav>`
    : '';
  return `<aside class="side" id="project-sidebar"><div class="brand"><img src="assets/mark.svg" alt=""><span>SolutionArchitect<em>AI</em></span></div><div class="side-project">${projectPicker()}</div>${taskNav}<div class="side-settings">${sectionButton('providers')}</div></aside>
  <div class="shell"><header class="top"><button class="iconbtn sidebar-toggle" aria-controls="project-sidebar" aria-expanded="${!S.sidebarCollapsed}" aria-label="${S.sidebarCollapsed ? 'Развернуть' : 'Свернуть'} боковое меню" title="${S.sidebarCollapsed ? 'Развернуть' : 'Свернуть'} боковое меню" data-act="sidebar">${icon('sidebar')}</button><div class="inline mobile-nav">${btn('Меню', 'navigation', '', '', 'grid')}</div><div class="actions"><button class="demo-button" type="button" data-act="demo" aria-haspopup="dialog">${icon('sliders')}Этапы демо</button>${ib('Выбрать тему', 'theme', document.documentElement.dataset.theme === 'dark' ? 'moon' : 'sun')}</div></header>
  <main class="workspace" id="main" tabindex="-1"><div class="inner"><div class="titleline"><h1 tabindex="-1">${screens[S.page][0]}</h1>${S.page === 'home' ? btn('Маршрут просмотра', 'guidepanel', '', '', 'route') : ''}</div>${body}</div></main></div>`;
}
