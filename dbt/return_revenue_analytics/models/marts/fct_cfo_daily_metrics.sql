with date_spine as (
    select order_date as metric_date
    from {{ ref('stg_shopify_orders') }}

    union

    select payment_date as metric_date
    from {{ ref('stg_square_payments') }}

    union

    select refund_date as metric_date
    from {{ ref('stg_square_refunds') }}

    union

    select fee_date as metric_date
    from {{ ref('stg_square_fees') }}
),

shopify_daily as (
    select
        order_date as metric_date,
        count(*) as orders_count,
        count(distinct customer_id) as customers_count,
        sum(gross_sales_amount) as gross_sales_amount,
        sum(discount_amount) as discount_amount,
        sum(tax_amount) as tax_amount,
        sum(shipping_amount) as shipping_amount,
        sum(refund_amount) as shopify_refund_amount,
        sum(net_revenue_amount) as shopify_net_revenue_amount,
        count(*) filter (where is_returned) as returned_orders_count
    from {{ ref('stg_shopify_orders') }}
    group by 1
),

payment_daily as (
    select
        payment_date as metric_date,
        count(*) as payments_count,
        sum(payment_amount) as payment_amount
    from {{ ref('stg_square_payments') }}
    where payment_status = 'completed'
    group by 1
),

refund_daily as (
    select
        refund_date as metric_date,
        count(*) as refunds_count,
        sum(refund_amount) as square_refund_amount
    from {{ ref('stg_square_refunds') }}
    where refund_status = 'completed'
    group by 1
),

fee_daily as (
    select
        fee_date as metric_date,
        sum(fee_amount) as processing_fee_amount
    from {{ ref('stg_square_fees') }}
    where fee_status = 'completed'
    group by 1
)

select
    date_spine.metric_date,
    coalesce(shopify_daily.orders_count, 0) as orders_count,
    coalesce(shopify_daily.customers_count, 0) as customers_count,
    coalesce(payment_daily.payments_count, 0) as payments_count,
    coalesce(refund_daily.refunds_count, 0) as refunds_count,
    coalesce(shopify_daily.returned_orders_count, 0) as returned_orders_count,
    coalesce(shopify_daily.gross_sales_amount, 0) as gross_sales_amount,
    coalesce(shopify_daily.discount_amount, 0) as discount_amount,
    coalesce(shopify_daily.tax_amount, 0) as tax_amount,
    coalesce(shopify_daily.shipping_amount, 0) as shipping_amount,
    coalesce(shopify_daily.shopify_refund_amount, 0) as shopify_refund_amount,
    coalesce(refund_daily.square_refund_amount, 0) as square_refund_amount,
    coalesce(payment_daily.payment_amount, 0) as payment_amount,
    coalesce(fee_daily.processing_fee_amount, 0) as processing_fee_amount,
    coalesce(payment_daily.payment_amount, 0)
      - coalesce(refund_daily.square_refund_amount, 0)
      - coalesce(fee_daily.processing_fee_amount, 0) as cash_net_of_refunds_and_fees_amount,
    coalesce(shopify_daily.shopify_net_revenue_amount, 0) as shopify_net_revenue_amount,
    case
        when coalesce(shopify_daily.orders_count, 0) = 0 then 0
        else coalesce(shopify_daily.returned_orders_count, 0)::numeric
            / shopify_daily.orders_count
    end as returned_order_rate
from date_spine
left join shopify_daily using (metric_date)
left join payment_daily using (metric_date)
left join refund_daily using (metric_date)
left join fee_daily using (metric_date)
