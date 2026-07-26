# Phase 1 data contract

Every row carries synthetic provenance either directly or through its enclosing
dataset manifest.

## Observable raw tables

| Table | Grain |
|---|---|
| `dim_member` | one row per synthetic member |
| `dim_card_product` | one row per versioned product |
| `dim_benefit_catalog` | one row per product-benefit rule |
| `dim_mcc_map` | one row per MCC and synthetic merchant |
| `fact_card_holdings` | one row per member-product holding |
| `fact_benefit_enrollments` | one row per member-benefit enrollment state |
| `fact_transactions` | one purchase or linked refund |
| `fact_redemptions` | one benefit amount matched to one transaction |
| `fact_lounge_visits` | one observed lounge entry |
| `fact_protection_claims` | one filed protection claim |
| `fact_app_events` | one observable app interaction |
| `fact_nudges` | one treated or ghost-control campaign assignment |
| `fact_membership_events` | one observed future anniversary outcome |

## Evaluation-only ground truth

| Table | Prohibited training information |
|---|---|
| `member_latent` | archetype, engagement theta, true category weights |
| `entitlement_periods` | simulator probability and exact state |
| `lounge_expectations` | true Poisson intensity |
| `protection_events` | covered events that were never claimed |
| `nudge_effects` | individual counterfactual treatment effect |
| `churn_outcomes` | true hazard probability and data-generating components |

## Referential invariants

1. Every redemption references an existing transaction.
2. Every observed nudge outcome references an existing redemption.
3. Sum of redemptions never exceeds the period entitlement by more than one
   cent.
4. Control assignments have no `sent_ts`.
5. Ground-truth columns never appear in the observable namespace.