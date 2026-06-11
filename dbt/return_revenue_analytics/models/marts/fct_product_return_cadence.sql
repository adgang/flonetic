with line_returns as (
    select
        lines.product_id,
        lines.sku,
        lines.product_title,
        orders.order_id,
        orders.order_date,
        orders.returned_date,
        lines.quantity,
        lines.gross_line_amount,
        lines.returned_quantity,
        lines.returned_line_amount,
        lines.return_reason,
        case
            when lines.returned_quantity > 0 and orders.returned_date is not null
                then orders.returned_date - orders.order_date
        end as days_to_return
    from {{ ref('stg_shopify_order_lines') }} as lines
    inner join {{ ref('stg_shopify_orders') }} as orders
        on lines.order_id = orders.order_id
)

select
    product_id,
    sku,
    product_title,
    min(order_date) as first_order_date,
    max(order_date) as last_order_date,
    count(distinct order_id) as orders_count,
    sum(quantity) as units_sold,
    sum(gross_line_amount) as gross_sales_amount,
    sum(returned_quantity) as units_returned,
    sum(returned_line_amount) as returned_sales_amount,
    count(distinct order_id) filter (where returned_quantity > 0) as returned_orders_count,
    avg(days_to_return) as avg_days_to_return,
    min(days_to_return) as min_days_to_return,
    max(days_to_return) as max_days_to_return,
    case
        when sum(quantity) = 0 then 0
        else sum(returned_quantity)::numeric / sum(quantity)
    end as unit_return_rate,
    string_agg(distinct return_reason, ', ' order by return_reason)
        filter (where return_reason is not null) as return_reasons
from line_returns
group by 1, 2, 3
