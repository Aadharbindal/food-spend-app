import {
  DISH_CATEGORIES,
  DISH_RULE_PHRASES,
  LOOK_ALIKE_PHRASES,
  NON_VEG_CATEGORIES,
  NOT_A_DISH_PHRASES,
  VEG_MARKER_PHRASES,
  dishCategory,
  dishImage,
  normaliseDishName,
  type DishCategory,
} from './dishes';

/** Jest's module scope has `__dirname`; the app's types (no Node) do not declare it. */
declare const __dirname: string;

// The app has no Node types (it runs on React Native), so the Node functions the test needs are
// typed here by hand.
const { readFileSync, readdirSync, statSync } = jest.requireActual<{
  readFileSync: { (path: string, encoding: 'utf8'): string; (path: string): Uint8Array };
  readdirSync: (path: string) => string[];
  statSync: (path: string) => { size: number };
}>('fs');
const { join } = jest.requireActual<{ join: (...parts: string[]) => string }>('path');

const DISHES_DIR = join(__dirname, '../../assets/dishes');
const MAX_BYTES = 40 * 1024;
const MAX_SIDE = 480;
/** The only allowed sources, each with the shape of its photo page URL. */
const PHOTO_PAGE_BY_LICENCE: Record<string, RegExp> = {
  'Unsplash License': /^https:\/\/unsplash\.com\/photos\/[\w-]+$/,
  'Pexels License': /^https:\/\/www\.pexels\.com\/photo\/[\w-]+\/$/,
};

type ManifestEntry = {
  category: string;
  file: string;
  source_url: string;
  licence: string;
  photographer: string;
};

const manifest = JSON.parse(
  readFileSync(join(DISHES_DIR, 'manifest.json'), 'utf8'),
) as ManifestEntry[];

/**
 * Invented item names (never real invoice lines), each with the category it must map to. Every
 * category appears at least once, so a rule that stops matching fails here.
 */
const EXAMPLES: readonly [string, DishCategory][] = [
  ['Chicken Dum Biryani (Half)', 'biryani'],
  ['Hyderabadi Mutton Biryani', 'biryani'],
  ['Paneer Butter Masala', 'paneer_curry'],
  ['Kadai Paneer', 'paneer_curry'],
  ['Paneer Tikka Masala', 'paneer_curry'],
  ['Cold Coffee', 'coffee_cold'],
  ['Iced Latte', 'coffee_cold'],
  ['Gulab Jamun [2 pieces]', 'gulab_jamun'],
  ['Butter Chicken (Boneless)', 'butter_chicken'],
  ['Chicken Tikka Masala', 'butter_chicken'],
  ['Kadai Chicken', 'chicken_curry'],
  ['Chicken Curry', 'chicken_curry'],
  ['Mutton Rogan Josh', 'mutton_curry'],
  ['Mutton Keema', 'mutton_curry'],
  ['Fish Curry', 'seafood'],
  ['Prawns Masala', 'seafood'],
  ['Egg Curry', 'egg_curry'],
  ['Masala Omelette', 'omelette'],
  ['Egg Bhurji', 'omelette'],
  ['Paneer Tikka (8 pcs)', 'paneer_tikka'],
  ['Chilli Paneer Dry', 'chilli_paneer'],
  ['Dal Makhani', 'dal_makhani'],
  ['Dal Tadka', 'dal_tadka'],
  ['Yellow Dal Fry', 'dal_tadka'],
  ['Amritsari Chole', 'chole'],
  ['Chole Bhature', 'chole_bhature'],
  ['Rajma Chawal', 'rajma'],
  ['Aloo Gobi', 'veg_curry'],
  ['Mix Veg', 'veg_curry'],
  ['Tandoori Chicken (Full)', 'tandoori_chicken'],
  ['Chicken Malai Tikka', 'chicken_tikka'],
  ['Mutton Seekh Kebab', 'kebab'],
  ['Butter Naan', 'naan'],
  ['Garlic Naan', 'naan'],
  ['Tandoori Roti', 'roti'],
  ['Aloo Paratha', 'paratha'],
  ['Masala Dosa', 'dosa'],
  ['Idli Sambar (2 pcs)', 'idli'],
  ['Medu Vada', 'vada'],
  ['Vada Pav', 'vada_pav'],
  ['Pav Bhaji', 'pav_bhaji'],
  ['Punjabi Samosa (2 Pcs)', 'samosa'],
  ['Pani Puri', 'pani_puri'],
  ['Papdi Chaat', 'chaat'],
  ['Dahi Vada', 'chaat'],
  ['Onion Pakoda', 'pakora'],
  ['Chicken Thali', 'thali'],
  ['Jeera Rice', 'rice'],
  ['Moong Dal Khichdi', 'khichdi'],
  ['Poha', 'poha'],
  ['Chicken Momos (Steamed)', 'momos'],
  ['Veg Spring Roll', 'spring_roll'],
  ['Chicken Kathi Roll', 'roll'],
  ['Chicken Shawarma Roll', 'shawarma'],
  ['Chicken Hakka Noodles', 'noodles'],
  ['Egg Fried Rice', 'fried_rice'],
  ['Gobi Manchurian', 'manchurian'],
  ['Chilli Chicken', 'chilli_chicken'],
  ['Hot & Sour Soup', 'soup'],
  ['Margherita Pizza (Medium)', 'pizza'],
  ['Paneer Tikka Pizza', 'pizza'],
  ['Chicken Burger', 'burger'],
  ['Grilled Cheese Sandwich', 'sandwich'],
  ['Chicken Alfredo Pasta', 'pasta'],
  ['Peri Peri Fries', 'fries'],
  ['Chicken Wings', 'fried_chicken'],
  ['Greek Salad', 'salad'],
  ['Gajar Halwa', 'halwa'],
  ['Moong Dal Halwa', 'halwa'],
  ['Rabri Jalebi', 'jalebi'],
  ['Rice Kheer', 'kheer'],
  ['Kulfi', 'ice_cream'],
  ['Vanilla Ice Cream', 'ice_cream'],
  ['Chocolate Brownie', 'cake'],
  ['Red Velvet Pastry', 'cake'],
  ['Masala Chai', 'tea'],
  ['Cappuccino', 'coffee_hot'],
  ['Sweet Lassi', 'lassi'],
  ['Chocolate Shake', 'milkshake'],
  ['Fresh Lime Soda', 'juice'],
  ['Watermelon Juice', 'juice'],
  ['Coca-Cola (300 ml)', 'soft_drink'],
  ['Iced Tea', 'soft_drink'],
];

describe('dishCategory', () => {
  it.each([
    ['Chicken Dum Biryani (Half)', 'biryani'],
    ['Paneer Butter Masala', 'paneer_curry'],
    ['Cold Coffee', 'coffee_cold'],
    ['Gulab Jamun [2 pieces]', 'gulab_jamun'],
  ] as const)('maps %s to %s', (name, category) => {
    expect(dishCategory(name)).toBe(category);
  });

  it.each([
    'Packaging charges',
    'Restaurant Packaging Charges',
    'Delivery fee',
    'Platform Fee',
    'GST',
    'CGST @ 2.5%',
    'Taxes',
    'Delivery partner tip',
    'Biryani packaging charge',
    'Feeding India donation',
  ])('returns null for the charge line %s', (name) => {
    expect(dishCategory(name)).toBeNull();
  });

  it.each(['Kombucha', 'Cutlery', 'Extra Onion', '', '   ', '(Half)', '12345'])(
    'returns null for %j, never a guess',
    (name) => {
      expect(dishCategory(name)).toBeNull();
    },
  );

  it.each(EXAMPLES)('maps %s to %s', (name, category) => {
    expect(dishCategory(name)).toBe(category);
  });

  it('ignores case, extra whitespace and bracketed portion text', () => {
    expect(dishCategory('  CHICKEN   biryani  ')).toBe('biryani');
    expect(dishCategory('Veg Momos {8 pcs} [Fried] (Full)')).toBe('momos');
  });

  it('matches whole words only, with an optional plural ending', () => {
    expect(dishCategory('Steak')).toBeNull(); // contains "tea"
    expect(dishCategory('Pancake')).toBeNull(); // contains "cake"
    expect(dishCategory('Samosas')).toBe('samosa');
    expect(dishCategory('Chicken Momos')).toBe('momos');
  });

  it('folds accented letters instead of deleting them', () => {
    expect(normaliseDishName('Crème Brûlée')).toBe('creme brulee');
    expect(dishCategory('Café Latte')).toBe('coffee_hot');
  });

  it('maps a combo to its highest-priority rule, not to the dish named first', () => {
    expect(dishCategory('Butter Naan with Paneer Butter Masala')).toBe('paneer_curry');
    expect(dishCategory('Dal Makhani with Butter Naan')).toBe('dal_makhani');
  });

  // Vegetarian names, each with the category it must get (null where no photo fits). None may
  // land on a category whose photo shows meat, fish or egg.
  const VEGETARIAN: readonly [string, DishCategory | null][] = [
    ['Veg Tikka', null],
    ['Mushroom Tikka', null],
    ['Mushroom Tikka Masala', null],
    ['Soya Chaap Tikka', null],
    ['Soya Malai Tikka', null],
    ['Mushroom Malai Tikka', null],
    ['Paneer Tikka', 'paneer_tikka'],
    ['Soya Keema', null],
    ['Veg Nuggets', null],
    ['Soya Nuggets', null],
    ['Corn Nuggets', null],
    ['Veg Lollipop', null],
    ['Hara Bhara Kebab', null],
    ['Veg Seekh Kebab', null],
    ['Soya Seekh', null],
    ['Dahi Kebab', null],
    ['Paneer Kebab', 'paneer_tikka'],
    ['Soya Bhurji', null],
    ['Paneer Bhurji', 'paneer_curry'],
    ['Palak Seekh Kebab', null],
    ['Moong Dal Seekh Kebab', null],
    ['Lauki Kofta', 'veg_curry'],
    ['Methi Malai Mutter', null],
    ['Makai Palak', null],
    ['Subz Galouti Kebab', null],
    ['Dal Shami Kebab', null],
    ['Veg Omelette', null],
    ['Veg Burger', null],
    ['Aloo Tikki Burger', null],
    ['Veg Noodles', null],
    ['Paneer Hakka Noodles', null],
    ['Paneer Shawarma', 'shawarma'],
    ['Veg Manchurian', 'manchurian'],
    ['Chana Dal', 'dal_tadka'],
    ['Chana Dal Fry', 'dal_tadka'],
    ['Chana Masala', 'chole'],
    ['Veg Biryani', 'biryani'],
    ['Paneer Tikka Pizza', 'pizza'],
    ['Paneer Kathi Roll', null],
    ['Veg Thali', null],
    ['Veg Pasta', null],
  ];

  it.each(VEGETARIAN)('maps the vegetarian %s to %s', (name, category) => {
    expect(dishCategory(name)).toBe(category);
  });

  it('never maps a vegetarian name to a meat, fish or egg category', () => {
    const onNonVeg = VEGETARIAN.map(([name]) => [name, dishCategory(name)] as const).filter(
      ([, category]) => category !== null && NON_VEG_CATEGORIES.has(category),
    );
    expect(onNonVeg).toEqual([]);
  });

  it('still maps a "non veg" name to its non-vegetarian category', () => {
    expect(dishCategory('Non Veg Chicken Seekh Kebab')).toBe('kebab');
  });

  it.each([
    'Dal Gosht',
    'Dal Chicken',
    'Aloo Gosht',
    'Palak Chicken',
    'Chole Chicken',
    'Chicken Dal Makhani',
    'Fish Manchurian',
    'Egg Pakora',
    'Non Veg Kofta',
  ])('shows no vegetarian photo, and no other, for %s', (name) => {
    expect(dishCategory(name)).toBeNull();
  });

  // These three photos show meat, though the dish is as often made without.
  it.each(['Gujarati Thali', 'Penne Arrabbiata', 'Kathi Roll', 'Egg Roll'])(
    'shows no meat for %s, which does not name any',
    (name) => {
      expect(dishCategory(name)).toBeNull();
    },
  );

  it.each([
    ['Non Veg Thali', 'thali'],
    ['Mutton Roll', 'roll'],
    ['Chicken Penne', 'pasta'],
  ] as const)('shows the photo with meat for %s: %s', (name, category) => {
    expect(dishCategory(name)).toBe(category);
  });

  it.each([
    ['Seekh Kebab', null],
    ['Galouti Kebab', null],
    ['Shami Kebab', null],
    ['Bhurji', null],
    ['Murgh Seekh Kebab', 'kebab'],
    ['Lamb Seekh Kebab', 'kebab'],
    ['Mutton Galouti Kebab', null],
    ['Chicken Shami Kebab', null],
    ['Aloo Seekh Kebab', null],
    ['Fish Seekh Kebab', 'seafood'],
    ['Anda Bhurji', 'omelette'],
  ] as const)(
    'shows the meat or egg photo for %s only when the name says so: %s',
    (name, category) => {
      expect(dishCategory(name)).toBe(category);
    },
  );

  it.each([
    ['Fish Tikka', 'seafood'],
    ['Fish Malai Tikka', 'seafood'],
    ['Prawn Tikka', 'seafood'],
    ['Mutton Tikka', 'mutton_curry'],
    ['Chicken Keema', 'chicken_curry'],
    ['Keema Matar', null],
    ['Chicken Manchurian', 'chilli_chicken'],
    ['Chicken Pakora', 'fried_chicken'],
    ['Fish Pakora', 'seafood'],
    ['Murgh Dum Pukht', 'chicken_curry'],
    ['Wings', null],
    ['Fish Kebab', 'seafood'],
  ] as const)('maps %s to the protein it names: %s', (name, category) => {
    expect(dishCategory(name)).toBe(category);
  });

  it.each([
    ['Coffee Ice Cream', 'ice_cream'],
    ['Ice Cream Sandwich', 'ice_cream'],
    ['Tea Cake', 'cake'],
    ['Coffee Cake', 'cake'],
    ['Chai Latte', 'tea'],
    ['Swiss Roll', 'cake'],
    ['Cinnamon Roll', null],
    ['French Toast', null],
    ['Coffee Brownie', 'cake'],
    ['Coffee Mousse', null],
    ['Coffee Walnut Cake', 'cake'],
    ['Mocha Cake', 'cake'],
    ['Coffee Kulfi', 'ice_cream'],
    ['Green Tea Ice Cream', 'ice_cream'],
    ['Masala Chai', 'tea'],
    ['Lemon Iced Tea', 'soft_drink'],
    ['Fresh Lime Soda', 'juice'],
    ['Cold Coffee with Ice Cream', 'coffee_cold'],
    ['Mango Lassi', 'lassi'],
    ['Brownie Latte', 'coffee_hot'],
    ['Cappuccino with Brownie', 'coffee_hot'],
    ['Coffee with Ice Cream', 'coffee_hot'],
    ['Iced Latte with Ice Cream', 'coffee_cold'],
    ['Green Tea Latte', 'tea'],
    ['Mocha Brownie', 'cake'],
    ['Cappuccino Cake', 'cake'],
    ['Cappuccino Pastry', 'cake'],
    ['Espresso Brownie', 'cake'],
    ['Espresso Ice Cream', 'ice_cream'],
    ['Espresso', 'coffee_hot'],
    ['Hakka Noodles', 'noodles'],
    ['Cheese Burger', 'burger'],
  ] as const)('maps %s to its own dish form: %s', (name, category) => {
    expect(dishCategory(name)).toBe(category);
  });

  it('has at least one example for every category', () => {
    const covered = new Set(EXAMPLES.map(([, category]) => category));
    expect(DISH_CATEGORIES.filter((category) => !covered.has(category))).toEqual([]);
  });
});

describe('the rules', () => {
  it('write every phrase in normalised form', () => {
    for (const phrase of [
      ...NOT_A_DISH_PHRASES,
      ...LOOK_ALIKE_PHRASES,
      ...VEG_MARKER_PHRASES,
      ...DISH_RULE_PHRASES.map((rule) => rule.phrase),
    ]) {
      expect(normaliseDishName(phrase)).toBe(phrase);
    }
  });

  it('never shadow a longer phrase with an earlier shorter one (first match wins)', () => {
    const ordered = [
      ...[...NOT_A_DISH_PHRASES, ...LOOK_ALIKE_PHRASES].map((phrase) => ({
        phrase,
        category: null,
      })),
      ...DISH_RULE_PHRASES,
    ];
    const shadowed: string[] = [];
    ordered.forEach((later, index) => {
      for (const earlier of ordered.slice(0, index)) {
        if (` ${later.phrase} `.includes(` ${earlier.phrase} `)) {
          shadowed.push(`"${later.phrase}" is unreachable after "${earlier.phrase}"`);
        }
      }
    });
    expect(shadowed).toEqual([]);
  });
});

/** Reads the pixel size from a WebP header (lossy VP8, lossless VP8L or extended VP8X). */
function webpSize(bytes: Uint8Array): { width: number; height: number } {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const ascii = (start: number) => String.fromCharCode(...bytes.subarray(start, start + 4));
  const uint24 = (at: number) => view.getUint16(at, true) + (view.getUint8(at + 2) << 16);
  expect(ascii(0)).toBe('RIFF');
  expect(ascii(8)).toBe('WEBP');
  const chunk = ascii(12);
  if (chunk === 'VP8X') {
    return { width: 1 + uint24(24), height: 1 + uint24(27) };
  }
  if (chunk === 'VP8L') {
    const bits = view.getUint32(21, true);
    return { width: 1 + (bits & 0x3fff), height: 1 + ((bits >>> 14) & 0x3fff) };
  }
  expect(chunk).toBe('VP8 ');
  return { width: view.getUint16(26, true) & 0x3fff, height: view.getUint16(28, true) & 0x3fff };
}

describe('the photo library', () => {
  const dishesSource = readFileSync(join(__dirname, 'dishes.ts'), 'utf8');
  const requiredFiles = new Map(
    [
      ...dishesSource.matchAll(/^\s+(\w+): require\('\.\.\/\.\.\/assets\/dishes\/([\w.]+)'\),$/gm),
    ].map(([, category, file]) => [category, file]),
  );

  it('has exactly one manifest entry for every category in the rules', () => {
    expect(manifest.map((entry) => entry.category).sort()).toEqual([...DISH_CATEGORIES].sort());
  });

  it('requires each category photo by its manifest file name, and nothing else', () => {
    expect(Object.fromEntries(requiredFiles)).toEqual(
      Object.fromEntries(manifest.map((entry) => [entry.category, entry.file])),
    );
  });

  it('returns a bundled image for every category', () => {
    for (const category of DISH_CATEGORIES) {
      expect(dishImage(category)).toBeDefined();
    }
  });

  it('keeps every manifest file on disk and every photo on disk in the manifest', () => {
    const onDisk = readdirSync(DISHES_DIR).filter((file) => file.endsWith('.webp'));
    expect(onDisk.sort()).toEqual(manifest.map((entry) => entry.file).sort());
  });

  it.each(manifest.map((entry) => [entry.category, entry] as const))(
    '%s is a credited Unsplash or Pexels photo within the size limits',
    (category, entry) => {
      expect(entry.file).toBe(`${category}.webp`);
      expect(entry.photographer.trim()).not.toBe('');
      expect(Object.keys(PHOTO_PAGE_BY_LICENCE)).toContain(entry.licence);
      expect(entry.source_url).toMatch(PHOTO_PAGE_BY_LICENCE[entry.licence] ?? /^$/);

      const path = join(DISHES_DIR, entry.file);
      expect(statSync(path).size).toBeLessThanOrEqual(MAX_BYTES);
      const { width, height } = webpSize(readFileSync(path));
      expect(Math.max(width, height)).toBeLessThanOrEqual(MAX_SIDE);
      expect(Math.min(width, height)).toBeGreaterThan(0);
    },
  );
});
