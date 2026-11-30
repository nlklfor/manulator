// The 5 classes of a page and their values.
// The same file exists in all 3 services; keep them the same:
//   backend/app/classes.py
//   ml/app/classes.py
//   frontend/src/features/upload-manuscript/constants/classes.ts

// The 5 classes. Each one can only take the values of its list below.
// (The frontend writes document_type as documentType.)
export const CLASS_FIELDS = [
  "documentType",
  "century",
  "script",
  "language",
  "region",
] as const;

// Document type must be filled; the others may stay empty (= unknown)
export const REQUIRED_CLASSES: ClassName[] = ["documentType"];

// Document type
export const DOCUMENT_TYPES = [
  "Charter",
  "Register",
  "Letter",
  "Cartulary",
  "Chronicle",
  "Book",
  "Other",
];

// Script: the 12 script classes of CLaMM, the earlier regional scripts
// (Beneventan, Insular, Merovingian, Visigothic), and "Other"
export const SCRIPTS = [
  "Beneventan",
  "Caroline",
  "Cursiva",
  "Half-Uncial",
  "Humanistic",
  "Humanistic Cursive",
  "Hybrida",
  "Insular",
  "Merovingian",
  "Praegothica",
  "Semihybrida",
  "Semitextualis",
  "Southern Textualis",
  "Textualis",
  "Uncial",
  "Visigothic",
  "Other",
];

// Century: the range the medieval datasets cover (CLaMM from about 500, CATMuS to
// the 16th century)
export const CENTURIES = [
  "6th century",
  "7th century",
  "8th century",
  "9th century",
  "10th century",
  "11th century",
  "12th century",
  "13th century",
  "14th century",
  "15th century",
  "16th century",
];

// Language: the languages of the medieval regions below, and "Other"
export const LANGUAGES = [
  "Latin",
  "German",
  "English",
  "Italian",
  "French",
  "Castilian",
  "Catalan",
  "Occitan",
  "Portuguese",
  "Middle Dutch",
  "Old Norse",
  "Irish",
  "Welsh",
  "Czech",
  "Polish",
  "Other",
];

// Region: the medieval region where the manuscript was made,
// with the area of today in brackets
export const REGIONS = [
  "Île-de-France (Paris region, France)",
  "Picardy and Artois (Northern France)",
  "Champagne (Northeast France)",
  "Lorraine (Eastern France)",
  "Normandy (Northwest France)",
  "Brittany (Western France)",
  "Loire Valley (Central France)",
  "Burgundy (East-central France)",
  "Aquitaine (Southwest France)",
  "Occitania (Southern France)",
  "Low Countries (Netherlands, Belgium)",
  "Rhineland (Western Germany)",
  "Franconia (Central Germany)",
  "Swabia (Southwest Germany, Switzerland, Alsace)",
  "Bavaria (Southeast Germany, Austria, South Tyrol)",
  "Saxony (Northern and Eastern Germany)",
  "Bohemia (Czech Republic)",
  "Kingdom of Poland (Poland)",
  "Kingdom of Hungary (Hungary, Slovakia)",
  "Scandinavia (Denmark, Sweden, Norway, Iceland)",
  "Lombardy (Northwest Italy)",
  "Veneto (Northeast Italy)",
  "Tuscany (Central Italy)",
  "Papal States (Rome, Central Italy)",
  "Kingdom of Sicily (Southern Italy, Sicily)",
  "Castile and León (Central and Northwest Spain)",
  "Navarre (Northern Spain)",
  "Aragon (Northeast Spain)",
  "Catalonia (Northeast Spain)",
  "Kingdom of Portugal (Portugal)",
  "al-Andalus (Southern Spain)",
  "Kingdom of England (England)",
  "Wales (Wales)",
  "Kingdom of Scotland (Scotland)",
  "Ireland (Ireland)",
  "Outremer (Crusader states in the Levant and Cyprus)",
  "Other",
];

// The values of each class, by name
export const CLASS_VALUES: Record<ClassName, string[]> = {
  documentType: DOCUMENT_TYPES,
  century: CENTURIES,
  script: SCRIPTS,
  language: LANGUAGES,
  region: REGIONS,
};

export type ClassName = (typeof CLASS_FIELDS)[number];
