const { format } = require('./format');
const { parse } = require('./parse');

exports.normalize = input => format(parse(input));
