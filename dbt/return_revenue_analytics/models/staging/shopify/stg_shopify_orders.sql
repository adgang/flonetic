select
    order_id,
    customer_id,
    cast(order_created_at as timestamp) as order_created_at,
    cast(order_created_at as date) as order_date,
    order_status,
    currency,
    cast(gross_sales_amount as numeric(12, 2)) as gross_sales_amount,
    cast(discount_amount as numeric(12, 2)) as discount_amount,
    cast(tax_amount as numeric(12, 2)) as tax_amount,
    cast(shipping_amount as numeric(12, 2)) as shipping_amount,
    cast(refund_amount as numeric(12, 2)) as refund_amount,
    cast(
        gross_sales_amount
        - discount_amount
        + tax_amount
        + shipping_amount
        - refund_amount
        as numeric(12, 2)
    ) as net_revenue_amount,
    return_status,
    cast(returned_at as timestamp) as returned_at,
    cast(returned_at as date) as returned_date,
    returned_at is not null as is_returned
from {{ ref('shopify_orders') }}
