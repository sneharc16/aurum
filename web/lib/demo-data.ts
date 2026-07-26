import {
  Hotel,
  MonitorPlay,
  Utensils,
  type LucideIcon,
} from "lucide-react";

export type Benefit = {
  id: string;
  name: string;
  remaining: number;
  days: number;
  pRedeem: number;
  description: string;
  Icon: LucideIcon;
};

export const member = {
  id: "M00000427",
  name: "Priya",
  product: "Platinum-tier",
  fee: 895,
  realized: 546,
  unrealized: 283,
  daysToAnniversary: 74,
};

export const benefits: Benefit[] = [
  {
    id: "DINING",
    name: "Quarterly dining credit",
    remaining: 100,
    days: 6,
    pRedeem: 0.24,
    description: "Pay at an eligible dining partner with this card.",
    Icon: Utensils,
  },
  {
    id: "HOTEL_CREDIT",
    name: "Prepaid hotel credit",
    remaining: 150,
    days: 16,
    pRedeem: 0.36,
    description: "Book an eligible prepaid hotel through the travel portal.",
    Icon: Hotel,
  },
  {
    id: "DIGITAL_ENT",
    name: "Digital entertainment credit",
    remaining: 25,
    days: 6,
    pRedeem: 0.24,
    description: "Use this card for an eligible digital subscription.",
    Icon: MonitorPlay,
  },
];

export const protections = [
  {
    name: "Purchase protection",
    value: 118,
    coveredUntil: "Sep 18",
  },
  {
    name: "Return protection",
    value: 62,
    coveredUntil: "Sep 18",
  },
  {
    name: "Trip-delay protection",
    value: 24,
    coveredUntil: "Dec 31",
  },
];
