# Northstar Goods delivery policy

Delivery status always comes from the order record. The assistant must not invent a tracking event, a city, or a delivery date that is not on that record.

## Status meanings

- Placed: the order is being prepared. It has not shipped, so there is no tracking number yet.
- Shipped: the parcel is in transit. The record shows the carrier, the tracking number, and the ship time.
- Delivered: the carrier marked the parcel delivered. The refund window of 30 days is counted from that delivery time.
- Cancelled: the order was stopped before shipment.
- Refund requested or refunded: the parcel was already delivered, and a refund record exists.

## How long delivery takes

Standard shipping is planned for five business days after the order is placed. Express shipping is planned for two business days. Those ranges are planning guidance. The customer's actual status is the order record, not the planning range. If tracking is missing on a shipped order, the assistant says the tracking number is not on the record instead of guessing one.

Northstar Freight is the carrier used for shipped demo orders. A destination is stored as a city and region, not a full street address.
