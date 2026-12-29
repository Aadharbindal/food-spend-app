import { discountsOf } from './discounts';

const order = (merchant_name: string | null, grand_total: number, discount_total: number) => ({
  merchant_name,
  grand_total,
  discount_total,
});

it('says what discounts took off, on how many orders and where', () => {
  expect(
    discountsOf([
      order('Dosa Corner', 20000, -3000),
      order('Royal Handi', 40000, -10000),
      order('Royal Handi', 30000, 0),
      order(null, 10000, 0),
    ]),
  ).toEqual({
    saved: 13000,
    paid: 100000,
    times: 2,
    places: [
      { name: 'Royal Handi', saved: 10000, times: 1, orders: 2 },
      { name: 'Dosa Corner', saved: 3000, times: 1, orders: 1 },
    ],
  });
});

it('has nothing to say without one', () => {
  expect(discountsOf([order('Dosa Corner', 20000, 0)])).toMatchObject({ saved: 0, places: [] });
});
