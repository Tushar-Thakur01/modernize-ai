const { Router } = require('express');
const { createOrder } = require('../services/orders');

const router = Router();
router.post('/', (req, res) => {
  try {
    res.status(201).json(createOrder(req.body));
  } catch (error) {
    res.status(400).json({ message: error.message });
  }
});
module.exports = router;
