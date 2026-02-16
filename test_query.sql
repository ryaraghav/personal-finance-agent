SELECT
    year,
    month,
    SUM(CASE WHEN amount < 0 THEN amount ELSE 0 END) as expenses,
    SUM(CASE WHEN amount > 0 THEN amount ELSE 0 END) as income
FROM my_df
GROUP BY year, month
ORDER BY year DESC, month DESC
LIMIT 6