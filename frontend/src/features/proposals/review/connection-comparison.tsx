import type { ProposalView } from '../../../shared/api/resources/proposals';
import { comparedRows, type Candidate, type ComparisonRow } from './connection-changes';
import { connectionFields, previousTransport, type Contract } from './semantic-comparison';

function Connection({ row }: { row: ComparisonRow }) {
  const stable = row.values.filter(
    (value) => !value.changed && value.key !== 'port' && value.key !== 'security',
  );
  return (
    <div role="group" aria-label={row.label}>
      <strong>{row.label}</strong>
      {row.edited && <span className="manual-connection">Правили вручную</span>}
      {row.issue && <p>{row.issue}</p>}
      {row.issue && !row.values.length && <p>{row.original.join(' · ')}</p>}
      {row.values
        .filter((value) => !stable.includes(value))
        .map(({ label, was, now, changed }) => (
          <div key={label}>
            {label}{' '}
            {row.issue ? (
              was
            ) : changed ? (
              <>
                <del>{was || 'не указано'}</del> → <ins>{now || 'не указано'}</ins>
              </>
            ) : (
              <>{was} без изменений</>
            )}
          </div>
        ))}
      {stable.length > 0 && (
        <small>
          Без изменений · {stable.map(({ label, was }) => label + ' ' + was).join(' · ')}
        </small>
      )}
    </div>
  );
}

function SeparateCall({
  label,
  heading,
  settings,
  manual = false,
}: {
  label: string;
  heading: string;
  settings: Contract | undefined;
  manual?: boolean;
}) {
  const details = connectionFields.flatMap(([key, title]) => {
    const value = settings?.[key];
    return value ? [title + ' ' + String(value)] : [];
  });
  return (
    <div role="group" aria-label={label}>
      <strong>
        {heading} · {label}
      </strong>
      {manual && <span className="manual-connection">Правили вручную</span>}
      <span>{details.join(' · ') || 'Параметры не указаны'}</span>
    </div>
  );
}

function NewDirection({ call, accepted }: { call: Candidate; accepted: boolean }) {
  const direction =
    (call.source ?? 'Неизвестный инициатор') + ' → ' + (call.target ?? 'Неизвестный получатель');
  return (
    <SeparateCall
      label={call.parallel ? direction + ' · ' + call.name : direction}
      heading={accepted ? 'Стало' : 'Предлагается'}
      settings={call.settings}
    />
  );
}

function Direction({
  row,
  suggestion,
  accepted,
}: {
  row: ComparisonRow;
  suggestion: Candidate | 'ambiguous' | null;
  accepted: boolean;
}) {
  if (!suggestion) return <Connection row={row} />;
  if (suggestion === 'ambiguous') {
    return (
      <Connection
        row={{
          ...row,
          issue: 'Сопоставление неоднозначно. Сверьте все направления с тем же методом.',
        }}
      />
    );
  }
  return (
    <div className="direction-review">
      <SeparateCall
        label={row.label}
        heading="Было"
        settings={previousTransport(row.link)}
        manual={row.edited}
      />
      <p>Другое имя участника. Сверьте направление.</p>
      <NewDirection call={suggestion} accepted={accepted} />
    </div>
  );
}

export function ConnectionComparison({ proposal }: { proposal: ProposalView }) {
  if (!['ready', 'accepted'].includes(proposal.status)) return null;
  const rows = comparedRows(proposal);
  if (!rows) return null;
  const accepted = Boolean(proposal.accepted_version);
  if (!rows.changed && accepted) return null;
  return (
    <section className="connection-comparison" aria-label="Настройки соединений">
      {proposal.accepted_version ? (
        <h3>
          Настройки соединений · редакции №{proposal.base_version} и №{proposal.accepted_version}
        </h3>
      ) : (
        <>
          <h3>Принятие заменит схему и её решения</h3>
          <p>
            Редакция №{proposal.base_version} останется в истории. Ручные правки не переносятся
            автоматически.
          </p>
        </>
      )}
      {rows.changed && (
        <div className="compared-connections">
          {rows.groups.map(({ row, suggestion }, index) => (
            <Direction key={index} row={row} suggestion={suggestion} accepted={accepted} />
          ))}
          {rows.extra.map((call, index) => (
            <NewDirection key={index} call={call} accepted={accepted} />
          ))}
        </div>
      )}
      {!accepted && rows.manualChange && (
        <p>
          Если нужно сохранить прежние настройки, отклоните вариант или повторите правку после
          принятия.
        </p>
      )}
    </section>
  );
}
