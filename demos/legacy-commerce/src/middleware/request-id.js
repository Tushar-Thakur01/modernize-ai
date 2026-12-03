const { randomUUID } = require('node:crypto');

exports.requestId = (req, res, next) => {
  res.set('x-request-id', req.get('x-request-id') || randomUUID());
  next();
};
