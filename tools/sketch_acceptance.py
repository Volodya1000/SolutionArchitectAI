"""Opt-in acceptance through the real document, analysis and editable sketch APIs."""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Final
from urllib.parse import SplitResult, urlsplit
from uuid import UUID, uuid5

import httpx
from pydantic import JsonValue, TypeAdapter

from tools.sketch_acceptance_source import prepare_input

JSON: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)
ANALYSIS_SCOPE: Final[str] = (
    "Проанализируй все исходные требования, ограничения, обязательные правила и факты "
    "корпоративного каталога из частей I и II приложенного PDF. Сохраняй проверяемые цитаты "
    "и разделяй существующие корпоративные возможности и требования к новой системе. "
    "Не добавляй требований и архитектурных решений, которых нет в исходных сведениях."
)
INSTRUCTIONS: Final[dict[str, str]] = {
    "data_flow": (
        "Построй читаемый эскиз потоков данных для системы отчётности по закреплённым "
        "исходным сведениям. Покажи направление передачи данных, основные преобразования, "
        "хранилища, условия и обработку отказов. Используй только подтверждённые сведения; "
        "явно обозначь предположения и пробелы."
    ),
    "intersystem": (
        "Построй читаемый эскиз межсистемных взаимодействий системы отчётности по "
        "закреплённым исходным сведениям. Покажи инициатора обращения, интерфейс, протокол "
        "и порт, условия доступа и передачи. Используй только подтверждённые сведения; "
        "явно обозначь предположения и пробелы."
    ),
}
REVISION: Final[str] = (
    "Уточни условия запуска обработки продаж: явно покажи готовность полного справочника "
    "до начала обработки, ежедневное обновление и поведение при неизвестном подразделении, "
    "включая исправление справочника и возобновление обработки первой ещё не обработанной продажи. "
    "Сохрани остальные подтверждённые потоки и их направления."
)


def read_object(path: Path) -> dict[str, JsonValue]:
    return as_object(JSON.validate_json(path.read_text(encoding="utf-8")))


def as_object(value: JsonValue) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise ValueError("Expected an API object")
    return value


def string_field(value: dict[str, JsonValue], key: str) -> str:
    field: JsonValue = value[key]
    if not isinstance(field, str):
        raise ValueError(f"Expected string field: {key}")
    return field


def save_json(path: Path, value: JsonValue) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def local_api(value: str) -> str:
    parsed: SplitResult = urlsplit(value)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise argparse.ArgumentTypeError("Use an isolated loopback application API origin")
    if (
        parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise argparse.ArgumentTypeError("Use an isolated loopback application API origin")
    return value.rstrip("/")


class Acceptance:
    def __init__(self, client: httpx.AsyncClient, output: Path, task_id: UUID) -> None:
        self.client: httpx.AsyncClient = client
        self.output: Path = output
        self.task: str = f"/api/tasks/{task_id}"
        manifest: dict[str, JsonValue] = read_object(output / "input-manifest.json")
        self.namespace: UUID = UUID(string_field(manifest, "acceptance_id"))

    def operation(self, action: str) -> str:
        return str(uuid5(self.namespace, action))

    async def request(
        self, name: str, method: str, path: str, body: JsonValue = None
    ) -> dict[str, JsonValue]:
        started: float = monotonic()
        save_json(
            self.output / f"{name}.request.json", {"method": method, "path": path, "json": body}
        )
        response: httpx.Response = await self.client.request(method, path, json=body)
        save_json(
            self.output / f"{name}.http.json",
            {"status": response.status_code, "elapsed_seconds": monotonic() - started},
        )
        (self.output / f"{name}.json").write_bytes(response.content)
        response.raise_for_status()
        return as_object(JSON.validate_json(response.content))

    async def analyze(self, deadline: float, upload_record: Path | None, scope: str) -> None:
        existing: httpx.Response = await self.client.get(self.task + "/architecture-draft")
        if existing.status_code != 404:
            existing.raise_for_status()
            raise ValueError("Acceptance requires an empty task draft; it never replaces a model")
        source: bytes = (self.output / "input-parts-i-ii.pdf").read_bytes()
        manifest: dict[str, JsonValue] = read_object(self.output / "input-manifest.json")
        if sha256(source).hexdigest() != string_field(manifest, "input_pdf_sha256"):
            raise ValueError("The isolated PDF has changed since preparation")
        await self.request("model", "GET", "/api/model")
        version: dict[str, JsonValue] = await self.upload(source, upload_record)
        version_id: str = string_field(version, "version_id")
        await self.request(
            "parsed-input", "GET", self.task + f"/document-versions/{version_id}/parsed"
        )
        run: dict[str, JsonValue] = await self.request(
            "analysis-start",
            "POST",
            self.task + "/extractions",
            {
                "operation_id": self.operation("analysis"),
                "version_ids": [version_id],
                "answer_history_mode": "new",
                "analysis_scope": scope,
            },
        )
        await self.finish_analysis(string_field(run, "id"), deadline)

    async def upload(self, source: bytes, upload_record: Path | None) -> dict[str, JsonValue]:
        if upload_record is not None:
            recorded: dict[str, JsonValue] = read_object(upload_record)
            version: dict[str, JsonValue] = await self.request(
                "upload",
                "GET",
                self.task + "/document-versions/" + string_field(recorded, "version_id"),
            )
        else:
            response: httpx.Response = await self.client.post(
                self.task + "/documents",
                params={
                    "operation_id": self.operation("upload"),
                    "filename": "input-parts-i-ii.pdf",
                },
                content=source,
                headers={"Content-Type": "application/pdf"},
            )
            (self.output / "upload.json").write_bytes(response.content)
            response.raise_for_status()
            version = as_object(JSON.validate_json(response.content))
        if string_field(version, "sha256") != sha256(source).hexdigest():
            raise ValueError("Uploaded document does not match the isolated input PDF")
        return version

    async def finish_analysis(self, run_id: str, deadline: float) -> None:
        async with asyncio.timeout(deadline):
            while True:
                run: dict[str, JsonValue] = await self.request(
                    "analysis", "GET", self.task + f"/extractions/{run_id}"
                )
                status: str = string_field(run, "status")
                if status == "completed":
                    break
                if status not in ("queued", "running", "cancelling"):
                    raise RuntimeError(f"Real analysis stopped: {status}; review saved evidence")
                await asyncio.sleep(1)
        clarification: dict[str, JsonValue] = await self.request(
            "clarification", "GET", self.task + f"/extractions/{run_id}/clarifications"
        )
        await self.request(
            "draft",
            "POST",
            self.task + "/architecture-draft/import-analysis",
            {
                "operation_id": self.operation("import-analysis"),
                "expected_version": 0,
                "run_id": run_id,
                "expected_cycle": clarification["cycle"],
                "expected_resume_version": clarification["resume_version"],
            },
        )
        await self.request(
            "chat", "POST", self.task + "/chats", {"title": "Проверка эскизов: PDF, части I и II"}
        )

    async def generate(self, name: str, kind: str, instruction: str, parent: str | None) -> None:
        draft: dict[str, JsonValue] = read_object(self.output / "draft.json")
        chat: dict[str, JsonValue] = read_object(self.output / "chat.json")
        chat_id: str = string_field(chat, "id")
        source: dict[str, JsonValue] = {
            "kind": "draft",
            "version": draft["version"],
            "digest": sha256(string_field(draft, "canonical_json").encode()).hexdigest(),
        }
        sketch: dict[str, JsonValue] = await self.request(
            name,
            "POST",
            self.task + f"/chats/{chat_id}/sketches",
            {
                "operation_id": self.operation(name),
                "source": source,
                "kind": kind,
                "instruction": instruction,
                "parent_sketch_id": parent,
            },
        )
        sketch_id: str = string_field(sketch, "id")
        extension: str
        for extension in ("puml", "svg"):
            response: httpx.Response = await self.client.get(
                self.task + f"/sketches/{sketch_id}/files/{extension}"
            )
            response.raise_for_status()
            (self.output / f"{name}.{extension}").write_bytes(response.content)


async def execute(args: argparse.Namespace) -> None:
    output: Path = args.output_dir
    if args.action == "prepare":
        prepare_input(args.pdf, output)
        return
    async with httpx.AsyncClient(
        base_url=args.api, timeout=args.timeout, trust_env=False
    ) as client:
        acceptance: Acceptance = Acceptance(client, output, args.task_id)
        if args.action == "analyze":
            await acceptance.analyze(args.timeout, args.upload_record, args.analysis_scope)
        elif args.action == "resume-analysis":
            await acceptance.finish_analysis(args.run_id, args.timeout)
        else:
            parent: str | None = None
            instruction: str = INSTRUCTIONS[args.kind]
            name: str = args.kind
            if args.revise:
                parent = string_field(read_object(output / f"{args.kind}.json"), "id")
                instruction, name = REVISION, args.kind + "-revised"
            await acceptance.generate(name, args.kind, instruction, parent)
    save_json(
        output / "last-action.json",
        {"action": args.action, "finished_at": datetime.now(UTC).isoformat()},
    )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "analyze", "resume-analysis", "generate"))
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--pdf", type=Path, default=Path("docs/pdf/example.pdf"))
    parser.add_argument("--api", type=local_api, default="http://127.0.0.1:8000")
    parser.add_argument(
        "--task-id", type=UUID, default=UUID("10000000-0000-4000-8000-000000000002")
    )
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--run-id")
    parser.add_argument("--upload-record", type=Path)
    parser.add_argument("--analysis-scope", default=ANALYSIS_SCOPE)
    parser.add_argument("--kind", choices=tuple(INSTRUCTIONS), default="data_flow")
    parser.add_argument("--revise", action="store_true")
    args: argparse.Namespace = parser.parse_args()
    if args.action == "resume-analysis" and args.run_id is None:
        parser.error("resume-analysis requires --run-id")
    asyncio.run(execute(args))


if __name__ == "__main__":
    main()
