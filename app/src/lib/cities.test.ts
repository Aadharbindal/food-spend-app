import { cityTotals, knownCities } from './cities';

const order = (merchant_city: string | null, grand_total: number) => ({
  merchant_city,
  grand_total,
});

it('adds up what went to each city, and what went to none we know', () => {
  const orders = [order('Udaipur', 30000), order('Jaipur', 20000), order(null, 5000)];
  expect(cityTotals([...orders, order('Jaipur', 25000)])).toEqual([
    { name: 'Jaipur', total: 45000, times: 2 },
    { name: 'Udaipur', total: 30000, times: 1 },
    { name: null, total: 5000, times: 1 },
  ]);
});

it('has cities to choose from only when there are two', () => {
  expect(knownCities([order('Jaipur', 20000), order(null, 5000)])).toEqual([]);
  expect(knownCities([order('Jaipur', 20000), order('Udaipur', 30000)])).toEqual([
    { name: 'Udaipur', total: 30000, times: 1 },
    { name: 'Jaipur', total: 20000, times: 1 },
  ]);
});
