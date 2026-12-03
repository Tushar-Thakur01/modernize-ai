const { getProduct } = require('./catalog');
const { subtotal } = require('../utils/pricing');
const { encodeReference } = require('../utils/reference');

function createOrder(input) {
  var product = getProduct(input.sku);
  if (!product) throw new Error('Unknown product');
  return { reference: encodeReference(input.sku), subtotal: subtotal(product.price, input.quantity) };
}
module.exports = { createOrder };
