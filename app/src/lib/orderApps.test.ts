import { knownApps, orderApp } from './orderApps';

const toing = { platform: 'swiggy', brand: 'toing' };

it('names an order by the app it was made in', () => {
  expect(orderApp({ platform: 'zomato', brand: null })).toBe('Zomato');
  expect(orderApp(toing)).toBe('Toing');
  // Only a bill for the delivery is here: it has Swiggy's own logo.
  expect(orderApp({ platform: 'swiggy', brand: null })).toBe('Swiggy');
});

it('has a name for what this version does not know yet', () => {
  expect(orderApp({ platform: 'swiggy', brand: 'newer' })).toBe('Swiggy');
  expect(orderApp({ platform: 'newer', brand: null })).toBe('Another app');
});

it('has apps to choose from only when there are two', () => {
  const zomato = { platform: 'zomato', brand: null, grand_total: 20000 };
  expect(knownApps([zomato, zomato])).toEqual([]);
  expect(knownApps([zomato, { ...toing, grand_total: 30000 }, zomato])).toEqual([
    { name: 'Zomato', total: 40000, times: 2 },
    { name: 'Toing', total: 30000, times: 1 },
  ]);
});
