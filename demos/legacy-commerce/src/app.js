const express = require('express');
const catalog = require('./routes/catalog');
const orders = require('./routes/orders');
const { requestId } = require('./middleware/request-id');

const app = express();
app.use(express.json());
app.use(requestId);
app.use('/products', catalog);
app.use('/orders', orders);
app.get('/health', (_req, res) => res.json({ ok: true }));

module.exports = app;
