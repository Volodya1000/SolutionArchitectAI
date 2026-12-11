'use strict';

function linkedTopic(key, chat) {
  const [kind, value, id] = key.split('|');
  if (kind === 'source') {
    const requirement = reqs(Number(value)).find((r) => r.id === id);
    return {
      key,
      chat,
      label: (requirement?.title || id) + ' · ' + id + ' · BRD v' + value,
      link: ['source', value + '|' + id],
    };
  }
  if (kind === 'object' && obj(value)) {
    return { key, chat, label: obj(value).properties.название, link: ['object', value] };
  }
  if (kind === 'view') return { key, chat, label: viewName(Number(value)), link: ['view', value] };
  return null;
}
function saveTopic(topic) {
  const found = S.topics.find((item) => item.key === topic.key && item.chat === topic.chat);
  if (found) return found;
  S.topics.push(topic);
  return topic;
}
function openTopic(topic) {
  if (!topic) return;
  S.context = topic;
  S.chat = topic.chat;
  draftInput[S.chat - 1] = '';
  go('chat');
}
function restoreTopics() {
  for (const [index, messages] of S.logs.entries()) {
    for (const m of messages) {
      if (!m.topic) continue;
      const topic = linkedTopic(m.topic, index + 1);
      if (topic) saveTopic(topic);
    }
  }
  if (S.context) {
    const key = contextKey();
    S.context = saveTopic({ ...S.context, key, chat: S.chat });
  }
}
function discussionHistory() {
  const open = [
    row(
      'Проектирование отчётности',
      'Общее обсуждение требований и архитектуры',
      'chat',
      '1',
      'chat',
    ),
    row('Продолжение работы', 'Пересмотр проекта и внешних изменений', 'chat', '2', 'history'),
  ];
  const closed = [];
  if (S.draft) {
    closed.push(
      row(
        'Как загружать справочник',
        'Принятое решение D2 · исходное обсуждение и требование R-02',
        'original',
        '',
        'check',
      ),
    );
  }
  S.topics.forEach((topic, index) => {
    const messages = S.logs[topic.chat - 1].filter((m) => m.topic === topic.key);
    const last = messages.at(-1)?.text;
    const source = topic.chat === 1 ? 'Проектирование отчётности' : 'Продолжение работы';
    (topic.closed ? closed : open).push(
      row(esc(topic.label), esc(source + (last ? ' · ' + last : '')), 'opentopic', index, 'chat'),
    );
  });
  showDialog(
    'История обсуждений',
    `<div class="history-list"><h3>Открытые</h3>${open.join('')}<h3>Завершённые</h3>${closed.length ? closed.join('') : '<p class="desc">Здесь появятся завершённые темы и обсуждение принятого решения.</p>'}</div>`,
  );
}
function newTopicDialog() {
  showDialog(
    'Новая тема',
    `<form id="new-topic" class="topic-form"><label>О чём хотите спросить ИИ?<input name="subject" required maxlength="120" placeholder="Например, уточнить состав выгрузки" autocomplete="off"></label><p class="desc">Тема сохранится в истории обсуждений этого проекта.</p><div class="actions"><button class="btn primary">Начать обсуждение</button>${btn('Отмена', 'close')}</div></form>`,
  );
  modal.querySelector('[name="subject"]').focus();
}
function createTopic(subject) {
  const label = subject.trim();
  if (!label) {
    toast('Введите название темы.');
    return;
  }
  openTopic(saveTopic({ key: 'topic-' + Date.now(), chat: S.chat, label }));
  document.querySelector('#compose textarea')?.focus();
}
function toggleTopic() {
  S.context.closed = !S.context.closed;
  const topic = S.topics.find((item) => item.chat === S.chat && item.key === contextKey());
  topic.closed = S.context.closed;
  render();
}
