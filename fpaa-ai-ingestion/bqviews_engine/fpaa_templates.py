# bqviews_engine/fpaa_templates.py

BUDGET_VARIANCE_TEMPLATE = """
WITH 
actuals AS (
    SELECT 
        DATE_TRUNC({exp_date}, MONTH) as month_period,
        {exp_location} as location,
        {exp_finance_line} as finance_line,
        {exp_subtype} as finance_line_subtype,
        SUM({exp_amount}) as actual_amount
    FROM `{project_id}.{dataset_id}.{expenses_table}`
    GROUP BY 1, 2, 3, 4
),
budgets AS (
    SELECT 
        DATE_TRUNC({fcst_date}, MONTH) as month_period,
        {fcst_location} as location,
        {fcst_finance_line} as finance_line,
        {fcst_subtype} as finance_line_subtype,
        SUM({fcst_amount}) as forecast_amount
    FROM `{project_id}.{dataset_id}.{forecast_table}`
    GROUP BY 1, 2, 3, 4
)
SELECT 
    COALESCE(e.month_period, f.month_period) as Month,
    COALESCE(e.location, f.location) as Location,
    COALESCE(e.finance_line, f.finance_line) as Finance_Line,
    COALESCE(e.finance_line_subtype, f.finance_line_subtype) as Subtype,
    COALESCE(e.actual_amount, 0) as Actual_Amount,
    COALESCE(f.forecast_amount, 0) as Forecast_Amount,
    (COALESCE(e.actual_amount, 0) - COALESCE(f.forecast_amount, 0)) as Variance_Amount,
    CASE 
        WHEN COALESCE(f.forecast_amount, 0) = 0 THEN NULL
        ELSE (COALESCE(e.actual_amount, 0) - COALESCE(f.forecast_amount, 0)) / f.forecast_amount 
    END as Variance_Percent
FROM actuals e
FULL OUTER JOIN budgets f
    ON e.month_period = f.month_period 
    AND e.location = f.location 
    AND e.finance_line = f.finance_line
    AND COALESCE(e.finance_line_subtype, 'Mix') = COALESCE(f.finance_line_subtype, 'Mix')
"""

MASTER_PNL_TEMPLATE = """
WITH 
pos_agg AS (
    SELECT 
        DATE_TRUNC(DATE({pos_date}), MONTH) as month,
        {pos_location} as location,
        SUM({pos_revenue}) as revenue
    FROM `{project_id}.{dataset_id}.{pos_table}`
    GROUP BY 1, 2
),
exp_agg AS (
    SELECT 
        DATE_TRUNC({exp_date}, MONTH) as month,
        {exp_location} as location,
        SUM({exp_amount}) as total_expense_act,
        SUM(CASE WHEN {exp_finance_line} = 'COGS' THEN {exp_amount} ELSE 0 END) as cogs_act,
        SUM(CASE WHEN {exp_finance_line} != 'COGS' THEN {exp_amount} ELSE 0 END) as opex_act
    FROM `{project_id}.{dataset_id}.{expenses_table}`
    GROUP BY 1, 2
),
fcst_agg AS (
    SELECT 
        DATE_TRUNC({fcst_date}, MONTH) as month,
        {fcst_location} as location,
        SUM({fcst_amount}) as total_expense_fcst,
        SUM(CASE WHEN {fcst_finance_line} = 'COGS' THEN {fcst_amount} ELSE 0 END) as cogs_fcst,
        SUM(CASE WHEN {fcst_finance_line} != 'COGS' THEN {fcst_amount} ELSE 0 END) as opex_fcst
    FROM `{project_id}.{dataset_id}.{forecast_table}`
    GROUP BY 1, 2
)
SELECT 
    COALESCE(p.month, e.month, f.month) as Month,
    COALESCE(p.location, e.location, f.location) as Location,
    COALESCE(p.revenue, 0) as Revenue,
    COALESCE(e.cogs_act, 0) as COGS_Actual,
    COALESCE(e.opex_act, 0) as OPEX_Actual,
    (COALESCE(p.revenue, 0) - COALESCE(e.cogs_act, 0)) as Gross_Profit,
    (COALESCE(p.revenue, 0) - COALESCE(e.cogs_act, 0) - COALESCE(e.opex_act, 0)) as Operating_Profit,
    (COALESCE(p.revenue, 0) - COALESCE(e.total_expense_act, 0)) as Net_Profit,
    (COALESCE(e.cogs_act, 0) - COALESCE(f.cogs_fcst, 0)) as COGS_Variance,
    (COALESCE(e.opex_act, 0) - COALESCE(f.opex_fcst, 0)) as OPEX_Variance
FROM pos_agg p
FULL OUTER JOIN exp_agg e ON p.month = e.month AND p.location = e.location
FULL OUTER JOIN fcst_agg f ON COALESCE(p.month, e.month) = f.month AND COALESCE(p.location, e.location) = f.location
"""

PRODUCT_MIX_TEMPLATE = """
SELECT 
    DATE_TRUNC(DATE({pos_date}), MONTH) as Month,
    {pos_location} as Location,
    {pos_product_sku} as product_sku,

    ANY_VALUE({pos_product_desc}) as product_description,
    
    SUM({pos_quantity}) as Quantity_Sold,
    SUM({pos_revenue}) as Revenue_Generated, 
    
    AVG({pos_unit_price}) as Menu_Price,  
    SAFE_DIVIDE(SUM({pos_revenue}), SUM({pos_quantity})) as Avg_Effective_Price 
    
FROM `{project_id}.{dataset_id}.{pos_table}`
GROUP BY 1, 2, 3
"""

DAILY_SALES_TEMPLATE = """
SELECT 
    DATE({pos_date}) as Sales_Date,
    FORMAT_DATE('%A', DATE({pos_date})) as Day_Name,
    {pos_location} as Location,
    
    COUNT(DISTINCT {pos_transaction_id}) as Transaction_Count, 
    SUM({pos_quantity}) as Items_Sold, 
    
    SUM({pos_revenue}) as Total_Revenue,
    SUM({pos_discount}) as Total_Discounts,
    
    SAFE_DIVIDE(SUM({pos_revenue}), COUNT(DISTINCT {pos_transaction_id})) as Avg_Ticket_Size,
    SAFE_DIVIDE(SUM({pos_quantity}), COUNT(DISTINCT {pos_transaction_id})) as Units_Per_Transaction

FROM `{project_id}.{dataset_id}.{pos_table}`
GROUP BY 1, 2, 3
"""