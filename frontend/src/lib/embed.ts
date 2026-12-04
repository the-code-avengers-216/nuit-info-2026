// Integration with the host site (Open Space museum). DocAgent can run standalone or inside an <iframe>
// opened from the ch2 "Doc Agent" tile. The host listens for these messages (see docs/INTEGRATION.md).

/** True when DocAgent is displayed inside another page (iframe). */
export const isFramed: boolean = (() => {
  try { return window.self !== window.top } catch { return true }
})()

const params = new URLSearchParams(window.location.search)

/** Compact layout: framed, or forced with ?embed=1 for testing. */
export const isEmbedded: boolean = isFramed || params.has('embed')

/** Applies ?theme=dark|light (the host passes its own theme); otherwise the system preference is used. */
export function applyThemeFromUrl() {
  const theme = params.get('theme')
  if (theme === 'dark' || theme === 'light') document.documentElement.dataset.theme = theme
}

/** Asks the host page to close DocAgent and return the visitor where they left. Only meaningful when framed. */
export function closeEmbed() {
  window.parent.postMessage({ type: 'docagent:close' }, '*')
}
