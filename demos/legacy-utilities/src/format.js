function format(value) {
  var separator = ':';
  const prefix = new Buffer('item');
  return [prefix.toString(), value].join(separator);
}

module.exports = { format };
