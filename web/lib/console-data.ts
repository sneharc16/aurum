export const waterfall = [
  { name: "Entitled", amount: 12.84, fill: "#00175A" },
  { name: "Redeemed", amount: 7.91, fill: "#007D6E" },
  { name: "Structural", amount: 1.18, fill: "#B00020" },
  { name: "Behavioral", amount: 2.64, fill: "#C9A227" },
  { name: "At risk", amount: 1.11, fill: "#C9A227" },
];

export const rvrDistribution = [
  { band: "<0.55", members: 3920, churn: 0.31 },
  { band: "0.55–0.99", members: 6810, churn: 0.17 },
  { band: "1.00–1.39", members: 5240, churn: 0.08 },
  { band: "≥1.40", members: 3010, churn: 0.04 },
];

export const benefits = [
  { id: "DINING", name: "Dining credits", entitled: 2.24, redeemed: 1.37, breakage: 0.308, structural: 0.28, roi: 1.92, verdict: "REDESIGN" },
  { id: "DIGITAL_ENT", name: "Digital entertainment", entitled: 1.42, redeemed: 0.71, breakage: 0.394, structural: 0.23, roi: 1.61, verdict: "REDESIGN" },
  { id: "AIR_CREDIT", name: "Airline credit", entitled: 2.86, redeemed: 2.03, breakage: 0.234, structural: 0.19, roi: 2.34, verdict: "EARNING ITS PLACE" },
  { id: "HOTEL_CREDIT", name: "Prepaid hotel credit", entitled: 2.31, redeemed: 1.56, breakage: 0.242, structural: 0.09, roi: 2.08, verdict: "EARNING ITS PLACE" },
  { id: "CLEAR_CREDIT", name: "Expedited security", entitled: 1.69, redeemed: 0.87, breakage: 0.391, structural: 0.39, roi: 1.48, verdict: "REDESIGN" },
  { id: "RETAIL_LUX", name: "Retail credit", entitled: 1.12, redeemed: 0.61, breakage: 0.295, structural: 0, roi: 1.12, verdict: "REVIEW" },
];

export const qini = [
  { target: 0, model: 0, random: 0 },
  { target: 10, model: 23.4, random: 4.8 },
  { target: 20, model: 38.1, random: 9.6 },
  { target: 30, model: 46.7, random: 14.4 },
  { target: 40, model: 50.2, random: 19.2 },
  { target: 50, model: 51.8, random: 24 },
  { target: 60, model: 50.9, random: 28.8 },
  { target: 70, model: 47.2, random: 33.6 },
  { target: 80, model: 43.1, random: 38.4 },
  { target: 90, model: 44.2, random: 43.2 },
  { target: 100, model: 48, random: 48 },
];

export const valueFitQueue = [
  { member: "M00001842", product: "PLAT", rvr: 0.38, churn: 0.71, action: "DOWNGRADE_SAVE", fit: "GOLD" },
  { member: "M00004109", product: "GOLD", rvr: 1.64, churn: 0.05, action: "UPGRADE_OFFER", fit: "PLAT" },
  { member: "M00002731", product: "PLAT", rvr: 0.82, churn: 0.28, action: "ENROLL_NOW", fit: "PLAT" },
  { member: "M00000988", product: "GREEN", rvr: 0.76, churn: 0.22, action: "NUDGE", fit: "GREEN" },
];
