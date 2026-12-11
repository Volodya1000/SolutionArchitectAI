'use strict';

function compareImages(value) {
  const [kind, index] = value.split('|');
  const view = Number(index);
  const sketch = kind === 'sketch';
  const base = 'assets/' + (sketch ? 'sketch-' : '') + assetStem(view);
  const oldPath = base + (sketch ? '-1.svg' : '.svg');
  const newPath = base + (sketch ? '-2.svg' : '.svg');
  const prefix = sketch ? 'Эскиз' : 'Редакция';
  const caption = sketch
    ? 'Во втором эскизе появилось условие R-02: продажи обрабатываются после загрузки полного справочника.'
    : 'В согласованных редакциях 1 и 2 изображение совпадает. Время загрузки и кодировка CSV изменились в свойствах модели.';
  const sideBySide = !matchMedia('(max-width: 680px)').matches;
  const oldLabel = prefix + ' 1 · до';
  const newLabel = prefix + ' 2 · после';
  const image = (src, label) =>
    `<img src="${src}" alt="${label}: ${viewName(view)}" draggable="false">`;
  const ratio = sketch ? '520 / 223' : view === 0 ? '1582 / 568' : '1237 / 979';
  showDialog(
    'Сравнение · ' + viewName(view),
    `<section class="image-compare" style="--image-ratio:${ratio};--cut:50%" data-layout="${sideBySide ? 'pair' : 'wipe'}">
    <p>${caption}</p><div class="compare-controls"><div class="tabs" role="group" aria-label="Способ сравнения">
    <button type="button" aria-pressed="${sideBySide}" data-image-layout="pair">Рядом</button><button type="button" aria-pressed="${!sideBySide}" data-image-layout="wipe">Наложение</button></div>
    <label>Масштаб <select data-compare-zoom><option value="100">Вписать</option><option>150</option><option>200</option><option>300</option><option>400</option></select></label></div>
    <div class="compare-legend"><span>${oldLabel}</span><span>${newLabel}</span></div>
    <div class="compare-scroll" tabindex="0" aria-label="Сравниваемые изображения"><div class="compare-sheet">
    <div class="image-pair"><div>${image(oldPath, oldLabel)}</div><div>${image(newPath, newLabel)}</div></div>
    <div class="image-wipe">${image(newPath, newLabel)}<div class="wipe-old">${image(oldPath, oldLabel)}</div><span class="wipe-divider" aria-hidden="true"><b>‹ ›</b></span>
    <input type="range" min="0" max="100" value="50" aria-label="Граница между изображениями" aria-valuetext="До 50%, после 50%" data-wipe></div></div></div>
    <p class="wipe-help desc">Слева от линии — ${prefix.toLowerCase()} 1, справа — ${prefix.toLowerCase()} 2. Перетаскивайте линию или используйте клавиши со стрелками.</p>
    ${!sketch ? btn('Сравнить эскизы загрузки', 'imagecompare', 'sketch|' + view, 'link') : ''}
    </section>`,
    true,
  );
}
document.addEventListener('click', (event) => {
  const button = event.target.closest('[data-image-layout]');
  if (!button) return;
  const compare = button.closest('.image-compare');
  compare.dataset.layout = button.dataset.imageLayout;
  compare
    .querySelectorAll('[data-image-layout]')
    .forEach((item) => item.setAttribute('aria-pressed', String(item === button)));
});
document.addEventListener('input', (event) => {
  if (!event.target.matches('[data-wipe]')) return;
  const range = event.target;
  range.closest('.image-compare').style.setProperty('--cut', range.value + '%');
  range.setAttribute(
    'aria-valuetext',
    'До ' + range.value + '%, после ' + (100 - Number(range.value)) + '%',
  );
});
document.addEventListener('change', (event) => {
  if (event.target.matches('[data-compare-zoom]')) {
    event.target
      .closest('.image-compare')
      .style.setProperty('--sheet-width', event.target.value + '%');
  }
});
