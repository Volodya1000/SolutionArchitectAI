"""Render the independently reviewed 16 criteria and all atomic conditions without model calls."""

import json
from pathlib import Path


def main() -> None:
    root: Path = Path(__file__).resolve().parent
    baseline: dict[str, object] = json.loads((root / "results/independent-baseline-review.json").read_text(encoding="utf-8"))
    current: dict[str, object] = json.loads((root / "review/semantic-review-primary8-ABC.json").read_text(encoding="utf-8"))
    previous: dict[str, dict[str, object]] = {item["id"]: item for item in baseline["criteria"]}
    statuses: dict[str, str] = {"full": "выполнено", "partial": "частично выполнено", "missing": "не выполнено"}
    lines: list[str] = ["# Сверка 16 составных пунктов", "", "Основное сравнение: baseline main после #79 → первая итоговая серия primary8.", "Независимый повтор оценивается отдельно. 92 атомарных условия закреплены до изменений.", "Наличие цитаты не подменяет наличие условия в реестре. Полный пункт требует всех условий.", "", "| Пункт | До | После |", "| --- | --- | --- |"]
    joined: list[dict[str, object]] = []
    for item in current["criteria"]:
        old: dict[str, object] = previous[item["id"]]
        lines.append(f"| {item['id']} | {statuses[old['verdict']]} | {statuses[item['verdict']]} |")
        joined.append({"id": item["id"], "title": item["title"], "before": old, "after": item})
    for item in joined:
        lines.extend(["", f"## {item['id']}: {item['title']}", ""])
        for phase, label in (("before", "До"), ("after", "После")):
            criterion: dict[str, object] = item[phase]
            identifiers: list[str] = sorted({identifier for condition in criterion["conditions"] for identifier in condition.get("requirement_ids", [])})
            lines.extend([f"### {label}: {statuses[criterion['verdict']]}", "", "ID требований: " + (", ".join(f"`{identifier}`" for identifier in identifiers) or "нет"), "", "| Условие | Ожидаемое содержание | Результат |", "| --- | --- | --- |"])
            quotes: dict[tuple[str, str, str], dict[str, object]] = {}
            for condition in criterion["conditions"]:
                expected: str = condition["expected"].replace("|", "\\|").replace("\n", "<br>")
                lines.append(f"| {condition['id']} | {expected} | {condition['status']} |")
                evidence: list[dict[str, object]] = condition.get("source_evidence", condition.get("expected_source_evidence", []))
                for source in evidence:
                    quotes[(source["version_id"], source["fragment_id"], source["quote"])] = source
            lines.extend(["", "Точные исходные цитаты; связанные saved pins и отдельные оценки достаточности сохранены в JSON:", ""])
            for source in quotes.values():
                lines.extend([f"`{source['version_id']}` / `{source['fragment_id']}` / `{source['locator'].get('path') or source['locator']}`", "", "```text", source["quote"], "```", ""])
    lines.extend(["Статусы атомов: preserved — сохранено; partial — частично; missing — отсутствует.", "Все оценки, UUID вопросов, actual saved sources и пояснения каждой потери: [JSON](results/criteria-comparison.json).", ""])
    (root / "criteria-comparison.md").write_text("\n".join(lines), encoding="utf-8")
    (root / "results/criteria-comparison.json").write_text(json.dumps({"baseline": baseline["baseline_version"], "current": current["application_version"], "criteria": joined}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
