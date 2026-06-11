select
    transaction_id as payment_id,
    order_id,
    cast(created_at as timestamp) as paid_at,
    cast(created_at as date) as payment_date,
    currency,
    cast(amount as numeric(12, 2)) as payment_amount,
    cast(fee_amount as numeric(12, 2)) as processing_fee_amount,
    payment_status
from {{ ref('square_transactions') }}
where transaction_type = 'payment'
