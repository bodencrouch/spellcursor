// Both renderers read this package asset; the prototype has no private token copy.
window.LensAppearanceReady = fetch('wrap.json').then(response => {
  if (!response.ok) throw Error('Cannot load the shared wrap appearance');
  return response.json();
}).then(a => {
  const root = document.documentElement.style;
  for (const [key, value] of Object.entries(a)) {
    if (typeof value === 'string' || typeof value === 'number') root.setProperty('--wrap-' + key, String(value));
  }
  const style = document.createElement('style');
  style.textContent = `
  #tool { transition:left ${a.morphMs}ms cubic-bezier(${a.morphCurve.join(',')}),top ${a.morphMs}ms cubic-bezier(${a.morphCurve.join(',')}),width ${a.morphMs}ms cubic-bezier(${a.morphCurve.join(',')}),height ${a.morphMs}ms cubic-bezier(${a.morphCurve.join(',')}),border-radius ${a.morphMs}ms,background ${a.morphMs}ms,box-shadow ${a.morphMs}ms; width:${a.circleSize}px;height:${a.circleSize}px;border-color:${a.accent};background:${a.circleBackground}; }
  #tool.free-drag { transition:width ${a.morphMs}ms,height ${a.morphMs}ms,border-radius ${a.morphMs}ms,background ${a.morphMs}ms; }
  #tool.wrapped,.run-outline { border-radius:${a.wrapRadius}px; }
  #tool.provisional { border-color:${a.provisional}; }
  #tool.committed { border-color:${a.committed}; }
  .glyph i { background:${a.glyph}; }
  .handle { width:${a.edgeWidth}px;height:${a.edgeHeight}px;left:calc(50% - ${a.edgeWidth/2}px); }
  .handle:after { width:${a.barWidth}px;height:${a.barHeight}px; }
  .tools { background:${a.toolbarBackground};border-color:${a.toolbarBorder};border-radius:${a.toolbarRadius}px;gap:${a.toolbarGap}px;right:${a.toolbarInset}px;bottom:-${a.toolbarBottom}px; }
  .tools button { font-size:${a.buttonFontPx}px;line-height:${a.buttonLineHeight};padding:${a.buttonPaddingY}px ${a.buttonPaddingX}px; }
  .tools button:hover,.tools button[aria-pressed=true] { background:${a.buttonActive}; }
  .committed .tools { transition:opacity ${a.toolbarFadeMs}ms ${a.toolbarDelayMs}ms; }
  .catch { animation-duration:${a.catchMs}ms; }
  .closure { animation-duration:${a.closureMs}ms; }
  .focus-mode .message:not(.selected) { opacity:${a.readingOpacity}; }
  `;
  document.head.append(style);
  return a;
});
