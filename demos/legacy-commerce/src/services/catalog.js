const store = require('../data/products');

exports.listProducts = () => store.map(product => ({ ...product }));
exports.getProduct = sku => store.find(product => product.sku === sku);
