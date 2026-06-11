select
    order_line_id,
    order_id,
    product_id,
    sku,
    product_title,
    cast(quantity as integer) as quantity,
    cast(unit_price as numeric(12, 2)) as unit_price,
    cast(quantity * unit_price as numeric(12, 2)) as gross_line_amount,
    cast(returned_quantity as integer) as returned_quantity,
    cast(returned_quantity * unit_price as numeric(12, 2)) as returned_line_amount,
    nullif(return_reason, '') as return_reason,
    returned_quantity > 0 as is_returned
from {{ ref('shopify_order_lines') }}
