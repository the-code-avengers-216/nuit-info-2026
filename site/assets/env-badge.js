// Shows a banner on non-production environments (preprod, dev, PR previews)
// using the site-env.json file written by the deploy pipeline.
(async () => {
  try {
    const res = await fetch('site-env.json', { cache: 'no-store' });
    if (!res.ok) return;
    const info = await res.json();
    if (info.env === 'prod') return;

    const badge = document.getElementById('env-badge');
    const time = new Date(info.builtAt).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
    badge.textContent = `Environnement ${info.env.toUpperCase()} · commit ${info.sha.slice(0, 7)} · ${time}`;
    badge.hidden = false;

    // Link to the environments list, which lives at the root of the site.
    const link = document.getElementById('env-link');
    if (link && info.basePath) {
      const root = info.basePath.replace(/(preprod|dev|pr\/\d+)\/$/, '');
      link.href = `${root}environments.html`;
      link.hidden = false;
    }
  } catch {
    /* running locally without the pipeline: nothing to show */
  }
})();
