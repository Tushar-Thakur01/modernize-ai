const pricing = require('./pricing');

exports.activeRegion = () => 'US';
exports.presentation = () => ({ region: exports.activeRegion(), currency: pricing.currency() });
