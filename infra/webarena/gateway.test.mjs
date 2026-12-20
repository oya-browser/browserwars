// Exercise the isolated ingress policy without creating a socket or reading real credentials.
import assert from 'node:assert/strict';
import test from 'node:test';
import { authorized, current, isControl, siteURL, upstreamHeaders, responseCookies } from './gateway.mjs';

const access = { key: 'a'.repeat(64), until: 100 };
const headers = { cookie: 'session=parent; admin=fixture; __Host-bw-trial=' + access.key };

test('only the exact active trial cookie authorizes the request', () => {
  assert.equal(authorized(headers, access, 99), true);
  assert.equal(authorized({}, access, 99), false);
  assert.equal(authorized(headers, access, 100), false);
  assert.equal(authorized(headers, { ...access, key: 'b'.repeat(64) }, 99), false);
});

test('reject foreign redirects and unrelated paths', () => {
  assert.equal(siteURL('/admin/report?id=1'), '/admin/report?id=1');
  assert.equal(siteURL('/static/a.css'), '/static/a.css');
  for (const bad of ['//untrusted.example/admin', '/admin/../reset', '/status', 'http://webarena.oyabrowser.com/admin'])
    assert.throws(() => siteURL(bad));
});

test('do not forward client credentials or untrusted login headers', () => {
  const input = { ...headers, authorization: 'Basic test', 'x-m2-admin-auto-login': 'client' };
  const forwarded = upstreamHeaders({ headers: input, method: 'POST', url: '/admin' });
  assert.equal(forwarded.cookie, 'admin=fixture');
  assert.equal(forwarded.authorization, undefined);
  assert.equal(forwarded['x-m2-admin-auto-login'], undefined);
  assert.ok(upstreamHeaders({ headers: input, method: 'GET', url: '/admin' })['x-m2-admin-auto-login']);
});

test('malformed leases cannot grant unbounded access', () => {
  for (const until of [undefined, null, NaN, '9999', 1.5]) {
    assert.equal(authorized(headers, { key: access.key, until }, 1), false);
  }
});

test('Magento cannot write a parent-domain cookie or a gateway credential', () => {
  const result = responseCookies([
    'session=spoof; Domain=oyabrowser.com',
    '__Host-bw-trial=spoof',
    'admin=parent; DOMAIN=.oyabrowser.com',
    'admin=fixture; Domain=webarena.oyabrowser.com; Path=/admin; HttpOnly',
    'form_key=test; Secure',
  ]);
  assert.deepEqual(result, ['admin=fixture; Path=/admin; HttpOnly; Secure', 'form_key=test; Secure']);
});

test('without an operator secret nobody is authorized between trials', () => {
  assert.equal(authorized({ authorization: 'Basic ' + Buffer.from('arena:').toString('base64') }, null, 1), false);
});

test('only the three exact control paths skip the lease check', () => {
  for (const path of ['/trial/acquire', '/trial/status', '/trial/release']) assert.equal(isControl(path), true);
  for (const path of ['/trial/x', '/trial/../admin', '/trial/acquire/', '/trial/acquire?next=/admin', '/admin'])
    assert.equal(isControl(path), false);
});

test('an expired lease frees the site for the operator and a malformed one keeps it locked', () => {
  assert.equal(current(access, 100), null);
  assert.equal(current(access, 99), access);
  for (const broken of [{}, { key: access.key, until: '100' }, { key: 'short', until: 1 }])
    assert.equal(current(broken, 1000), broken);
});
