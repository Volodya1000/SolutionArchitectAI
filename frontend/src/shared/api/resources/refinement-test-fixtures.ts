import { http, HttpResponse } from 'msw';
import type { ClarificationView } from './clarifications';
import type { Refinement, RefinementReview } from './requirement-refinements';

export function mockEmptyRefinements() {
  return http.get('/api/extractions/:id/requirement-refinements', () =>
    HttpResponse.json<Refinement[]>([]),
  );
}

export function mockRequirementDiscussion(chatId: string, analysis: ClarificationView) {
  const [requirement] = analysis.requirements;
  if (!requirement || analysis.requirements.length !== 1) {
    throw new Error('A requirement discussion needs exactly one pinned requirement');
  }
  const review: RefinementReview = {
    basis: {
      analysis,
      requirement_id: requirement.id,
      previous_id: null,
      previous_text: requirement.normalized_text,
      sources: requirement.sources,
      sources_current: true,
    },
    current: true,
    version: 0,
    events: [],
    history: [],
    last_message_id: null,
  };
  return [
    http.get(`/api/chats/${chatId}/discussion/clarifications`, () => HttpResponse.json(analysis)),
    http.get(`/api/chats/${chatId}/requirement-refinement`, () => HttpResponse.json(review)),
  ];
}
