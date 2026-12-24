/**
 * Dish categories for invoice item names, and the bundled photo for each category.
 *
 * `dishCategory` reads an item's raw invoice name ("Chicken Dum Biryani (Half)") and returns a
 * category ("biryani") by ordered keyword rules: the first rule with a matching phrase wins.
 * Charges, fees and taxes, and any name no rule knows, return null: the caller shows its
 * neutral fallback instead of a guessed photo.
 *
 * Rule order carries the meaning:
 * - charge and fee lines are rejected before any dish rule runs;
 * - a dish that names its form wins over the protein inside it ("Chicken Momos" is momos,
 *   "Paneer Tikka Pizza" is pizza), so containers and named dishes come before the generic
 *   protein rules ("paneer", "chicken", "mutton") near the end;
 * - drinks come before desserts ("Brownie Shake" is a shake), and desserts before dal and rice
 *   ("Moong Dal Halwa", "Rice Kheer");
 * - a longer phrase always comes before a shorter one it contains ("paneer tikka masala" before
 *   "paneer tikka" before "paneer"); the tests fail on any phrase an earlier one shadows.
 *
 * Phrases are written in normalised form (lower case, single spaces, letters and digits only)
 * and match whole words, with an optional plural "s" or "es" on the last word.
 */
import type { ImageSourcePropType } from 'react-native';

/** Lines that are never a dish, whatever else they mention ("Biryani packaging charge"). */
export const NOT_A_DISH_PHRASES = [
  'charge',
  'fee',
  'tax',
  'gst',
  'cgst',
  'sgst',
  'igst',
  'cess',
  'packaging',
  'packing',
  'delivery',
  'tip',
  'donation',
  'surge',
  'convenience',
  'discount',
  'coupon',
  'platform',
  'handling',
] as const;

type DishRule = { readonly category: string; readonly phrases: readonly string[] };

const DISH_RULES = [
  // Dishes that name their form: they win over any protein or bread they mention.
  { category: 'biryani', phrases: ['biryani', 'biriyani', 'briyani', 'dum pukht'] },
  { category: 'thali', phrases: ['thali'] },
  { category: 'fried_rice', phrases: ['fried rice', 'schezwan rice', 'szechuan rice'] },
  {
    category: 'noodles',
    phrases: [
      'noodle',
      'chowmein',
      'chow mein',
      'hakka',
      'maggi',
      'chopsuey',
      'chop suey',
      'ramen',
    ],
  },
  { category: 'momos', phrases: ['momo', 'dumpling', 'dimsum', 'dim sum'] },
  { category: 'pizza', phrases: ['pizza', 'margherita'] },
  { category: 'burger', phrases: ['burger', 'whopper', 'zinger'] },
  { category: 'sandwich', phrases: ['sandwich', 'panini', 'toast'] },
  {
    category: 'pasta',
    phrases: [
      'pasta',
      'penne',
      'spaghetti',
      'alfredo',
      'arrabbiata',
      'arrabiata',
      'fusilli',
      'macaroni',
      'lasagna',
      'lasagne',
    ],
  },
  { category: 'shawarma', phrases: ['shawarma', 'shawarama', 'shwarma'] },
  { category: 'spring_roll', phrases: ['spring roll'] },
  { category: 'roll', phrases: ['roll', 'wrap', 'frankie', 'kathi'] },
  { category: 'salad', phrases: ['salad'] },
  { category: 'soup', phrases: ['soup', 'manchow', 'hot and sour', 'shorba'] },

  // Drinks, before desserts: "Brownie Shake" is a shake, "Cold Coffee with Ice Cream" a coffee.
  {
    category: 'coffee_cold',
    phrases: [
      'cold coffee',
      'iced coffee',
      'ice coffee',
      'cold brew',
      'frappe',
      'frappuccino',
      'iced latte',
      'iced americano',
      'iced mocha',
    ],
  },
  {
    category: 'coffee_hot',
    phrases: ['coffee', 'cappuccino', 'latte', 'espresso', 'americano', 'mocha', 'macchiato'],
  },
  { category: 'lassi', phrases: ['lassi', 'chaas', 'chhaas', 'chach', 'buttermilk'] },
  { category: 'milkshake', phrases: ['shake', 'milkshake', 'thickshake', 'smoothie'] },
  {
    category: 'juice',
    phrases: [
      'juice',
      'lime soda',
      'lemon soda',
      'fresh lime',
      'nimbu pani',
      'shikanji',
      'shikanjvi',
      'lemonade',
      'mojito',
      'mocktail',
    ],
  },
  {
    category: 'soft_drink',
    phrases: [
      'coke',
      'coca cola',
      'pepsi',
      'sprite',
      'thums up',
      'fanta',
      '7up',
      '7 up',
      'mountain dew',
      'limca',
      'maaza',
      'mirinda',
      'soft drink',
      'cold drink',
      'soda',
      'iced tea',
      'ice tea',
      'red bull',
      'energy drink',
    ],
  },
  { category: 'tea', phrases: ['tea', 'chai'] },

  // Desserts, before dal and rice: "Moong Dal Halwa", "Rice Kheer".
  { category: 'gulab_jamun', phrases: ['gulab jamun', 'gulabjamun', 'kala jamun'] },
  { category: 'jalebi', phrases: ['jalebi', 'imarti'] },
  { category: 'halwa', phrases: ['halwa', 'halva', 'sheera'] },
  { category: 'kheer', phrases: ['kheer', 'phirni', 'firni', 'payasam'] },
  {
    category: 'ice_cream',
    phrases: ['ice cream', 'icecream', 'kulfi', 'sundae', 'gelato', 'falooda'],
  },
  {
    category: 'cake',
    phrases: ['cake', 'pastry', 'brownie', 'cheesecake', 'muffin', 'cupcake'],
  },

  // South Indian and breakfast.
  { category: 'dosa', phrases: ['dosa', 'dosai', 'uttapam', 'uthappam', 'uttappam'] },
  { category: 'idli', phrases: ['idli', 'idly'] },
  { category: 'poha', phrases: ['poha'] },

  // Street food and snacks. "Dahi Vada" is chaat and "Vada Pav" its own dish, before "vada".
  { category: 'vada_pav', phrases: ['vada pav', 'vada pao', 'wada pav'] },
  {
    category: 'chaat',
    phrases: [
      'chaat',
      'papdi',
      'bhel',
      'bhelpuri',
      'sev puri',
      'dahi puri',
      'dahi vada',
      'dahi bhalla',
      'tikki',
      'ragda',
    ],
  },
  {
    category: 'pani_puri',
    phrases: ['pani puri', 'panipuri', 'golgappa', 'golgappe', 'gol gappa', 'gol gappe', 'puchka'],
  },
  { category: 'vada', phrases: ['vada', 'vadai', 'wada'] },
  { category: 'pav_bhaji', phrases: ['pav bhaji', 'pao bhaji'] },
  { category: 'samosa', phrases: ['samosa'] },
  {
    category: 'pakora',
    phrases: ['pakora', 'pakoda', 'pakode', 'pakore', 'bhajia', 'bajji', 'bhajji', 'onion bhaji'],
  },

  // Named curries and starters, before breads: "Butter Chicken with Naan" is butter chicken.
  { category: 'chole_bhature', phrases: ['bhature', 'bhatura', 'bhatoora'] },
  { category: 'dal_makhani', phrases: ['dal makhani', 'dal makhni', 'daal makhani', 'maa ki dal'] },
  { category: 'khichdi', phrases: ['khichdi', 'khichri', 'khichadi'] },
  {
    category: 'butter_chicken',
    phrases: [
      'butter chicken',
      'murgh makhani',
      'chicken makhani',
      'chicken tikka masala',
      'chicken butter masala',
    ],
  },
  {
    category: 'paneer_curry',
    phrases: [
      'paneer butter masala',
      'paneer makhani',
      'paneer tikka masala',
      'paneer lababdar',
      'palak paneer',
      'kadai paneer',
      'kadhai paneer',
      'shahi paneer',
      'matar paneer',
      'mutter paneer',
      'paneer bhurji',
    ],
  },
  { category: 'chilli_paneer', phrases: ['chilli paneer', 'chili paneer'] },
  { category: 'chilli_chicken', phrases: ['chilli chicken', 'chili chicken', 'dragon chicken'] },
  { category: 'manchurian', phrases: ['manchurian'] },
  { category: 'paneer_tikka', phrases: ['paneer tikka', 'paneer malai tikka'] },
  {
    category: 'tandoori_chicken',
    phrases: ['tandoori chicken', 'chicken tandoori', 'tangdi', 'tangri'],
  },
  { category: 'chicken_tikka', phrases: ['chicken tikka', 'murgh tikka', 'malai tikka', 'tikka'] },
  {
    category: 'kebab',
    phrases: ['kebab', 'kabab', 'kebap', 'seekh', 'galouti', 'shami', 'reshmi', 'boti'],
  },
  {
    category: 'fried_chicken',
    phrases: [
      'fried chicken',
      'wing',
      'chicken 65',
      'lollipop',
      'popcorn chicken',
      'chicken popcorn',
      'nugget',
      'chicken strip',
      'crispy chicken',
    ],
  },
  { category: 'fries', phrases: ['fries'] },
  { category: 'chole', phrases: ['chole', 'chhole', 'chana'] },
  { category: 'rajma', phrases: ['rajma'] },

  // Breads: "Paneer Paratha" and "Keema Naan" are breads, not paneer or mutton.
  {
    category: 'paratha',
    phrases: ['paratha', 'parantha', 'prantha', 'parotta', 'porotta', 'laccha'],
  },
  { category: 'naan', phrases: ['naan', 'kulcha', 'kulche'] },
  { category: 'roti', phrases: ['roti', 'chapati', 'chapathi', 'phulka', 'rumali'] },

  // Eggs, meat and fish by their main ingredient.
  { category: 'omelette', phrases: ['omelette', 'omelet', 'omlette', 'bhurji'] },
  { category: 'egg_curry', phrases: ['egg curry', 'anda curry', 'egg masala', 'egg', 'anda'] },
  {
    category: 'mutton_curry',
    phrases: [
      'mutton',
      'lamb',
      'gosht',
      'rogan josh',
      'keema',
      'kheema',
      'nalli',
      'nihari',
      'laal maas',
    ],
  },
  {
    category: 'seafood',
    phrases: ['fish', 'prawn', 'shrimp', 'pomfret', 'surmai', 'crab', 'seafood'],
  },

  // Generic fallbacks, last of all.
  { category: 'dal_tadka', phrases: ['dal', 'daal', 'dhal'] },
  { category: 'rice', phrases: ['rice', 'pulao', 'pulav', 'chawal'] },
  { category: 'paneer_curry', phrases: ['paneer'] },
  { category: 'chicken_curry', phrases: ['chicken', 'murgh', 'murg'] },
  {
    category: 'veg_curry',
    phrases: [
      'mix veg',
      'mixed veg',
      'veg curry',
      'kolhapuri',
      'navratan',
      'kofta',
      'aloo',
      'gobi',
      'bhindi',
      'baingan',
      'sabzi',
      'sabji',
      'subzi',
    ],
  },
] as const satisfies readonly DishRule[];

/** A dish category id; the union is derived from the rules above, never written twice. */
export type DishCategory = (typeof DISH_RULES)[number]['category'];

/** Every category, once each, in rule order. */
export const DISH_CATEGORIES: readonly DishCategory[] = [
  ...new Set(DISH_RULES.map((rule) => rule.category)),
];

/** Every dish phrase with its category, in the order they are tried. */
export const DISH_RULE_PHRASES: readonly { phrase: string; category: DishCategory }[] =
  DISH_RULES.flatMap((rule) => rule.phrases.map((phrase) => ({ phrase, category: rule.category })));

/**
 * A whole-word pattern for a phrase, allowing a plural ending on its last word. Phrases hold
 * only letters, digits and single spaces (the tests check), so nothing needs escaping.
 */
function wholeWords(phrase: string): RegExp {
  return new RegExp(`(?:^| )${phrase}(?:es|s)?(?= |$)`);
}

const NOT_A_DISH_PATTERNS = NOT_A_DISH_PHRASES.map(wholeWords);
const DISH_MATCHERS = DISH_RULE_PHRASES.map(({ phrase, category }) => ({
  pattern: wholeWords(phrase),
  category,
}));

/**
 * The name the rules match against: case-folded, bracketed and parenthesised size or portion
 * text dropped ("(Half)", "[2 pieces]"), "&" read as "and", and every run of anything but
 * letters and digits collapsed to one space.
 */
export function normaliseDishName(rawName: string): string {
  return rawName
    .normalize('NFKC')
    .toLowerCase()
    .replace(/\([^)]*\)|\[[^\]]*\]|\{[^}]*\}/g, ' ')
    .replace(/&/g, ' and ')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

/** The category of an invoice item name, or null for a charge line or a name no rule knows. */
export function dishCategory(rawName: string): DishCategory | null {
  const name = normaliseDishName(rawName);
  if (name === '' || NOT_A_DISH_PATTERNS.some((pattern) => pattern.test(name))) {
    return null;
  }
  return DISH_MATCHERS.find(({ pattern }) => pattern.test(name))?.category ?? null;
}

/**
 * One bundled photo per category (credits in assets/dishes/manifest.json). Metro bundles only
 * static `require` calls, so each photo is written out here; the Record type makes a missing
 * category a type error, and the tests match every line to the manifest.
 */
const DISH_IMAGES: Record<DishCategory, ImageSourcePropType> = {
  biryani: require('../../assets/dishes/biryani.webp'),
  burger: require('../../assets/dishes/burger.webp'),
  butter_chicken: require('../../assets/dishes/butter_chicken.webp'),
  cake: require('../../assets/dishes/cake.webp'),
  chaat: require('../../assets/dishes/chaat.webp'),
  chicken_curry: require('../../assets/dishes/chicken_curry.webp'),
  chicken_tikka: require('../../assets/dishes/chicken_tikka.webp'),
  chilli_chicken: require('../../assets/dishes/chilli_chicken.webp'),
  chilli_paneer: require('../../assets/dishes/chilli_paneer.webp'),
  chole: require('../../assets/dishes/chole.webp'),
  chole_bhature: require('../../assets/dishes/chole_bhature.webp'),
  coffee_cold: require('../../assets/dishes/coffee_cold.webp'),
  coffee_hot: require('../../assets/dishes/coffee_hot.webp'),
  dal_makhani: require('../../assets/dishes/dal_makhani.webp'),
  dal_tadka: require('../../assets/dishes/dal_tadka.webp'),
  dosa: require('../../assets/dishes/dosa.webp'),
  egg_curry: require('../../assets/dishes/egg_curry.webp'),
  fried_chicken: require('../../assets/dishes/fried_chicken.webp'),
  fried_rice: require('../../assets/dishes/fried_rice.webp'),
  fries: require('../../assets/dishes/fries.webp'),
  gulab_jamun: require('../../assets/dishes/gulab_jamun.webp'),
  halwa: require('../../assets/dishes/halwa.webp'),
  ice_cream: require('../../assets/dishes/ice_cream.webp'),
  idli: require('../../assets/dishes/idli.webp'),
  jalebi: require('../../assets/dishes/jalebi.webp'),
  juice: require('../../assets/dishes/juice.webp'),
  kebab: require('../../assets/dishes/kebab.webp'),
  kheer: require('../../assets/dishes/kheer.webp'),
  khichdi: require('../../assets/dishes/khichdi.webp'),
  lassi: require('../../assets/dishes/lassi.webp'),
  manchurian: require('../../assets/dishes/manchurian.webp'),
  milkshake: require('../../assets/dishes/milkshake.webp'),
  momos: require('../../assets/dishes/momos.webp'),
  mutton_curry: require('../../assets/dishes/mutton_curry.webp'),
  naan: require('../../assets/dishes/naan.webp'),
  noodles: require('../../assets/dishes/noodles.webp'),
  omelette: require('../../assets/dishes/omelette.webp'),
  pakora: require('../../assets/dishes/pakora.webp'),
  paneer_curry: require('../../assets/dishes/paneer_curry.webp'),
  paneer_tikka: require('../../assets/dishes/paneer_tikka.webp'),
  pani_puri: require('../../assets/dishes/pani_puri.webp'),
  paratha: require('../../assets/dishes/paratha.webp'),
  pasta: require('../../assets/dishes/pasta.webp'),
  pav_bhaji: require('../../assets/dishes/pav_bhaji.webp'),
  pizza: require('../../assets/dishes/pizza.webp'),
  poha: require('../../assets/dishes/poha.webp'),
  rajma: require('../../assets/dishes/rajma.webp'),
  rice: require('../../assets/dishes/rice.webp'),
  roll: require('../../assets/dishes/roll.webp'),
  roti: require('../../assets/dishes/roti.webp'),
  salad: require('../../assets/dishes/salad.webp'),
  samosa: require('../../assets/dishes/samosa.webp'),
  sandwich: require('../../assets/dishes/sandwich.webp'),
  seafood: require('../../assets/dishes/seafood.webp'),
  shawarma: require('../../assets/dishes/shawarma.webp'),
  soft_drink: require('../../assets/dishes/soft_drink.webp'),
  soup: require('../../assets/dishes/soup.webp'),
  spring_roll: require('../../assets/dishes/spring_roll.webp'),
  tandoori_chicken: require('../../assets/dishes/tandoori_chicken.webp'),
  tea: require('../../assets/dishes/tea.webp'),
  thali: require('../../assets/dishes/thali.webp'),
  vada: require('../../assets/dishes/vada.webp'),
  vada_pav: require('../../assets/dishes/vada_pav.webp'),
  veg_curry: require('../../assets/dishes/veg_curry.webp'),
};

/** The bundled photo for a dish category. */
export function dishImage(category: DishCategory): ImageSourcePropType {
  return DISH_IMAGES[category];
}
