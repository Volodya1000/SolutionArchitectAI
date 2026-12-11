"""Check and capture a saved sketch through the live, unmocked browser UI.

Requires Playwright Python and system Chromium. The selected sketch must already
exist; this command never starts model generation or changes the architecture.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Final
from uuid import UUID

from playwright.sync_api import APIResponse, Browser, Locator, Page, expect, sync_playwright

IDENTIFIER: Final[re.Pattern[str]] = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    r"|\b[0-9a-f]{40,64}\b",
    re.IGNORECASE,
)


def selected_card(page: Page, sketch_id: str) -> Locator:
    image: Locator = page.locator(f'img[src$="/{sketch_id}/files/svg"]')
    card: Locator = page.get_by_role("figure").filter(has=image)
    expect(card).to_have_count(1)
    expect(card).to_be_visible()
    expect(card.locator(".diagram-canvas img")).to_have_js_property("complete", True)
    expect(card.locator(".diagram-canvas img")).not_to_have_js_property("naturalWidth", 0)
    return card


def check_layout(page: Page) -> None:
    width: int = page.evaluate("document.documentElement.clientWidth")
    scroll_width: int = page.evaluate("document.documentElement.scrollWidth")
    if scroll_width > width + 1:
        raise AssertionError(f"Page overflow: {scroll_width}px content in {width}px viewport")
    visible_text: str = page.locator("body").inner_text()
    identifiers: list[str] = IDENTIFIER.findall(visible_text)
    if identifiers:
        raise AssertionError(f"Technical identifier exposed by default: {identifiers[0]}")


def align_card(card: Locator) -> None:
    card.evaluate("element => element.scrollIntoView({block: 'start', inline: 'nearest'})")


def capture_theme(
    browser: Browser, chat_url: str, sketch_id: str, output: Path, theme: str, width: int
) -> dict[str, object]:
    page: Page = browser.new_page(viewport={"width": width, "height": 1000 if width > 600 else 844})
    page.goto(chat_url, wait_until="networkidle")
    page.get_by_role("combobox", name="Тема", exact=True).select_option(theme)
    card: Locator = selected_card(page, sketch_id)
    check_layout(page)
    align_card(card)
    image: Locator = card.locator(".diagram-canvas img")
    image_width: float = image.evaluate("element => element.getBoundingClientRect().width")
    natural_width: int = image.evaluate("element => element.naturalWidth")
    svg_url: str = image.evaluate("element => element.src")
    svg_response: APIResponse = page.request.get(svg_url)
    if not svg_response.ok:
        raise AssertionError(f"Saved SVG read failed: HTTP {svg_response.status}")
    font_sizes: list[float] = [
        float(size) for size in re.findall(r'font-size="([0-9.]+)"', svg_response.text())
    ]
    minimum_font: float | None = min(font_sizes) if font_sizes else None
    if minimum_font and minimum_font * image_width / natural_width < 11:
        raise AssertionError("Sketch preview shrinks labels below 11px")
    preview: Locator = card.get_by_role("region", name=re.compile("^Прокрутка эскиза:"))
    preview.focus()
    preview.press("ArrowRight")
    if preview.evaluate("element => element.scrollWidth > element.clientWidth"):
        expect(preview).not_to_have_js_property("scrollLeft", 0)
    preview.evaluate("element => element.scrollTo({left: 0, behavior: 'instant'})")
    card_label: str | None = card.get_attribute("aria-label")
    page.screenshot(path=str(output / f"sketch-{width}-{theme}.png"))
    card.get_by_role("button", name="Рассмотреть схему", exact=True).click()
    dialog: Locator = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    canvas: Locator = dialog.get_by_role("region", name="Прокрутка увеличенной схемы")
    canvas.focus()
    canvas.press("+")
    expect(dialog.get_by_label("Текущий масштаб")).to_have_text("125%")
    canvas.press("0")
    expect(dialog.get_by_label("Текущий масштаб")).to_have_text("100%")
    check_layout(page)
    if width > 600 and theme == "light":
        page.screenshot(path=str(output / "sketch-expanded-1440-light.png"))
    dialog.get_by_role("button", name="Закрыть схему", exact=True).click()
    page.reload(wait_until="networkidle")
    reopened: Locator = selected_card(page, sketch_id)
    expect(reopened).to_have_attribute("aria-label", card_label or "")
    check_layout(page)
    page.close()
    return {
        "viewport_width": width,
        "theme": theme,
        "card": card_label,
        "image_width": round(image_width, 2),
        "natural_image_width": natural_width,
        "compact_scale": round(image_width / natural_width, 3),
        "svg_minimum_font_px": minimum_font,
        "compact_minimum_font_px": (
            round(minimum_font * image_width / natural_width, 2) if minimum_font else None
        ),
        "reload": "same saved sketch",
        "keyboard_zoom": "125%, reset to 100%",
        "page_overflow": False,
        "visible_technical_identifiers": False,
    }


def capture_comparison(browser: Browser, chat_url: str, sketch_id: str, output: Path) -> None:
    page: Page = browser.new_page(viewport={"width": 1440, "height": 1000})
    page.goto(chat_url, wait_until="networkidle")
    page.get_by_role("combobox", name="Тема", exact=True).select_option("light")
    card: Locator = selected_card(page, sketch_id)
    compare_label: str = "Сравнить с исходным эскизом"  # noqa: RUF001 — exact UI label.
    card.get_by_role("button", name=compare_label, exact=True).click()
    comparison: Locator = card.get_by_role("region", name="Сравнение эскизов", exact=True)
    expect(comparison.get_by_role("img")).to_have_count(2)
    for image in comparison.get_by_role("img").all():
        expect(image).to_have_js_property("complete", True)
        expect(image).not_to_have_js_property("naturalWidth", 0)
    comparison.get_by_role("button", name="Наложение", exact=True).click()
    slider: Locator = comparison.get_by_role("slider", name="Граница между изображениями")
    slider.focus()
    slider.press("ArrowRight")
    expect(slider).to_have_attribute("aria-valuetext", "До 51%, после 49%")
    comparison.get_by_role("combobox", name="Масштаб сравнения").select_option("200")
    comparison.get_by_role("region", name="Сравниваемые изображения").focus()
    comparison.get_by_role("region", name="Сравниваемые изображения").press("ArrowRight")
    comparison.get_by_role("combobox", name="Масштаб сравнения").select_option("100")
    comparison.locator("..").evaluate("element => element.scrollIntoView({block: 'start'})")
    check_layout(page)
    page.screenshot(path=str(output / "sketch-comparison-1440-light.png"))
    page.set_viewport_size({"width": 390, "height": 844})
    check_layout(page)
    comparison.locator("..").evaluate("element => element.scrollIntoView({block: 'start'})")
    page.screenshot(path=str(output / "sketch-comparison-390-light.png"))
    page.close()


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chat-url", required=True)
    parser.add_argument("--sketch-id", required=True, type=UUID)
    parser.add_argument(
        "--output-dir", type=Path, default=Path("docs/technical/evidence/chat-sketches")
    )
    parser.add_argument("--compare", action="store_true", help="Selected sketch has a parent")
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args: argparse.Namespace = parser.parse_args()
    if not args.chromium:
        parser.error("System Chromium was not found; supply --chromium")
    output: Path = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []
    with sync_playwright() as playwright:
        browser: Browser = playwright.chromium.launch(
            executable_path=args.chromium, args=["--no-sandbox"]
        )
        for theme, width in [("light", 1440), ("dark", 1440), ("light", 390)]:
            results.append(
                capture_theme(browser, args.chat_url, str(args.sketch_id), output, theme, width)
            )
        if args.compare:
            capture_comparison(browser, args.chat_url, str(args.sketch_id), output)
        browser.close()
    result_file: Path = output / "browser-checks.json"
    result_file.write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
