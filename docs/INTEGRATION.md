# Integrating DocAgent into the Open Space

DocAgent is the **ch2 · Doc Agent** challenge of the Open Space museum. You can use it standalone, or open it from the ch2 tile without leaving the space.

## What DocAgent already provides

| Feature | How |
|---|---|
| Same visual charter | Stone/ink palette, Inter, 14 px radii, pill fields, challenge amber for its identity, no violet and no glow (tokens in `frontend/src/styles.css`). |
| Light / dark | Follows the system preference like the Open Space prototype, or is forced with `?theme=dark` / `?theme=light`. |
| Compact layout when embedded | Inside an `<iframe>` (or with `?embed=1`), the sidebar starts collapsed to an icon rail. |
| Return to the space | Inside an `<iframe>`, the header shows **Retour à l’Open Space**. It sends `{ type: "docagent:close" }` to the parent page with `postMessage`. |

The parameters go **before** the `#`, because the app uses hash routing: `https://docagent.example.org/?theme=dark#/`.

## 1. Allow the museum to embed DocAgent (server)

By default the server only allows same-origin framing (`X-Frame-Options: SAMEORIGIN`). Add the museum's origin to `backend/.env`, or to the hosting platform's variables:

```ini
FRAME_ANCESTORS=https://open-space.example.org
```

The server then sends `Content-Security-Policy: frame-ancestors 'self' https://open-space.example.org` instead. List several origins separated by commas.

If the museum page also calls the API directly, add the same origin to `CORS_ORIGINS`. The iframe alone does not need it, because DocAgent calls its own origin.

## 2. Open DocAgent from the ch2 tile (Open Space prototype)

In `Open Space.html`, the `ch2` branch of `render()` currently shows a placeholder. Replace it with a button that opens DocAgent above the scene. The visitor's position is unchanged, so closing the overlay returns them exactly where they were.

```js
const DOCAGENT_URL = 'https://docagent.example.org/'; // your deployed DocAgent

function openDocAgent() {
  const dark = matchMedia('(prefers-color-scheme: dark)').matches;
  const theme = document.documentElement.dataset.theme || (dark ? 'dark' : 'light');
  const layer = document.createElement('div');
  layer.id = 'docagent';
  layer.style.cssText = 'position:fixed;inset:0;z-index:50;background:var(--bg)';
  layer.innerHTML = `<iframe src="${DOCAGENT_URL}?theme=${theme}#/" title="Doc Agent"
    style="border:0;width:100%;height:100%" allow="clipboard-write"></iframe>`;
  document.body.appendChild(layer);
}

addEventListener('message', (e) => {
  if (e.origin !== new URL(DOCAGENT_URL).origin) return;   // only trust DocAgent
  if (e.data && e.data.type === 'docagent:close') document.getElementById('docagent')?.remove();
});

// in render(), ch2 branch:
// pmsg.innerHTML = '<p><b>Doc Agent · ch2</b></p><p>Un assistant documentaire à sept agents.</p>';
// mkBtn('Ouvrir Doc Agent', openDocAgent);
```

While the overlay is open, the movement keys are typed into DocAgent's input, not used by the avatar: keyboard events stay in the iframe.

## 3. Without an iframe

A plain link also works, for example `<a href="https://docagent.example.org/#/">Doc Agent</a>`. In that case no return button is shown, so use the browser's back button.
