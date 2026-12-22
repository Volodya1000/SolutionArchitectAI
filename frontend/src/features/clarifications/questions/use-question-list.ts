import { useLocation } from 'react-router';
import type { ClarificationView, Question } from '../../../shared/api/resources/clarifications';

export function useQuestionList(
  view: ClarificationView,
  questions: Question[],
  selected: string | null,
  tabbed: boolean,
) {
  const { hash } = useLocation();
  const answer = hash.startsWith('#decision-')
    ? view.decisions.find((d) => d.decision_id === hash.slice(10))
    : undefined;
  const current = questions.find((q) => q.id === (selected ?? answer?.question_id)) ?? questions[0];
  return {
    entries: tabbed && current ? [current] : questions,
    active: tabbed && questions.length > 1 ? current : undefined,
  };
}
