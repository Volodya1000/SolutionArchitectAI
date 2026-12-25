import { type ProposalChoices, type ProposalView } from '../../../shared/api/resources/proposals';
import { sessionStore } from '../../../shared/storage/session-storage';
import { displayTitle } from '../../../shared/ui/content/display-text';
import { ProposalEvidence } from '../evidence/proposal-evidence';
import { proposalEvidenceKey, type DraftFields } from './proposal-draft';
export function ProposalSketchChoice({
  parent,
  draft,
  setDraft,
  storageKey,
}: DraftFields & { parent: ProposalView | undefined; storageKey: string }) {
  if (!parent?.source_sketch_id) return null;
  return (
    <div>
      <label className="proposal-confirm">
        <input
          type="checkbox"
          checked={draft.includeParentSketch}
          onChange={(event) => {
            setDraft({ ...draft, includeParentSketch: event.target.checked, confirmed: null });
            sessionStore.set(
              `${storageKey}:source-sketch`,
              event.target.checked ? 'include' : 'omit',
            );
          }}
        />
        Использовать исходный эскиз предложения
      </label>
      <p>Если база изменилась, можно подготовить исправление без прежнего эскиза.</p>
    </div>
  );
}

export function ProposalRequest({
  draft,
  setDraft,
  storageKey,
  revising,
}: DraftFields & { storageKey: string; revising: boolean }) {
  return (
    <>
      <label>
        Запрос изменения
        <textarea
          required
          placeholder="Например, покажи, кто обрабатывает ошибку каталога"
          value={draft.request}
          onChange={(event) => {
            setDraft({ ...draft, request: event.target.value, confirmed: null });
            sessionStore.set(storageKey, event.target.value);
          }}
        />
      </label>
      {revising && (
        <label>
          Что исправить
          <textarea
            required
            value={draft.feedback}
            onChange={(event) => {
              setDraft({ ...draft, feedback: event.target.value, confirmed: null });
              sessionStore.set(`${storageKey}:feedback`, event.target.value);
            }}
          />
        </label>
      )}
    </>
  );
}

export function ProposalChoiceFields({
  choices,
  draft,
  setDraft,
  taskId,
}: DraftFields & { choices: ProposalChoices; taskId: string }) {
  const selected = choices.requirements.find((item) => item.id === draft.requirementId);
  return (
    <>
      <p>На основе редакции №{choices.base_version}</p>
      <ProposalSelection
        choices={choices}
        requirementId={draft.requirementId}
        fixed={Boolean(draft.discussion)}
        viewId={draft.viewId}
        selectRequirement={(value) => setDraft({ ...draft, requirementId: value, confirmed: null })}
        selectView={(value) => setDraft({ ...draft, viewId: value, confirmed: null })}
      />
      {selected && (
        <ProposalEvidence requirement={selected} taskId={taskId} version={choices.base_version} />
      )}
      {selected && selected.blockers.length > 0 && (
        <div role="alert">
          <p>Сначала разрешите вопросы по выбранному требованию:</p>
          <ul>
            {selected.blockers.map((question) => (
              <li key={question}>{question}</li>
            ))}
          </ul>
        </div>
      )}
      <label className="proposal-confirm">
        <input
          type="checkbox"
          required
          checked={draft.confirmed === proposalEvidenceKey(choices, draft)}
          disabled={!selected}
          onChange={(event) =>
            setDraft({
              ...draft,
              confirmed: event.target.checked ? proposalEvidenceKey(choices, draft) : null,
            })
          }
        />
        Использовать как основание для этого предложения
      </label>
    </>
  );
}

function optionName(item: ProposalChoices['requirements'][number], index: number) {
  const code = item.code || 'Требование №' + (index + 1);
  const title = displayTitle(item.title || item.text, 'Без названия', 70);
  return title === code || title.startsWith(code + ' · ') ? title : code + ' · ' + title;
}

function ProposalSelection({
  choices,
  requirementId,
  fixed,
  viewId,
  selectRequirement,
  selectView,
}: {
  choices: ProposalChoices;
  requirementId: string;
  fixed: boolean;
  viewId: string;
  selectRequirement: (id: string) => void;
  selectView: (id: string) => void;
}) {
  return (
    <>
      <label>
        Требование
        <select
          required
          disabled={fixed}
          value={requirementId}
          onChange={(event) => selectRequirement(event.target.value)}
        >
          <option value="">Выберите требование</option>
          {choices.requirements.map((requirement, index) => (
            <option key={requirement.id} value={requirement.id}>
              {optionName(requirement, index)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Логический вид
        <select required value={viewId} onChange={(event) => selectView(event.target.value)}>
          <option value="">Выберите вид</option>
          {choices.views.map((view) => (
            <option key={view.id} value={view.id}>
              {view.name}
            </option>
          ))}
        </select>
      </label>
      {choices.requirements.length === 0 && (
        <p>Нет требований принятого анализа для предложения.</p>
      )}
      {choices.views.length === 0 && <p>В этой редакции нет именованных логических видов.</p>}
    </>
  );
}
