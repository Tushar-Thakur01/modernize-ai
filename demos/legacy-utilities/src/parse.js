exports.parse = input => {
  if (typeof input !== 'string') throw new TypeError('Expected a string');
  return input.trim().toLowerCase();
};
