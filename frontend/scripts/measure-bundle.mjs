import { readdir, readFile, stat } from 'node:fs/promises';
import path from 'node:path';
import process from 'node:process';
import { gzipSync } from 'node:zlib';

const directory = path.resolve(process.argv[2] ?? 'dist');
async function filesAt(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nested = await Promise.all(
    entries.map((entry) => {
      const file = path.join(directory, entry.name);
      return entry.isDirectory() ? filesAt(file) : [file];
    }),
  );
  return nested.flat();
}
const files = await filesAt(directory);
const sizes = new Map(
  await Promise.all(
    files.map(async (file) => {
      const data = await readFile(file);
      return [file, { bytes: data.length, gzip: gzipSync(data).length }];
    }),
  ),
);
function sum(files) {
  return [...files].reduce(
    (result, file) => {
      const size = sizes.get(file);
      return { bytes: result.bytes + size.bytes, gzip: result.gzip + size.gzip };
    },
    { bytes: 0, gzip: 0 },
  );
}
async function staticDependencies(entries) {
  const visited = new Set();
  async function visit(file) {
    if (visited.has(file)) return;
    visited.add(file);
    const source = await readFile(file, 'utf8');
    // Vite emits static ESM edges as `from "./chunk.js"` or side-effect imports.
    // Dynamic import() edges are deliberately excluded from initial loading.
    const imports = [...source.matchAll(/(?:\bfrom\s*|\bimport\s*)(["'])(\.{1,2}\/[^"']+\.js)\1/g)];
    for (const match of imports) {
      const dependency = path.resolve(path.dirname(file), match[2]);
      if ((await stat(dependency)).isFile()) await visit(dependency);
    }
  }
  for (const entry of entries) await visit(entry);
  return visited;
}
const html = await readFile(path.join(directory, 'index.html'), 'utf8');
const initialEntries = [...html.matchAll(/(?:src|href)="([^"?]+\.js)"/g)].map((match) =>
  path.join(directory, match[1].replace(/^\//, '')),
);
const initial = await staticDependencies(initialEntries);
const chunks = files
  .filter((file) => file.endsWith('.js'))
  .sort((a, b) => sizes.get(b).bytes - sizes.get(a).bytes);
const routeName = process.argv[3] ?? 'overview';
const routeEntries = chunks.filter((file) => path.basename(file).startsWith(`${routeName}-`));
const route = await staticDependencies([...initial, ...routeEntries]);
const report = {
  initialJavaScript: sum(initial),
  [`coldRouteJavaScript:${routeName}`]: sum(route),
  allJavaScript: sum(chunks),
  entireBuild: sum(files),
  chunkCount: chunks.length,
  chunks: chunks.map((file) => ({
    file: path.relative(directory, file),
    ...sizes.get(file),
    initial: initial.has(file),
  })),
};
process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
