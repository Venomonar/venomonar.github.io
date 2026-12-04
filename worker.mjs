import releases from './releases.json' with { type: 'json' };

const originalOrigin = 'https://venomonar.github.io';
const noStore = { 'Cache-Control': 'no-store' };

export async function serve(request, assets, versions, now, preview = false) {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response(null, { status: 405, headers: { ...noStore, Allow: 'GET, HEAD' } });
  }

  const url = new URL(request.url);
  const path = url.pathname;
  const homepage = path === '/' || path === '/index.html';
  const article = path.match(/^\/articles\/([a-z0-9-]+)(?:\/index\.html|\/)?$/);
  const image = path.match(/^\/assets\/([a-z0-9-]+)\.jpg$/);
  let file = article ? `/articles/${article[1]}/index.html` : path;
  let directory = '/base';

  if (homepage || path === '/rss.xml') {
    const latest = versions.findLast(entry => entry.at <= now);
    if (latest) directory = `/releases/${latest.slug}`;
    if (homepage) file = '/index.html';
  } else if (article || image) {
    const version = versions.find(entry => entry.slug === (article ?? image)[1]);
    if (version?.at > now) return new Response(null, { status: 404, headers: noStore });
    if (version) directory = `/releases/${version.slug}`;
  } else if (path !== '/assets/site.css' && !/^\/zen_[a-zA-Z0-9]{64}\.html$/.test(path)) {
    return new Response(null, { status: 404, headers: noStore });
  }

  const source = await assets.fetch(new Request(new URL(directory + file, url), { method: request.method }));
  const headers = new Headers(source.headers);
  const document = file.endsWith('.html') || file.endsWith('.xml');
  if (preview) headers.set('X-Robots-Tag', 'noindex');
  if (document || !source.ok) headers.set('Cache-Control', 'no-store');
  if (!source.ok || !document) return new Response(source.body, { status: source.status, headers });

  for (const name of ['Content-Length', 'Content-Encoding', 'ETag', 'Last-Modified']) headers.delete(name);
  headers.set('Content-Type', file.endsWith('.xml') ? 'application/rss+xml; charset=utf-8' : 'text/html; charset=utf-8');
  const body = request.method === 'HEAD' ? null : (await source.text()).replaceAll(originalOrigin, url.origin);
  return new Response(body, { status: source.status, headers });
}

export default {
  fetch(request, { ASSETS, PREVIEW }) {
    return serve(request, ASSETS, releases, Date.now(), PREVIEW === '1');
  },
};
