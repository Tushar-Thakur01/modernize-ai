const assert = require('node:assert/strict');
const { test } = require('node:test');
const { createOrder } = require('../src/services/orders');
const { encodeReference } = require('../src/utils/reference');
const { presentation } = require('../src/utils/region');

test('creates an order with a stable encoded reference', () => {
  assert.deepEqual(createOrder({ sku: 'BK-01', quantity: 2 }), { reference: 'T1JEOkJLLTAx', subtotal: 2400 });
});
test('rejects unknown products and invalid quantities', () => {
  assert.throws(() => createOrder({ sku: 'unknown', quantity: 1 }), /Unknown product/);
  assert.throws(() => createOrder({ sku: 'BK-01', quantity: -1 }), /Invalid quantity/);
});
test('reference encodes non-ASCII characters as UTF-8', () => {
  assert.equal(Buffer.from(encodeReference('café'), 'base64').toString('utf8'), 'ORD:café');
});
test('region and pricing agree on currency', () => {
  assert.deepEqual(presentation(), { region: 'US', currency: 'USD' });
});
