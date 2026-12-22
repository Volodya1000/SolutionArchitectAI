import { expect, type Locator, type Page } from '@playwright/test';

export async function checkDiagramHelpReturn(page: Page, scope: Locator) {
  const canvas = scope.getByRole('region', { name: 'Прокрутка увеличенной схемы' });
  const image = canvas.getByRole('img');
  const scale = scope.getByRole('combobox', { name: 'Масштаб схемы' });
  await scale.selectOption('150');
  const width = await image.evaluate((element: HTMLImageElement) => element.naturalWidth * 1.5);
  await expect(image).toHaveCSS('width', `${width}px`);
  await canvas.evaluate((element) => element.scrollTo({ left: 85, top: 120, behavior: 'instant' }));
  const position = await canvas.evaluate((element) => ({
    x: element.scrollLeft,
    y: element.scrollTop,
  }));
  const src = await image.getAttribute('src');
  const address = page.url();
  const trigger = scope.getByRole('button', { name: 'Как читать схему', exact: true });
  for (const close of ['button', 'Escape']) {
    await trigger.focus();
    await page.keyboard.press('Enter');
    const help = page.getByRole('dialog', { name: 'Как читать схему', exact: true });
    await expect(help).toBeVisible();
    await expect(help).toContainText('Обозначения ArchiMate');
    await expect(help).toContainText('Пунктир показывает поток или доступ к данным');
    await expect(help).toContainText('сплошная стрелка — вызов');
    await expect(help.getByRole('button')).toHaveCount(1);
    if (close === 'button') await help.getByRole('button', { name: 'Вернуться к схеме' }).click();
    else await page.keyboard.press('Escape');
    await expect(help).toBeHidden();
    await expect(trigger).toBeFocused();
    await expect(scale).toHaveValue('150');
    await expect(page).toHaveURL(address);
    await expect(image).toHaveAttribute('src', String(src));
    expect(
      await canvas.evaluate((element) => ({ x: element.scrollLeft, y: element.scrollTop })),
    ).toEqual(position);
  }
}
