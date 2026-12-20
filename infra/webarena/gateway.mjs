// The named tunnel terminates here. Only authenticated web requests reach Magento's HTTP port.
import { timingSafeEqual } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer, request } from 'node:http';
import { pathToFileURL } from 'node:url';

const HOST = 'webarena.oyabrowser.com';
const ORIGIN = 'https://' + HOST;
const COOKIE = '__Host-bw-trial';
const PORT = 8080;
const DEADLINE_MS = 30000;
const CONTROL_PORT = 8081;
/** The trial-control routes: reachable without a lease, because asking for one is how a runner gets in. */
const CONTROL = new Set(['/trial/acquire', '/trial/status', '/trial/release']);
/** Exact matches only: nothing resembling a control path may skip the lease check. */
export const isControl = (url) => CONTROL.has(url);
/** Marks the gateway's own refusals, so a runner can tell a lost lease from a page Magento refused. */
export const DENIED = { 'x-bw-trial': 'denied' };
const FORWARD = ['accept', 'accept-language', 'content-type', 'origin', 'referer', 'user-agent', 'x-requested-with'];
const POLICY = {
  'cache-control': 'private, no-store, max-age=0',
  'cdn-cache-control': 'no-store',
  'x-robots-tag': 'noindex, nofollow',
  'referrer-policy': 'same-origin',
  'content-security-policy': "default-src 'self' data: blob: 'unsafe-inline' 'unsafe-eval'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'",
};

/** Reject missing credentials and avoid ordinary prefix comparisons. */
function equal(actual, expected) {
  const bytes = Buffer.from(actual || '');
  const wanted = Buffer.from(expected);
  return bytes.length === wanted.length && timingSafeEqual(bytes, wanted);
}

/** No operator secret means no operator, not an error: the refusal must still carry the gateway's marker. */
function operatorPassword() {
  try {
    return readFileSync('/operator/password', 'utf8').trim();
  } catch {
    return '';
  }
}

/** During a trial only the fresh, time-limited cookie grants access, including for subresources. */
export function authorized(headers, access, now) {
  if (access) {
    if (!Number.isSafeInteger(access.until) || now >= access.until || !/^[a-f0-9]{64}$/.test(access.key)) return false;
    const cookies = (headers.cookie || '').split(';').map((item) => item.trim());
    return cookies.some((item) => equal(item, COOKIE + '=' + access.key));
  }
  const password = operatorPassword();
  if (!/^[a-f0-9]{64}$/.test(password)) return false;
  const login = Buffer.from('arena:' + password).toString('base64');
  return equal(headers.authorization, 'Basic ' + login);
}

/** A lease that ran out is no lease, so the operator gets back in. A malformed one still fails closed. */
export function current(access, now) {
  const expired = Number.isSafeInteger(access?.until) && now >= access.until && /^[a-f0-9]{64}$/.test(access.key);
  return expired ? null : access;
}

/** Read only the control service's file. */
function lease() {
  try {
    return current(JSON.parse(readFileSync('/auth/trial.json', 'utf8')) || {}, Date.now());
  } catch (error) {
    if (error.code === 'ENOENT') return null;
    throw error;
  }
}

// Keep the operator's parent-domain sign-in cookies out of the synthetic application.
const FIXTURE_COOKIES = new Set(['admin', 'form_key', 'PHPSESSID', 'mage-messages', 'private_content_version']);

/** Only a Magento cookie with a value can cross the gateway. */
function fixtureCookie(value) {
  return value.includes('=') && FIXTURE_COOKIES.has(value.split('=', 1)[0]);
}

/** Drop attempts to write outside this site and narrow explicit host cookies to host-only. */
export function responseCookies(values) {
  const cookies = [];
  for (const value of values) {
    const [pair, ...options] = value.split(/;\s*/);
    if (!fixtureCookie(pair)) continue;
    const domains = options.filter((v) => /^domain\s*=/i.test(v));
    if (domains.some((v) => v.split('=')[1].trim().toLowerCase().replace(/^\./, '') !== HOST)) continue;
    const flags = options.filter((v) => !domains.includes(v) && !/^secure$/i.test(v));
    cookies.push([pair, ...flags, 'Secure'].join('; '));
  }
  return cookies;
}

/** Forward the fixture session, never the ingress cookie, incoming auth or operator headers. */
export function upstreamHeaders(req) {
  const headers = { host: HOST, 'x-forwarded-proto': 'https' };
  for (const key of FORWARD) if (req.headers[key]) headers[key] = req.headers[key];
  headers.cookie = (req.headers.cookie || '').split(';').map((v) => v.trim())
    .filter(fixtureCookie).join('; ');
  if (req.method === 'GET' && req.url === '/admin') headers['x-m2-admin-auto-login'] = 'admin:admin1234';
  return headers;
}

/** Management ports and foreign redirects cannot be reached via this origin. */
export function siteURL(value) {
  const url = new URL(value, ORIGIN);
  if (url.origin !== ORIGIN || url.username || url.password) throw Error('Unexpected destination');
  if (!/^\/(admin|static|media|pub)(\/|$)/.test(url.pathname)) throw Error('Unknown resource');
  return url.pathname + url.search;
}

/** Strip hop-by-hop and origin-supplied caching policy, retaining Magento's session cookies. */
function respond(upstream, res) {
  const headers = { ...POLICY };
  for (const name of ['content-type', 'content-encoding', 'content-disposition']) {
    if (upstream.headers[name]) headers[name] = upstream.headers[name];
  }
  const cookies = responseCookies(upstream.headers['set-cookie'] || []);
  if (cookies.length) headers['set-cookie'] = cookies;
  if (upstream.headers.location) headers.location = siteURL(upstream.headers.location);
  res.writeHead(upstream.statusCode, headers);
  upstream.on('error', () => res.destroy()).pipe(res);
}

/** Bound slow requests, pin the destination and discard sensitive error details. */
function forward(req, res, path) {
  const options = { hostname: 'site', port: 80, method: req.method, path, headers: upstreamHeaders(req) };
  const upstream = request(options, (reply) => {
    try { respond(reply, res); }
    catch { reply.destroy(); res.writeHead(502, POLICY).end(); }
  });
  upstream.setTimeout(DEADLINE_MS, () => upstream.destroy());
  upstream.on('error', () => res.headersSent ? res.destroy() : res.writeHead(502, POLICY).end());
  res.on('close', () => upstream.destroy());
  req.pipe(upstream);
}

/** Pass a control call to the loopback service with its body and nothing else a client sent. */
function control(req, res) {
  const headers = { 'content-type': req.headers['content-type'] || '', 'transfer-encoding': 'chunked' };
  const options = { hostname: '127.0.0.1', port: CONTROL_PORT, method: req.method, path: req.url, headers };
  const upstream = request(options, (reply) => {
    const kept = { 'cache-control': 'no-store' };
    for (const name of ['content-type', 'retry-after', 'allow']) if (reply.headers[name]) kept[name] = reply.headers[name];
    res.writeHead(reply.statusCode, kept);
    reply.on('error', () => res.destroy()).pipe(res);
  });
  upstream.setTimeout(DEADLINE_MS, () => upstream.destroy());
  upstream.on('error', () => (res.headersSent ? res.destroy() : res.writeHead(502, POLICY).end()));
  req.pipe(upstream);
}

/** Anonymous requests never reach Magento. Manual access is paused for the duration of a trial. */
export function serve(req, res) {
  if (req.headers.host !== HOST) return res.writeHead(421, POLICY).end();
  if (req.headers['x-forwarded-proto'] !== 'https')
    return res.writeHead(308, { ...POLICY, location: ORIGIN + '/admin' }).end();
  if (!['GET', 'HEAD', 'POST'].includes(req.method)) return res.writeHead(405, POLICY).end();
  if (req.headers.origin && req.headers.origin !== ORIGIN) return res.writeHead(403, POLICY).end();
  if (isControl(req.url)) return control(req, res);
  const active = lease();
  if (!authorized(req.headers, active, Date.now())) {
    if (active) return res.writeHead(403, { ...POLICY, ...DENIED }).end('Private trial in progress.');
    return res.writeHead(401, { ...POLICY, ...DENIED, 'www-authenticate': 'Basic realm="WebArena"' }).end();
  }
  if (req.url === '/') return res.writeHead(302, { ...POLICY, location: '/admin' }).end();
  forward(req, res, siteURL(req.url));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  createServer((req, res) => {
    try { serve(req, res); }
    catch { res.writeHead(403, POLICY).end(); }
  }).listen(PORT);
}
