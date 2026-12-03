function encodeReference(sku) {
  if (typeof sku !== 'string') throw new TypeError('SKU must be a string');
  const prefix = new Buffer('ORD:');
  return Buffer.concat([prefix, Buffer.from(sku)]).toString('base64');
}
module.exports = { encodeReference };
