/**
 * Dish categories for invoice item names, and the bundled photo for each category.
 *
 * `dishCategory` reads an item's raw invoice name ("Chicken Dum Biryani (Half)") and returns a
 * category ("biryani") by ordered keyword rules: the first rule with a matching phrase wins.
 * Charges, fees and taxes, known look-alikes with no fitting photo, and any name no rule knows
 * return null: the caller shows its neutral fallback. A wrong photo is worse than none, so a
 * rule names exactly what its photo shows rather than guessing.
 *
 * Rule order carries the meaning:
 * - charge lines and look-alikes are rejected before any dish rule runs;
 * - a dish that names its form wins over the protein inside it ("Chicken Momos" is momos,
 *   "Paneer Tikka Pizza" is pizza), so containers and named dishes come before the generic
 *   protein rules ("paneer", "chicken", "mutton") near the end;
 * - cold drinks come before desserts ("Brownie Shake" is a shake), and desserts before tea, hot
 *   coffee, dal and rice ("Coffee Cake", "Green Tea Ice Cream", "Moong Dal Halwa", "Rice Kheer").
 *   Phrases that only name a drink come before desserts too ("Brownie Latte");
 * - a combo maps to its highest-priority rule, not to the dish named first: "Butter Naan with
 *   Paneer Butter Masala" is paneer_curry, because named curries come before breads;
 * - a form with no fitting photo stops with null instead of falling through to a later rule (a
 *   kebab that names no meat: "Moong Dal Seekh Kebab" is not a dal);
 * - a longer phrase always comes before a shorter one it contains ("paneer tikka masala" before
 *   "paneer tikka" before "paneer"); the tests fail on any phrase an earlier one shadows.
 *
 * The rule that matches may still give no photo; no later rule is tried then:
 * - meat, fish and egg photos are for names that say so ("chicken tikka", not a bare "tikka"),
 *   and never for a name with a vegetarian marker ("veg", "paneer", "soya", "hara bhara", ...);
 * - photos of a vegetarian dish are never for a name that says meat, fish or egg ("Dal Gosht");
 * - three dishes made with or without meat have a photo that shows meat (`MEAT_IN_PHOTO`): it is
 *   for names that say meat or fish;
 * - on two photos one cannot tell (`MAYBE_MEAT_IN_PHOTO`): they are never for a vegetarian name.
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

/**
 * Dishes that a dish rule would otherwise match to the wrong photo, with no fitting category of
 * their own ("Cinnamon Roll" is not a kathi roll, "French Toast" not a sandwich).
 */
export const LOOK_ALIKE_PHRASES = ['cinnamon roll', 'french toast', 'mousse'] as const;

/**
 * Words that mark a vegetarian dish. A name holding one never maps to a non-vegetarian category
 * ("Veg Seekh Kebab", "Soya Keema"); "non veg" is not a marker.
 */
export const VEG_MARKER_PHRASES = [
  'veg',
  'veggie',
  'vegetable',
  'paneer',
  'soya',
  'soy',
  'tofu',
  'mushroom',
  'chaap',
  'hara bhara',
  'dahi',
  'aloo',
  'corn',
  'gobi',
  'chana',
  'rajma',
  'jackfruit',
  'kathal',
  'beetroot',
  'palak',
  'dal',
  'daal',
  'moong',
  'lauki',
  'methi',
  'makai',
  'subz',
  'sabz',
  'sabzi',
] as const;

/** A rule with a null category stops matching: names in that form get no photo. */
type DishRule = { readonly category: string | null; readonly phrases: readonly string[] };

const DISH_RULES = [
  // Dishes named after another dish's form, caught before that rule.
  { category: 'ice_cream', phrases: ['ice cream sandwich'] },
  { category: 'cake', phrases: ['swiss roll'] },

  // Dishes that name their form: they win over any protein or bread they mention.
  { category: 'biryani', phrases: ['biryani', 'biriyani', 'briyani'] },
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

  // Cold drinks, before desserts: "Cold Coffee with Ice Cream" is a coffee, "Brownie Shake" a
  // shake. Juices come before soft drinks ("Fresh Lime Soda").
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

  // Phrases that only name a drink, before desserts: "Brownie Latte" is a coffee. The other coffee
  // words also name a flavour ("Coffee Cake", "Espresso Brownie"), so they come after.
  { category: 'tea', phrases: ['chai latte', 'tea latte'] },
  { category: 'coffee_hot', phrases: ['latte', 'coffee with', 'cappuccino with'] },

  // Desserts, before tea and hot coffee ("Mocha Cake", "Coffee Kulfi", "Green Tea Ice Cream")
  // and before dal and rice ("Moong Dal Halwa", "Rice Kheer").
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

  // Tea and hot coffee, after desserts and soft drinks ("Iced Tea").
  { category: 'tea', phrases: ['tea', 'chai'] },
  {
    category: 'coffee_hot',
    phrases: ['coffee', 'mocha', 'cappuccino', 'espresso', 'americano', 'macchiato'],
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
  // The pakora photo is vegetable fritters; chicken and fish pakoras are shown as what they are.
  { category: 'fried_chicken', phrases: ['chicken pakora', 'chicken pakoda'] },
  { category: 'seafood', phrases: ['fish pakora', 'fish pakoda', 'prawn pakora'] },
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
  // The gobi manchurian photo is vegetarian; chicken manchurian looks like chilli chicken.
  {
    category: 'chilli_chicken',
    phrases: ['chilli chicken', 'chili chicken', 'dragon chicken', 'chicken manchurian'],
  },
  { category: 'manchurian', phrases: ['manchurian'] },
  {
    category: 'paneer_tikka',
    phrases: ['paneer tikka', 'paneer malai tikka', 'paneer kebab', 'paneer kabab'],
  },
  {
    category: 'tandoori_chicken',
    phrases: ['tandoori chicken', 'chicken tandoori', 'tangdi', 'tangri'],
  },
  // Only chicken: a bare "tikka" may be fish, mutton, soya or mushroom.
  {
    category: 'chicken_tikka',
    phrases: ['chicken tikka', 'murgh tikka', 'chicken malai tikka', 'murgh malai tikka'],
  },
  // The photo is a meat seekh, so it is shown only for kebabs that name chicken or mutton.
  {
    category: 'kebab',
    phrases: [
      'chicken kebab',
      'chicken kabab',
      'mutton kebab',
      'mutton kabab',
      'murgh kebab',
      'murgh kabab',
      'chicken seekh',
      'murgh seekh',
      'mutton seekh',
      'lamb seekh',
    ],
  },
  { category: 'seafood', phrases: ['fish kebab', 'fish kabab', 'fish seekh', 'prawn kebab'] },
  // Any other kebab gets no photo: a bare "Seekh Kebab" or "Galouti" may be vegetarian, and the
  // rules below would show a dal or a curry for "Moong Dal Seekh Kebab" or "Aloo Shami Kebab".
  { category: null, phrases: ['kebab', 'kabab', 'seekh', 'galouti', 'shami'] },
  {
    category: 'fried_chicken',
    phrases: [
      'fried chicken',
      'chicken wing',
      'chicken 65',
      'chicken lollipop',
      'popcorn chicken',
      'chicken popcorn',
      'chicken nugget',
      'chicken strip',
      'crispy chicken',
    ],
  },
  { category: 'fries', phrases: ['fries'] },
  // Before chole: "Chana Dal" is a dal, not chickpeas.
  { category: 'dal_tadka', phrases: ['chana dal', 'chana daal'] },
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
  {
    category: 'omelette',
    phrases: ['omelette', 'omelet', 'omlette', 'egg bhurji', 'anda bhurji'],
  },
  { category: 'egg_curry', phrases: ['egg curry', 'anda curry', 'egg masala', 'egg', 'anda'] },
  {
    category: 'mutton_curry',
    phrases: ['mutton', 'lamb', 'gosht', 'rogan josh', 'nalli', 'nihari', 'laal maas'],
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
export type DishCategory = NonNullable<(typeof DISH_RULES)[number]['category']>;

/** Every category, once each, in rule order. */
export const DISH_CATEGORIES: readonly DishCategory[] = [
  ...new Set(DISH_RULES.flatMap((rule) => (rule.category === null ? [] : [rule.category]))),
];

/** Categories whose photo shows meat, fish or egg: never shown for a vegetarian name. */
export const NON_VEG_CATEGORIES: ReadonlySet<DishCategory> = new Set<DishCategory>([
  'butter_chicken',
  'chicken_curry',
  'chicken_tikka',
  'chilli_chicken',
  'fried_chicken',
  'tandoori_chicken',
  'kebab',
  'mutton_curry',
  'seafood',
  'egg_curry',
  'omelette',
]);

/** Categories whose photo shows a vegetarian dish: never shown for a name that says meat. */
const VEG_CATEGORIES: ReadonlySet<DishCategory> = new Set<DishCategory>([
  'chilli_paneer',
  'chole',
  'dal_makhani',
  'dal_tadka',
  'manchurian',
  'pakora',
  'paneer_curry',
  'paneer_tikka',
  'rajma',
  'veg_curry',
]);

/**
 * Dishes made with or without meat whose photo shows it: chicken in the roll, mince in the pasta,
 * fried fish on the thali.
 */
const MEAT_IN_PHOTO: ReadonlySet<DishCategory> = new Set<DishCategory>(['pasta', 'roll', 'thali']);

/** Photos on which one cannot tell what is in the patty, or among the noodles. */
const MAYBE_MEAT_IN_PHOTO: ReadonlySet<DishCategory> = new Set<DishCategory>(['burger', 'noodles']);

const EGG_CATEGORIES: ReadonlySet<DishCategory> = new Set<DishCategory>(['egg_curry', 'omelette']);

/** Every dish phrase with its category (null: no photo), in the order they are tried. */
export const DISH_RULE_PHRASES: readonly { phrase: string; category: DishCategory | null }[] =
  DISH_RULES.flatMap((rule) => rule.phrases.map((phrase) => ({ phrase, category: rule.category })));

/**
 * A whole-word pattern for a phrase, allowing a plural ending on its last word. Phrases hold
 * only letters, digits and single spaces (the tests check), so nothing needs escaping.
 */
function wholeWords(phrase: string): RegExp {
  return new RegExp(`(?:^| )${phrase}(?:es|s)?(?= |$)`);
}

const NO_PHOTO_PATTERNS = [...NOT_A_DISH_PHRASES, ...LOOK_ALIKE_PHRASES].map(wholeWords);
const VEG_MARKER_PATTERNS = VEG_MARKER_PHRASES.map(wholeWords);
/** "Non veg" names a non-vegetarian dish, so its "veg" is not a marker. */
const NON_VEG_WORDS = /(?:^| )non veg(?= |$)/;
const DISH_MATCHERS = DISH_RULE_PHRASES.map(({ phrase, category }) => ({
  pattern: wholeWords(phrase),
  category,
}));

const NON_VEG_MATCHERS = DISH_MATCHERS.filter(
  ({ category }) => category !== null && NON_VEG_CATEGORIES.has(category),
);
const MEAT_MATCHERS = NON_VEG_MATCHERS.filter(
  ({ category }) => category !== null && !EGG_CATEGORIES.has(category),
);

/** Combining accents (U+0300 to U+036F), left behind by NFKD: "Crème" becomes "Creme". */
const COMBINING_MARKS = /[\u0300-\u036f]/g;

/**
 * The name the rules match against: accents folded, case-folded, bracketed and parenthesised
 * size or portion text dropped ("(Half)", "[2 pieces]"), "&" read as "and", and every run of
 * anything but letters and digits collapsed to one space.
 */
export function normaliseDishName(rawName: string): string {
  return rawName
    .normalize('NFKD')
    .replace(COMBINING_MARKS, '')
    .toLowerCase()
    .replace(/\([^)]*\)|\[[^\]]*\]|\{[^}]*\}/g, ' ')
    .replace(/&/g, ' and ')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

const isVegetarian = (name: string): boolean => {
  const withoutNonVeg = name.replace(NON_VEG_WORDS, ' ');
  return VEG_MARKER_PATTERNS.some((pattern) => pattern.test(withoutNonVeg));
};
const names = (name: string, matchers: typeof DISH_MATCHERS): boolean =>
  NON_VEG_WORDS.test(name) || matchers.some(({ pattern }) => pattern.test(name));

/** Whether the category's photo may stand for the name: a wrong photo is worse than none. */
function photoFits(category: DishCategory, name: string): boolean {
  if (NON_VEG_CATEGORIES.has(category) || MAYBE_MEAT_IN_PHOTO.has(category)) {
    return !isVegetarian(name);
  }
  if (VEG_CATEGORIES.has(category)) return !names(name, NON_VEG_MATCHERS);
  if (MEAT_IN_PHOTO.has(category)) return names(name, MEAT_MATCHERS);
  return true;
}

/**
 * The category of an invoice item name, or null for a charge line, a look-alike, a name no rule
 * knows, or one whose category has no photo that fits it.
 */
export function dishCategory(rawName: string): DishCategory | null {
  const name = normaliseDishName(rawName);
  if (name === '' || NO_PHOTO_PATTERNS.some((pattern) => pattern.test(name))) {
    return null;
  }
  const category = DISH_MATCHERS.find(({ pattern }) => pattern.test(name))?.category ?? null;
  return category !== null && photoFits(category, name) ? category : null;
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

/** The bundled photo for a dish category, for an `Image` as for Skia: Metro makes each a number. */
export function dishImage(category: DishCategory): number {
  return DISH_IMAGES[category] as number;
}
