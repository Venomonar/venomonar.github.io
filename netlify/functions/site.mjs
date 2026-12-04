import { readFile, stat } from 'node:fs/promises';
import { resolve, sep } from 'node:path';
import releases from '../../releases.json' with { type: 'json' };
import { serve } from '../../worker.mjs';

const root = resolve('public');
const contentTypes = new Map([
  ['html', 'text/html; charset=utf-8'],
  ['xml', 'application/rss+xml; charset=utf-8'],
  ['css', 'text/css; charset=utf-8'],
  ['jpg', 'image/jpeg'],
]);

const assets = {
  async fetch(request) {
    const path = new URL(request.url).pathname.slice(1);
    const file = resolve(root, path);
    const type = contentTypes.get(path.split('.').at(-1));
    if (!file.startsWith(`${root}${sep}`) || !type) return new Response(null, { status: 404 });

    try {
      const info = await stat(file);
      if (!info.isFile()) return new Response(null, { status: 404 });
      const body = request.method === 'HEAD' ? null : await readFile(file);
      return new Response(body, { headers: { 'Content-Type': type, 'Content-Length': String(info.size) } });
    } catch (error) {
      if (error.code === 'ENOENT') return new Response(null, { status: 404 });
      throw error;
    }
  },
};

export const config = { path: '/*', excludedPath: '/robots.txt' };

export default function handler(request) {
  return serve(request, assets, releases, Date.now());
}
