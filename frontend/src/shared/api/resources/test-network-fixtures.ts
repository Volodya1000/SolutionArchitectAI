export function fixtureId(label: string): string {
  let hash = 2166136261;
  for (const character of label) hash = Math.imul(hash ^ character.charCodeAt(0), 16777619) >>> 0;
  const hexadecimal = hash.toString(16).padStart(8, '0');
  return `${hexadecimal}-0000-4000-8000-${hexadecimal}0000`;
}

export function fixtureHash(label: string): string {
  const hexadecimal = fixtureId(label).replaceAll('-', '');
  return hexadecimal + hexadecimal;
}

export const storedModelProfileFixture = {
  approximate_chars_per_token: 1,
  base_url: 'http://fake-llm:8000/v1',
  concurrency: 1,
  context_window: 16000,
  input_limit: null,
  model: 'fake-chat',
  output_limit: 2048,
  response_expansion: 2,
  retry: {
    network_retries: 1,
    validation_retries: 1,
    max_total_requests: 128,
    deadline_seconds: 120,
    request_timeout_seconds: 30,
    backoff_initial: 0,
    backoff_max: 0,
    jitter: 0,
  },
  service_tokens: 256,
  shared_context: true,
  structured_mode: 'native_json_schema' as const,
  temperature: 0.2,
  tokenizer_encoding: null,
};

export const clarificationModelProfileFixture = {
  name: 'fake-chat',
  mode: 'native_json_schema' as const,
  context_window: 16000,
  input_limit: null,
  output_limit: 2048,
  service_tokens: 256,
  shared_context: true,
};

export function emptyOverview(taskId: string, title: string) {
  return {
    project: { id: fixtureId('project'), title: 'Проект' },
    task: { id: taskId, title },
    documents_count: 0,
    analyses: { items: [], has_more: false },
    selected_analysis: null,
    architecture: null,
    questions: [],
    metrics: [],
    next_action: {
      kind: 'upload_documents',
      href: '/documents',
      question_id: null,
      question: null,
    },
    links: {
      analysis: null,
      architecture: '/model',
      documents: '/documents',
      questions: '/questions',
    },
  };
}

export const emptyChecks = {
  version: null,
  draft: null,
  history: [],
  current_ids: [],
  issues: [],
  risks: [],
};
