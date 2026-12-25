import { HighlightQuery } from '../../shared/ui/content/highlight-query';
import { SearchHit } from '../../shared/ui/content/search-hit';
import { EffectiveRequirement } from './effective-requirement';
import { groupSources } from '../../shared/ui/labels/group-sources';
import { requirementDisplayText } from '../../shared/ui/labels/resource-labels';
import { ReadableContent } from '../../shared/ui/content/readable-content';
import { requirementLabel } from '../../shared/ui/labels/resource-labels';
import { categories, type Requirement } from '../../shared/api/resources/extractions';
import { Evidence } from './evidence';
import { BriefEditor } from './brief-editor';
import { briefText, type RequirementBrief } from '../../shared/api/resources/requirement-briefs';
import { DiscussButton } from '../clarifications';
import { useLocation, useSearchParams } from 'react-router';
import { useLayoutEffect, useMemo, useRef } from 'react';
import { readSourceReturn } from '../../shared/ui/navigation/source-return-state';
import { restoreSourcePosition } from '../../shared/ui/navigation/restore-source-position';
import {
  questionBlocksCompletion,
  type Decision,
  type Question,
} from '../../shared/api/resources/clarifications';
import { RequirementClarifications } from './requirement-clarifications';
import { resultLocation } from './result-location';

export function RequirementTable({
  requirements,
  briefs,
  query = '',
  runId,
  allRequirements = requirements,
  questions = [],
  decisions = [],
}: {
  requirements: Requirement[];
  briefs?: ReadonlyMap<string, RequirementBrief> | undefined;
  query?: string;
  runId: string;
  allRequirements?: Requirement[];
  questions?: Question[];
  decisions?: Decision[];
}) {
  const [search] = useSearchParams();
  const showGroupLabel = groupSources(allRequirements.flatMap((item) => item.sources)).length !== 1;
  const location = useLocation();
  const saved = useMemo(
    () => readSourceReturn(location.pathname + location.search),
    [location.pathname, location.search],
  );
  const { targetId } = resultLocation(search, location.hash);
  const selectedId = targetId?.startsWith('requirement-')
    ? targetId.slice('requirement-'.length)
    : saved?.id;
  const register = useRef<HTMLDivElement>(null);
  const restored = useRef<string | null>(null);
  useLayoutEffect(() => {
    const row = selectedId ? document.getElementById(`requirement-${selectedId}`) : null;
    if (!row || restored.current === location.key) return;
    if (saved && saved.id === selectedId && register.current) {
      return restoreSourcePosition(register.current, row, saved, () => {
        restored.current = location.key;
      });
    } else {
      row.scrollIntoView?.({ block: 'center' });
      row.focus();
    }
    restored.current = location.key;
  }, [selectedId, requirements, saved, location.key]);
  if (requirements.length === 0)
    return <p className="notice">В выбранной категории пока нет кандидатов требований.</p>;
  return (
    <div
      ref={register}
      data-source-register
      className="table-scroll register-scroll"
      aria-label="Таблица требований"
    >
      <table className="workspace-table requirements-table">
        <caption className="sr-only">Кандидаты требований</caption>
        <thead>
          <tr>
            <th>ID / категория</th>
            <th>Требование</th>
            <th>Состояние</th>
            <th>Источник и обсуждение</th>
          </tr>
        </thead>
        <tbody>
          {requirements.map((requirement) => (
            <tr
              key={requirement.id}
              id={`requirement-${requirement.id}`}
              aria-selected={selectedId === requirement.id}
              tabIndex={-1}
            >
              <td>
                <span className="requirement-id">
                  <HighlightQuery.Provider value={query}>
                    <SearchHit
                      text={requirementLabel(
                        requirement,
                        allRequirements.findIndex((item) => item.id === requirement.id),
                      )}
                    />
                  </HighlightQuery.Provider>
                </span>
                <span className="category-label">{categories[requirement.category]}</span>
              </td>
              <td>
                <EffectiveRequirement runId={runId} requirementId={requirement.id} />
                <RequirementContent
                  requirement={requirement}
                  query={query}
                  runId={runId}
                  brief={briefs?.get(requirement.id)}
                />
                <RequirementClarifications
                  runId={runId}
                  requirementId={requirement.id}
                  questions={questions}
                  decisions={decisions}
                />
              </td>
              <td>
                <span className="register-status">
                  {requirementState(requirement.id, requirement.category, questions, decisions)}
                </span>
              </td>
              <td>
                <Evidence
                  showGroupLabel={showGroupLabel}
                  sources={requirement.sources}
                  originalText={requirement.original_text}
                  runId={runId}
                  requirementId={requirement.id}
                  requirementText={requirement.normalized_text}
                />
                <DiscussButton
                  subject={{ kind: 'requirement', run_id: runId, requirement_id: requirement.id }}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function requirementState(
  id: string,
  category: Requirement['category'],
  questions: Question[],
  decisions: Decision[],
): string {
  const related = questions.filter((question) => question.requirement_ids.includes(id));
  if (related.some(questionBlocksCompletion)) return 'Требуется решение';
  if (related.some((question) => question.status === 'open')) return 'Открытый вопрос';
  const current = decisions.filter((decision) =>
    related.some(
      (question) =>
        question.id === decision.question_id && question.revision === decision.question_revision,
    ),
  );
  if (current.some((decision) => decision.resolution === 'rejected')) return 'Требуется пересмотр';
  if (
    current.some((decision) => decision.kind === 'assumption' && decision.resolution === 'pending')
  )
    return 'Допущение · открытый риск';
  if (current.some((decision) => decision.kind === 'answer')) return 'Ответ архитектора';
  if (current.some((decision) => decision.kind === 'assumption')) return 'Допущение подтверждено';
  return ['gap', 'contradiction'].includes(category)
    ? 'Вывод модели · кандидат'
    : 'Кандидат из документа';
}

function RequirementContent({
  requirement,
  query,
  runId,
  brief,
}: {
  requirement: Requirement;
  query: string;
  runId: string;
  brief: RequirementBrief | undefined;
}) {
  const concise = briefText(brief);
  const text = concise ?? requirementDisplayText(requirement);
  const matches = (value: string) =>
    query && value.toLocaleLowerCase('ru-RU').includes(query.toLocaleLowerCase('ru-RU'));
  const original =
    !matches(text) &&
    matches(requirement.original_text) &&
    !matches(requirementLabel(requirement, 0));
  return (
    <HighlightQuery.Provider value={query}>
      {concise ? (
        <p className="requirement-text">
          <SearchHit text={text} />
        </p>
      ) : (
        <ReadableContent
          className="requirement-text readable-content"
          text={text}
          pdfRequirement={requirement.sources.some((s) => s.locator?.kind === 'page')}
        />
      )}
      {brief && <BriefEditor requirement={requirement} runId={runId} brief={brief} />}
      {original && (
        <p className="notice">
          В оригинале · <SearchHit text={requirement.original_text} />
        </p>
      )}
      {matches(requirement.id) && (
        <p className="notice">
          ID · <SearchHit text={requirement.id} />
        </p>
      )}
    </HighlightQuery.Provider>
  );
}
