# Historical DOCX heading fixture

`legacy-localized.docx` contains a built-in Heading 1 paragraph whose display
name is localized to Russian, followed by a plain paragraph. Its OOXML outline
level is zero. `legacy-localized.parse.json` was created with the unmodified
parser from commit `e6684e6`, before the DOCX v2 implementation.

An independent review reproduced complete dataclass equality using the source
archived from that exact commit. The old parser preserves both text fragments
and leaves their section metadata empty. This is the expected historical result,
not the desired behavior for new documents.

- DOCX SHA-256: `c99a94a60911d371b6528a7299a7e18bc4889533ad397dbdd27b2107a6e5b939`
- JSON SHA-256: `ccecebb64a8814a808868ab9c73b608823d5b930367d444c8285cc6536acd0eb`
- Historical parse digest: `877247b77009bfd4c4c13dfc44f715237b00eeeb7d4db9f14574f02b32ec5b12`

New DOCX parses use `documents-docx-v2`, retaining the same text and positions
while enriching sections and assigning a distinct fragment identity. Reproducing
a saved parse selects its stored parser version, rechecks the original bytes and
requires the original digest. Saved parses are never automatically upgraded.
