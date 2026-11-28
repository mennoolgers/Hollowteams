// Pulls European towns (3,000+ people; in the Netherlands 1,000+) out of the all-the-cities npm package (GeoNames data).
// Used once when building assets/places_europe.json; the app itself never needs this.
//   npm pack all-the-cities@3.1.0 && tar xzf all-the-cities-3.1.0.tgz && npm install pbf@3.2.1
//   node tools/extract_towns.cjs ./package > towns.json
//   .venv/bin/python tools/make_places.py towns.json path/to/world-atlas/package
const path = require('path');
const cities = require(path.join(path.resolve(process.argv[2] || './package'), 'index.js'));
const europe = new Set(('AL AD AT BY BE BA BG HR CY CZ DK EE FI FR DE GR HU IS IE IT XK LV LI LT LU ' +
  'MT MD MC ME NL MK NO PL PT RO RU SM RS SK SI ES SE CH TR UA GB').split(' '));
const out = cities.filter(c => europe.has(c.country) && c.population >= (c.country === 'NL' ? 1000 : 3000)).map(c => ({
  n: c.name, c: c.country, la: c.loc.coordinates[1], lo: c.loc.coordinates[0], p: c.population, id: c.cityId }));
process.stdout.write(JSON.stringify(out));
