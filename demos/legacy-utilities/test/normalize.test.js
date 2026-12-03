const assert = require('node:assert/strict');
const { test } = require('node:test');
const { normalize } = require('../src');

test('normalizes whitespace and case', () => assert.equal(normalize('  Copper  '), 'item:copper'));
test('rejects non-strings', () => assert.throws(() => normalize(null), TypeError));
