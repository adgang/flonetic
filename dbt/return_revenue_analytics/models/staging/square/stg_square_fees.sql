select
    transaction_id as fee_id,
    related_payment_id as payment_id,
    order_id,
    cast(created_at as timestamp) as fee_recorded_at,
    cast(created_at as date) as fee_date,
    currency,
    -- Fee-only rows and payment rows both carry fee_amount in this demo extract.
    cast(fee_amount as numeric(12, 2)) as fee_amount,
    payment_status as fee_status
from {{ ref('square_transactions') }}
where transaction_type in ('payment', 'fee')
  and fee_amount <> 0
