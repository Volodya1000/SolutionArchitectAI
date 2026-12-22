from collections.abc import Iterable
from html import escape
from typing import Final
from uuid import UUID

from solution_architect_ai.application.internal.architecture.export.snapshot import (
    STATUS,
    TITLES,
    ExportSnapshot,
)
from solution_architect_ai.application.models.inbound.data_models import ModelData
from solution_architect_ai.application.models.inbound.diagram_models import GitDiagramSource
from solution_architect_ai.application.models.inbound.export_models import ExportFile
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.models.outbound.diagram_models import GeneratedDiagram

_STYLE: Final[str] = """
*{box-sizing:border-box}
body{margin:0;background:#f3f6fa;color:#172943;font:17px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1480px;margin:auto;padding:28px 4vw 60px}
nav,section,article,details{background:white;border:1px solid #d6e0ea;border-radius:12px;padding:18px 24px;margin:14px 0}
nav{display:flex;flex-wrap:wrap;gap:10px 22px;align-items:center}
nav span{margin-left:auto}
h1,h2,h3,p{margin:6px 0 12px}
h1{font-size:2em;line-height:1.2}
h2{font-size:1.3em;margin-top:22px}
h3{font-size:1.1em}
a{color:#095ba8;text-underline-offset:3px}
a:hover{color:#073968}
small,code,footer{color:#48607a;font-size:14px}
code{display:block;font-size:12px;margin-top:4px}
details.identity{padding:0;margin:4px 0;background:transparent;border:0;color:#48607a;font-size:13px}
summary{cursor:pointer;font-weight:600}
b,.eyebrow{color:#08625f}
.eyebrow{font-size:14px;font-weight:700;letter-spacing:.06em}
.warn{color:#843e0d;background:#fff2d8;padding:4px 12px;border-radius:6px;font-weight:600}
.risks{border-left:5px solid #ca681f}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:12px}
.grid article{margin:0}
.grid a{display:inline-block;margin-right:12px}
.scroll{overflow-x:auto;border-radius:10px;border:1px solid #d6e0ea}
table{width:100%;border-collapse:collapse;background:white;font-size:16px}
th,td{padding:14px 16px;vertical-align:top;text-align:left;min-width:138px;border-bottom:1px solid #dce5ed}
th{background:#173855;color:white}
tr:nth-child(even){background:#f9fbfd}
:target{outline:3px solid #e59237;outline-offset:-3px;background:#fffaeb;scroll-margin:16px}
img{display:block;max-width:100%;margin:24px auto;min-width:min(760px,100%)}
@media print{nav{display:none}main{padding:0}.scroll{overflow:visible}td,th{min-width:0;font-size:10px;padding:4px}}
"""


def text(value: object) -> str:
    return escape(str(value)) if value is not None and value != "" else "—"


def link(path: str, label: str) -> str:
    return f'<a href="{escape(path)}">{text(label)}</a>'


def anchor(file: ExportFile, key: UUID, label: str) -> str:
    return link(f"{file}#{key}", label)


def identifier(key: UUID, revision: int | None = None) -> str:
    version: str = f"v{revision} · " if revision else ""
    return f'<details class="identity"><summary>{version}ID</summary><code>{key}</code></details>'


def row(key: UUID, *cells: str, endpoints: tuple[UUID, UUID] | None = None) -> str:
    attrs: str = (
        f' data-relation-id="{key}" data-source-id="{endpoints[0]}" data-target-id="{endpoints[1]}"'
        if endpoints
        else ""
    )
    return f'<tr id="{key}"{attrs}>' + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"


def table(
    headers: tuple[str, ...], rows: Iterable[str], *, empty: str = "Нет записей в этой редакции."
) -> str:
    content: str = "".join(rows)
    if not content:
        return f"<p>{text(empty)}</p>"
    heading: str = "".join(f'<th scope="col">{title}</th>' for title in headers)
    return (
        f'<div class="scroll"><table><thead><tr>{heading}</tr></thead>'
        f"<tbody>{content}</tbody></table></div>"
    )


def page(
    snapshot: ExportSnapshot | ModelData | ModelInteractions, file: ExportFile | None, body: str
) -> bytes:
    title: str = TITLES[file] if file else "Архитектурный черновик"
    name: str = snapshot.model.name if isinstance(snapshot, ExportSnapshot) else "Архитектура"
    if name == "Accepted analysis":
        name = "Требования"
    draft: str = (
        snapshot.identity.revision_label.split(" · ", maxsplit=1)[0]
        if isinstance(snapshot, ExportSnapshot)
        else snapshot.revision_label.split(" · ", maxsplit=1)[0]
    )
    task: UUID = snapshot.pin.task_id if isinstance(snapshot, ExportSnapshot) else snapshot.task_id
    model_digest: str = (
        snapshot.pin.draft.digest if isinstance(snapshot, ExportSnapshot) else snapshot.model_digest
    )
    status: str = (
        "Git-редакция"
        if not isinstance(snapshot, ExportSnapshot)
        and isinstance(snapshot.source, GitDiagramSource)
        else STATUS
    )
    navigation: str = "".join(link(f, f.stem) for f in TITLES)
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' file:; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · {text(name)}</title><style>{_STYLE}</style>
<main><div class="eyebrow">{text(name)} · {text(draft)}</div>
<h1>{title}</h1>
<nav>{link("index.html", "Оглавление")} {navigation}<span class="warn">{status}</span></nav>
{body}
<footer>{link("index.html", "Оглавление")} · Переходы между файлами доступны в полном комплекте.
<details><summary>Редакция и контрольная сумма</summary><p>Задача {task} · SHA-256 модели {model_digest}</p><p>{text(snapshot.identity.revision_label if isinstance(snapshot, ExportSnapshot) else snapshot.revision_label)}</p></details></footer></main></html>""".encode()


def index_page(snapshot: ExportSnapshot, diagrams: dict[ExportFile, GeneratedDiagram]) -> bytes:
    cards: list[str] = []
    figures: list[str] = []
    for file, title in TITLES.items():
        extra: str = ""
        if file in diagrams:
            diagram: GeneratedDiagram = diagrams[file]
            source: str = file.stem + ".puml"
            extra = link(source, "PlantUML") + " " + link("#" + file.stem, "Смотреть ↓")
            matrix: ExportFile = ExportFile.DATA if file == ExportFile.FLOWS else ExportFile.SYSTEMS
            labels: str = " · ".join(
                anchor(matrix, item.entity_id, item.name) for item in diagram.manifest.edges
            )
            figures.append(
                f'<section id="{file.stem}"><h2>{file.stem} · {title}</h2>'
                f"<p>{text(diagram.manifest.view_name)} · {link(file, 'SVG')} · {link(source, 'PlantUML')}</p>"
                f'<img src="{file}" alt="{title}"><p>{labels}</p>{link("#contents", "Состав ↑")}</section>'
            )
        cards.append(
            f"<article><b>{file.stem}</b><h3>{title}</h3>{link(file, file.suffix.upper())} {extra}</article>"
        )
    risks: str = "".join(f"<li>{text(item)}</li>" for item in snapshot.journal.risks)
    body: str = f"""<h2 id="contents">Состав комплекта · 7 артефактов</h2>
<div class="grid">{"".join(cards)}</div>
<section class="risks"><b>Открытых вопросов · {len(snapshot.preview().questions)} &nbsp; / &nbsp;
Открытых рисков · {len(snapshot.journal.risks)}</b><ul>{risks}</ul>
{link("A-07.html#checks", "Что проверено и что осталось открытым")}</section>
<h2>Как читать схемы</h2>
<p>ArchiMate VIEW-01 · PlantUML light-v1. Пунктир показывает потоки, точки — доступ к данным, сплошные стрелки — вызовы.
N — объект, E — связь. A-03 показывает движение данных от отправителя к получателю.
A-05 показывает вызов от инициатора к получателю. При чтении данные могут идти обратно.</p>
<p>Включены только выдержки и версии источников. {link("manifest.json", "Манифест и SHA-256 файлов")}</p>
{"".join(figures)}"""
    return page(snapshot, None, body)
