select
    transaction_id as refund_id,
    related_payment_id as payment_id,
    order_id,
    cast(created_at as timestamp) as refunded_at,
    cast(created_at as date) as refund_date,
    currency,
    -- Square refund rows are positive in the demo seed; marts subtract them where needed.
    cast(amount as numeric(12, 2)) as refund_amount,
    payment_status as refund_status
from {{ ref('square_transactions') }}
where transaction_type = 'refund'
