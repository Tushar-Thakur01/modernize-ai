const { Router } = require('express');
const { listProducts } = require('../services/catalog');

const router = Router();
router.get('/', (_req, res) => res.json(listProducts()));
module.exports = router;
