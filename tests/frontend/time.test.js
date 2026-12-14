import test from 'node:test';
import assert from 'node:assert/strict';
import {utcTime,wallTime,tomorrow,numeric} from '../../custom_components/unplugged_forecast/www/charging-utils.js';
test('Home timezone controls deadline regardless of browser timezone',()=>{
  assert.equal(utcTime('2026-12-16T07:00','Australia/Sydney'),'2026-12-15T20:00:00.000Z');
  assert.equal(wallTime('2026-12-15T20:00:00Z','Australia/Sydney'),'2026-12-16T07:00');
  assert.equal(tomorrow(7,'Australia/Sydney',Date.parse('2026-12-15T14:00:00Z')),'2026-12-17T07:00');
});
test('DST gap is rejected and unchanged repeated instant is preserved',()=>{
  assert.throws(()=>utcTime('2026-10-04T02:30','Australia/Sydney'),/clocks change/);
  assert.equal(utcTime('2026-04-05T02:30','Australia/Sydney','2026-04-04T16:30:00Z'),'2026-04-04T16:30:00.000Z');
  assert.equal(numeric('unavailable'),undefined);
  assert.equal(numeric(''),undefined);
  assert.equal(numeric('60'),60);
});
