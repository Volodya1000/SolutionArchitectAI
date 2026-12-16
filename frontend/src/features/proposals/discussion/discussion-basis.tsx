import type { BrdAddendum } from '../../../shared/api/resources/brd-addendums';
import type { Refinement } from '../../../shared/api/resources/requirement-refinements';
import { TaskLink } from '../../../shared/ui/navigation/task-link';
import type { Selection } from './discussion-draft';

type Analysis = Refinement['basis']['analysis'];
type Decision = Analysis['decisions'][number];

export function ApprovedRequirement({ refinement }: { refinement: Refinement }) {
  const { basis, content, revision } = refinement;
  return (
    <section className="discussion-basis" aria-label="Согласованное требование">
      <h4>Согласованное требование · редакция №{revision}</h4>
      <p className="proposal-text">{content.text}</p>
      <p>Область · {content.scope}</p>
      <p>Условия · {content.conditions}</p>
      <p>Отличие от BRD · {content.divergence}</p>
      <p>Причина · {content.reason}</p>
      <p>Остаётся открытым · {content.open_remainder}</p>
      <TaskLink
        to={`/requirements?run=${basis.analysis.run_id}&requirement=${basis.requirement_id}`}
      >
        Открыть требование в анализе
      </TaskLink>
      <h5>Исходные цитаты BRD</h5>
      {basis.sources.map((source) => (
        <div key={`${source.version_id}:${source.fragment_id}`}>
          <blockquote className="proposal-text">{source.quote}</blockquote>
          {source.version_id && (
            <TaskLink to={`/documents?version=${source.version_id}`}>
              Открыть исходную версию · {source.fragment_id}
            </TaskLink>
          )}
          <details>
            <summary>Версия и контрольная сумма</summary>
            <p>
              {source.version_id} · SHA-256 {source.sha256}
            </p>
          </details>
        </div>
      ))}
      {basis.related_refinements?.map((item) => (
        <details key={item.id}>
          <summary>Связанное уточнение · редакция №{item.revision}</summary>
          <p className="proposal-text">{item.content.text}</p>
          <p>Область · {item.content.scope}</p>
          <p>Условия · {item.content.conditions}</p>
          {item.source_versions.map((source) => (
            <blockquote key={source.fragment_id}>
              {source.quote} · SHA-256 {source.sha256}
            </blockquote>
          ))}
        </details>
      ))}
    </section>
  );
}

export function AddendumSnapshot({ addendum }: { addendum: BrdAddendum }) {
  return (
    <section aria-label="Выбранное дополнение" className="discussion-basis">
      <h5>
        Дополнение к BRD · {addendum.author} ·{' '}
        {new Date(addendum.created_at).toLocaleString('ru-RU')}
      </h5>
      <p className="proposal-text">{addendum.text}</p>
      <TaskLink to={`/documents?version=${addendum.source_version_id}&addendum=1#brd-addendums`}>
        Открыть дополнения этой версии BRD
      </TaskLink>
      <details>
        <summary>Идентификатор и контрольные суммы</summary>
        <p>
          {addendum.id} · SHA-256 {addendum.sha256}
        </p>
        <p>
          Версия BRD · {addendum.source_version_id} · SHA-256 {addendum.source_sha256}
        </p>
      </details>
    </section>
  );
}

export function DiscussionDecisions({
  decisions,
  selection,
  onChange,
}: {
  decisions: Decision[];
  selection: Selection;
  onChange?: (selection: Selection) => void;
}) {
  return (
    <section className="discussion-basis" aria-label="Решения и проверки">
      <h4>Выбранные решения · {selection.decisions.length}</h4>
      {decisions.map((decision) => (
        <div key={decision.decision_id}>
          {onChange && (
            <label className="proposal-confirm">
              <input
                type="checkbox"
                checked={selection.decisions.some(
                  (pin) => pin.decision_id === decision.decision_id,
                )}
                onChange={(event) => {
                  const { decision_id, revision } = decision;
                  const next = event.target.checked
                    ? [...selection.decisions, { decision_id, revision }]
                    : selection.decisions.filter((pin) => pin.decision_id !== decision_id);
                  onChange({ ...selection, decisions: next });
                }}
              />
              Использовать решение · {decision.text}
            </label>
          )}
          {!onChange && <p className="proposal-text">{decision.text}</p>}
          <TaskLink
            to={`/questions?run=${decision.run_id}&questions=all#decision-${decision.decision_id}`}
          >
            Решение · редакция №{decision.revision}
          </TaskLink>
          <p>Основание · {decision.basis}</p>
          {decision.scope && <p>Область решения · {decision.scope}</p>}
          {decision.kind === 'assumption' && (
            <p>
              Допущение ·{' '}
              {
                {
                  confirmed: 'подтверждено',
                  rejected: 'опровергнуто',
                  pending: 'ожидает проверки',
                }[decision.resolution]
              }{' '}
              {decision.resolution_reason}
            </p>
          )}
          {decision.source_versions.map((source) => (
            <details key={source.version_id}>
              <summary>Источник решения</summary>
              {source.version_id} · SHA-256 {source.sha256}
            </details>
          ))}
        </div>
      ))}
    </section>
  );
}

export function PendingWork({ analysis }: { analysis: Analysis }) {
  const open = analysis.questions.filter((question) => question.status === 'open');
  return (
    <section className="discussion-basis" aria-label="Риски и открытые вопросы">
      <h4>Риски на момент согласования · {analysis.risks.length}</h4>
      {analysis.risks.map((risk) => (
        <div key={risk.id}>
          <p>
            {
              { open: 'Открытый риск', closed: 'Закрытый риск', realized: 'Реализованный риск' }[
                risk.status
              ]
            }{' '}
            · {risk.consequences} · редакция №{risk.revision}
          </p>
          <p>Меры снижения · {risk.mitigation}</p>
          <TaskLink to={`/questions?run=${analysis.run_id}&tab=risks&risk=${risk.id}`}>
            {risk.status === 'open' ? 'Рассмотреть меры снижения отдельно' : 'Открыть риск'}
          </TaskLink>
        </div>
      ))}
      <h4>Открытые вопросы · {open.length}</h4>
      {open.map((question) => (
        <p key={question.id}>{question.text}</p>
      ))}
      <p className="notice">
        Предложение закрепляет ответственность компонента. Исполнение правил хранения и сроков (TTL)
        требует отдельной проверки. Принятие не закрывает вопросы и риски.
      </p>
    </section>
  );
}
