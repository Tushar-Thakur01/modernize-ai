const { activeRegion } = require('./region');

function subtotal(price, quantity) {
  if (!Number.isSafeInteger(quantity) || quantity < 1) throw new Error('Invalid quantity');
  return price * quantity;
}
exports.subtotal = subtotal;
exports.currency = () => activeRegion() === 'EU' ? 'EUR' : 'USD';
