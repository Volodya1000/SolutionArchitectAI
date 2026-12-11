import { useSearchParams } from 'react-router';
import type { ParsedDocument } from '../../../shared/api/resources/documents';
import { markdownCells as cells } from '../../../shared/ui/content/display-text';
import { TaskLink } from '../../../shared/ui/navigation/task-link';

export function SourceTables({ parsed }: { parsed: ParsedDocument }) {
  const tables = parsed.structure?.tables ?? [];
  return (
    <>
      {tables.map((table) => {
        const rows = parsed.fragments.filter(
          (fragment) =>
            fragment.locator.kind === 'lines' &&
            fragment.locator.start > table.delimiter_line &&
            fragment.locator.start <= table.end_line,
        );
        return (
          <div className="table-scroll source-table" key={table.header_line}>
            <table className="workspace-table">
              <caption>
                Табличный фрагмент · {table.header_line}–{table.end_line}
              </caption>
              <thead>
                <tr>
                  {cells(table.header_text ?? '').map((cell, column) => (
                    <th key={`${column}:${cell}`}>{cell}</th>
                  ))}
                  <th>Источник</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.fragment_id}>
                    {cells(row.text).map((cell, column) => (
                      <td key={`${column}:${cell}`}>{cell}</td>
                    ))}
                    <td>
                      <SourceLink
                        versionId={parsed.version_id}
                        fragmentId={row.fragment_id}
                        label={`Строка ${row.locator.start}`}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
      <DocxTables parsed={parsed} />
    </>
  );
}

function collectDocxTables(parsed: ParsedDocument) {
  const tables = new Map<string, Map<number, Map<number, { text: string; fragment: string }>>>();
  for (const fragment of parsed.fragments) {
    if (fragment.locator.kind !== 'table_cell') continue;
    const match = /^(.*)\/row\/(\d+)\/cell\/(\d+)\/block\/\d+$/u.exec(fragment.locator.path ?? '');
    if (!match) continue;
    const [, path = '', row = '', cell = ''] = match;
    const rows = mapEntry(
      tables,
      path,
      () => new Map<number, Map<number, { text: string; fragment: string }>>(),
    );
    const columns = mapEntry(
      rows,
      Number(row),
      () => new Map<number, { text: string; fragment: string }>(),
    );
    appendCell(columns, Number(cell), fragment.text, fragment.fragment_id);
    rows.set(Number(row), columns);
    tables.set(path, rows);
  }
  return tables;
}

function DocxTables({ parsed }: { parsed: ParsedDocument }) {
  return [...collectDocxTables(parsed)].map(([path, rows]) => (
    <div className="table-scroll source-table" key={path}>
      <table className="workspace-table">
        <caption>Табличный фрагмент · {path}</caption>
        <tbody>
          {[...rows].map(([row, columns]) => (
            <tr key={row}>
              {[...columns].map(([column, cell]) => (
                <td key={column}>
                  <span className="source-cell-text">{cell.text}</span>
                  <br />
                  <SourceLink
                    versionId={parsed.version_id}
                    fragmentId={cell.fragment}
                    label={`Ячейка ${row}:${column}`}
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ));
}

function mapEntry<K, V>(map: Map<K, V>, key: K, create: () => V): V {
  const value = map.get(key);
  if (value !== undefined) return value;
  const next = create();
  map.set(key, next);
  return next;
}

function appendCell(
  columns: Map<number, { text: string; fragment: string }>,
  column: number,
  text: string,
  fragment: string,
) {
  const previous = columns.get(column);
  columns.set(column, {
    text: previous ? `${previous.text}\n${text}` : text,
    fragment: previous?.fragment ?? fragment,
  });
}

function SourceLink({
  versionId,
  fragmentId,
  label,
}: {
  versionId: string;
  fragmentId: string;
  label: string;
}) {
  const [search] = useSearchParams();
  const address = new URLSearchParams(search);
  address.set('version', versionId);
  address.set('fragment', fragmentId);
  return (
    <TaskLink className="text-link" to={`/documents?${address.toString()}`}>
      {label}
    </TaskLink>
  );
}
