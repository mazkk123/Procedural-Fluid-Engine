import test from 'node:test';
import assert from 'node:assert/strict';
import * as L from '../js/logic.js';
import { sampleHomes } from '../js/data.js';
import { addDays, esc, miles, safeUrl } from '../js/util.js';

test('mortgage matches a known repayment', () => {
  assert.equal(Math.round(L.mortgage(200000, { deposit: 0, rate: 5, years: 25 })), 1169);
  assert.equal(L.mortgage(120000, { deposit: 0, rate: 0, years: 10 }), 1000);
});
test('bills are only added when they are not included', () => {
  assert.equal(L.trueCost({ mode: 'room', price: 600, features: ['bills'] }).total, 600);
  assert.equal(L.trueCost({ mode: 'room', price: 600, features: [] }).total, 690);
});
test('deposit caps', () => {
  const r = L.depositRules(1000);
  assert.equal(r.holdingMax, 230.76); assert.equal(r.depositMax, 1153.84); assert.equal(r.weeks, 5);
  assert.equal(L.depositRules(4200).weeks, 6);
  assert.equal(L.holdingDeadline('2027-02-20'), '2027-03-07');
});
test('dates across the clock change', () => assert.equal(addDays('2027-03-27', 2), '2027-03-29'));
test('recording prices tracks the cheapest site and its reductions', () => {
  let h = { price: 900, sources: [{ site: 'Rightmove', price: 900 }], history: [{ d: '2027-01-01', price: 900 }] };
  h = L.recordPrice(h, 'Zoopla', 950, '2027-01-02'); assert.equal(h.price, 900); assert.equal(L.reduction(h), null);
  h = L.recordPrice(h, 'Zoopla', 850, '2027-01-03'); assert.equal(h.price, 850); assert.equal(L.reduction(h).by, 50);
  h = L.recordPrice(h, 'Zoopla', 950, '2027-01-04'); assert.equal(h.price, 900);
});
test('a same-day first price still shows as a reduction', () => {
  const h = L.recordPrice({ sources: [{ site: 'A', price: 900 }], history: [{ d: '2027-01-01', price: 900 }] }, 'A', 800, '2027-01-01');
  assert.equal(L.reduction(h).by, 100);
});
test('poster: letting board', () => {
  const p = L.parsePoster('TO LET\n2 Bedroom Flat\n£1,250 pcm\nM14 5TQ\nCall 0161 496 0123\nwww.example-lets.co.uk');
  assert.deepEqual([p.postcode, p.price, p.beds, p.phone, p.mode, p.url], ['M14 5TQ', 1250, 2, '0161 496 0123', 'rent', 'www.example-lets.co.uk']);
});
test('poster: weekly room, misread postcode, sale', () => {
  const p = L.parsePoster('Double room to rent £150 pw  MI4 5TQ'); assert.equal(p.price, 650); assert.equal(p.mode, 'room'); assert.equal(p.postcode, 'M14 5TQ');
  assert.equal(L.parsePoster('FOR SALE guide price £325,000 three bed house').mode, 'buy');
  assert.equal(L.parsePoster('FOR SALE BY AUCTION').postcode, '');
});
test('samples are stable, labelled, and near the centre', () => {
  const c = { lat: 53.4558, lng: -2.2257 }, a = sampleHomes(c, 'rent', '2027-01-02');
  assert.deepEqual(a, sampleHomes(c, 'rent', '2027-01-02'));
  assert.ok(a.every((h) => h.sample && miles(c, h) < 3));
});
test('filters and scoring', () => {
  const c = { lat: 53.45, lng: -2.22 }, mk = (id, price, lat, features = []) => ({ id, mode: 'room', type: 'Double room', price, lat, lng: -2.22, beds: 1, features });
  const homes = [mk('a', 500, 53.451, ['bills']), mk('b', 800, 53.48), mk('c', 650, 53.46)];
  assert.deepEqual(L.applyFilters(homes, { max: 700, features: [] }, c).map((h) => h.id), ['a', 'c']);
  assert.deepEqual(L.applyFilters(homes, { features: ['bills'] }, c).map((h) => h.id), ['a']);
  const s = L.scoreHomes(homes, { anchor: c, weights: {} }); assert.ok(s.get('a').total > s.get('c').total && s.get('c').total > s.get('b').total);
});
test('untrusted text and links are neutralised', () => {
  assert.equal(esc('<img onerror="x">'), '&lt;img onerror=&quot;x&quot;&gt;');
  assert.equal(safeUrl('javascript:alert(1)'), ''); assert.ok(safeUrl('https://a.b/c'));
});
test('postcode shapes', () => {
  for (const p of ['M1 1AE', 'B33 8TH', 'CR2 6XH', 'DN55 1PT', 'W1A 0AX', 'EC1A 1BB', 'SW1A 1AA', 'L1 8JQ']) { assert.equal(L.findPostcode('near ' + p + ' now'), p); assert.equal(L.findPostcode(p.replace(' ', '').toLowerCase()), p); }
});
