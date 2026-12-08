'use strict';

const demoModelIds = ['Qwen3-14B', 'Qwen3-32B'];
const providerStorage = 'solutionarchitect.desktop.providers.v1';
const defaultModelConfig = {
  providers: [{ name: 'Сервер проектирования', url: 'https://llm.example/v1' }],
  active: 0,
  model: demoModelIds[0],
};
let modelConfig = defaultModelConfig;
try {
  const saved = JSON.parse(localStorage.getItem(providerStorage));
  if (saved?.providers?.[saved.active] && demoModelIds.includes(saved.model)) modelConfig = saved;
} catch {
  // The demo also runs from disk when browser storage is unavailable.
}
let inspectedProvider = modelConfig.active;
function saveModelConfig() {
  try {
    localStorage.setItem(providerStorage, JSON.stringify(modelConfig));
  } catch {
    toast('Настройки моделей доступны до закрытия вкладки.');
  }
}
function modelSettings() {
  const provider = modelConfig.providers[inspectedProvider];
  const providerList = modelConfig.providers
    .map(
      (p, i) =>
        `<button type="button" class="provider-entry" aria-pressed="${i === inspectedProvider}" data-act="inspectprovider" data-val="${i}"><span class="provider-glyph">${icon('branch')}</span><span><b>${esc(p.name)}</b><small>${esc(new URL(p.url).host)}</small></span>${icon('right')}</button>`,
    )
    .join('');
  const models = demoModelIds
    .map((id, i) => {
      const active = inspectedProvider === modelConfig.active && modelConfig.model === id;
      return `<div class="model-choice"><span>${icon('layers')}<b>${id}</b></span>${active ? pill('Используется в чате', 'green') : btn('Выбрать для чата', 'selectmodel', i)}</div>`;
    })
    .join('');
  return `<p class="desc model-settings-note">Подключения к OpenAI-совместимым API. В прототипе список моделей подготовлен заранее, все настройки сохраняются в этом браузере.</p>
  <div class="provider-layout"><section class="panel"><div class="headrow"><h2>Провайдеры</h2></div><div class="provider-list">${providerList}</div>${btn('Добавить провайдера', 'providerform', 'new', '', 'plus')}</section>
  <section class="panel provider-detail"><div class="headrow"><h2>${esc(provider.name)}</h2>${btn('Изменить', 'providerform', inspectedProvider)}</div><div class="endpoint"><small>Базовый URL API</small><code>${esc(provider.url)}</code></div>
  <div class="headrow"><h3>Доступные модели</h3>${btn('Обновить список', 'refreshmodels', '', 'link')}</div>${models}
  <div class="actions">${S.taskOpen ? btn('Открыть обсуждение', 'go', 'chat', '', 'chat') : btn('К проектам', 'go', 'projects')}</div></section></div>`;
}
function providerForm(value) {
  const editing = value !== 'new';
  const p = editing ? modelConfig.providers[Number(value)] : { name: '', url: '' };
  showDialog(
    editing ? 'Изменить подключение' : 'Добавить провайдера',
    `<form id="provider-form" class="topic-form provider-form" data-index="${esc(value)}"><label>Название провайдера<input name="providerName" required maxlength="80" value="${esc(p.name)}" placeholder="Локальный сервер"></label><label>Базовый URL API<input name="baseUrl" type="url" required maxlength="500" value="${esc(p.url)}" placeholder="http://localhost:1234/v1"></label><p class="desc">Демо вернёт подготовленный список моделей. Запрос на введённый адрес не отправляется.</p><div class="actions"><button class="btn primary">Сохранить и получить модели</button>${btn('Отмена', 'close')}</div></form>`,
  );
  modal.querySelector('[name="providerName"]').focus();
}
function storeProvider(form) {
  const nameField = form.elements.providerName,
    urlField = form.elements.baseUrl;
  const name = nameField.value.trim();
  if (!name) {
    nameField.setCustomValidity('Введите название провайдера.');
    return nameField.reportValidity();
  }
  let url;
  try {
    url = new URL(urlField.value.trim());
    if (
      !['https:', 'http:'].includes(url.protocol) ||
      url.username ||
      url.password ||
      url.search ||
      url.hash
    )
      throw Error();
  } catch {
    urlField.setCustomValidity(
      'Укажите базовый адрес HTTP или HTTPS без учётных данных, параметров и фрагмента.',
    );
    return urlField.reportValidity();
  }
  const endpoint = url.href.replace(/\/+$/, '');
  const isNew = form.dataset.index === 'new';
  const index = isNew ? modelConfig.providers.length : Number(form.dataset.index);
  if (modelConfig.providers.some((p, i) => i !== index && p.url === endpoint)) {
    urlField.setCustomValidity('Провайдер с таким адресом уже есть в списке.');
    return urlField.reportValidity();
  }
  run('Получение списка моделей', 'Чтение подготовленного списка OpenAI-совместимого API…', () => {
    modelConfig.providers[index] = { name, url: endpoint };
    inspectedProvider = index;
    saveModelConfig();
    go('providers');
    toast('Подключение сохранено. Выберите модель для чата.');
  });
}
function selectModel(index) {
  modelConfig.active = inspectedProvider;
  modelConfig.model = demoModelIds[Number(index)];
  saveModelConfig();
  say('Для новых ответов выбрана ' + modelConfig.model);
}
function chatModelButton() {
  const p = modelConfig.providers[modelConfig.active];
  return `<button type="button" class="chat-model" data-act="chatmodel" aria-label="Настройки модели чата · ${esc(modelConfig.model)}" title="${esc(p.name)} · выбрать модель для новых ответов">${icon('layers')}<span>Модель</span><b>${esc(modelConfig.model)}</b>${icon('right')}</button>`;
}
