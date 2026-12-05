
import json
import pandas as pd
from django.shortcuts import render
import uuid
from pathlib import Path
from decimal import Decimal
from .models import DatasetAnalysis
from django.shortcuts import get_object_or_404, redirect

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from langchain_community.vectorstores import FAISS

from .rag_service import (
    build_vector_store,
    generate_rag_answer,
    get_embeddings
)


def home(request):
    context = {}

    if request.method == "POST" and request.FILES.get("file"):
        uploaded_file = request.FILES["file"]
        original_file_name = uploaded_file.name
        max_upload_size = getattr(
            settings,
            "MAX_DATASET_UPLOAD_SIZE",
            10 * 1024 * 1024,
        )

        if uploaded_file.size > max_upload_size:
            context["error"] = (
                "The uploaded file is too large. "
                f"Maximum size is {max_upload_size // (1024 * 1024)} MB."
            )
            return render(request, "dashboard/home.html", context)

        try:
            # ---------------------------------
            # READ CSV OR EXCEL FILE
            # ---------------------------------
            file_name = uploaded_file.name.lower()

            if file_name.endswith(".csv"):
                df = pd.read_csv(uploaded_file)
            elif file_name.endswith((".xlsx", ".xls")):
                df = pd.read_excel(uploaded_file)
            else:
                context["error"] = "Please upload a CSV or Excel file."
                return render(request, "dashboard/home.html", context)

            # Clean column names
            df.columns = df.columns.astype(str).str.strip()
            # ---------------------------------
            # SAVE DATASET FOR ASK YOUR DATA API
            # ---------------------------------

            dataset_id = uuid.uuid4().hex

            dataset_folder = Path(settings.BASE_DIR) / "user_datasets"
            dataset_folder.mkdir(parents=True, exist_ok=True)

            dataset_file = dataset_folder / f"{dataset_id}.json"

            df.to_json(
                dataset_file,
                orient="records",
                date_format="iso"
            )

            request.session["ask_dataset_id"] = dataset_id
            # ---------------------------------
            # DATA FOR ASK YOUR DATA FEATURE
            # ---------------------------------
            context["ask_dataset_data"] = json.loads(
                df.to_json(orient="records", date_format="iso")
            )

            # ---------------------------------
            # BASIC DATASET INFORMATION
            # ---------------------------------
            context["rows"] = len(df)
            context["columns"] = len(df.columns)
            context["column_names"] = df.columns.tolist()

            context["preview"] = df.head(5).to_html(
                classes="table table-striped table-bordered table-sm",
                index=False,
                na_rep="NaN"
            )

            # ---------------------------------
            # DATA QUALITY ANALYSIS
            # ---------------------------------
            missing_counts = df.isnull().sum()

            # Keep only columns that actually have missing values
            missing_values = {
                str(column): int(count)
                for column, count in missing_counts.items()
                if count > 0
            }

            total_missing = int(missing_counts.sum())
            duplicates = int(df.duplicated().sum())

            # Send both names to support existing template versions
            context["missing_values"] = missing_values
            context["missing"] = [
                {"column": column, "count": count}
                for column, count in missing_values.items()
            ]
            context["total_missing"] = total_missing
            context["duplicates"] = duplicates

            # ---------------------------------
            # IDENTIFY NUMERICAL COLUMNS
            # ---------------------------------
            all_numeric_columns = df.select_dtypes(
                include="number"
            ).columns.tolist()

            # Exclude ID columns from analytical calculations
            numeric_columns = [
                column for column in all_numeric_columns
                if not column.lower().strip()
                .replace("_", "")
                .replace("-", "")
                .replace(" ", "")
                .endswith("id")
            ]

            context["numeric_columns"] = numeric_columns
            context["numeric_cols"] = numeric_columns

            # ---------------------------------
            # NUMERICAL SUMMARY
            # ---------------------------------
            if numeric_columns:
                summary = df[numeric_columns].describe().round(2)

                context["summary"] = summary.to_html(
                    classes="table table-striped table-bordered table-sm",
                    na_rep="NaN"
                )
            else:
                context["summary"] = (
                    "<p>No analytical numerical columns found.</p>"
                )

            # ---------------------------------
            # FIND BUSINESS COLUMNS
            # ---------------------------------
            def find_column(possible_names):
                normalized_names = [
                    name.lower().strip().replace(" ", "_")
                    for name in possible_names
                ]

                for column in df.columns:
                    normalized_column = (
                        column.lower().strip().replace(" ", "_")
                    )

                    if normalized_column in normalized_names:
                        return column

                return None

            sales_col = find_column([
                "sales",
                "revenue",
                "total_sales"
            ])

            profit_col = find_column([
                "profit",
                "total_profit"
            ])

            product_col = find_column([
                "product",
                "product_name"
            ])

            category_col = find_column([
                "category",
                "product_category"
            ])

            region_col = find_column([
                "region",
                "sales_region"
            ])

            # Convert sales and profit to numeric safely
            sales = (
                pd.to_numeric(df[sales_col], errors="coerce")
                if sales_col else None
            )

            profit = (
                pd.to_numeric(df[profit_col], errors="coerce")
                if profit_col else None
            )

            # ---------------------------------
            # MONTHLY SALES AND PROFIT TRENDS
            # ---------------------------------

            date_col = find_column([
                "order_date",
                "date",
                "transaction_date",
                "sales_date",
                "invoice_date",
                "purchase_date"
            ])

            monthly_labels = []
            monthly_sales = []
            monthly_profit = []

            if date_col and (sales is not None or profit is not None):

                trend_df = pd.DataFrame()

                trend_df["date"] = pd.to_datetime(
                    df[date_col],
                    errors="coerce"
                )

                if sales is not None:
                    trend_df["sales"] = sales

                if profit is not None:
                    trend_df["profit"] = profit

                trend_df = trend_df.dropna(subset=["date"])

                if not trend_df.empty:

                    trend_df["month"] = (
                        trend_df["date"].dt.to_period("M").astype(str)
                    )

                    monthly_totals = (
                        trend_df.groupby("month")
                        .sum(numeric_only=True)
                        .sort_index()
                    )

                    monthly_labels = monthly_totals.index.tolist()

                    if "sales" in monthly_totals.columns:
                        monthly_sales = [
                            round(float(value), 2)
                            for value in monthly_totals["sales"].tolist()
                        ]

                    if "profit" in monthly_totals.columns:
                        monthly_profit = [
                            round(float(value), 2)
                            for value in monthly_totals["profit"].tolist()
                        ]

            context["monthly_trend_labels"] = monthly_labels
            context["monthly_sales_trend"] = monthly_sales
            context["monthly_profit_trend"] = monthly_profit
            context["has_monthly_trends"] = bool(monthly_labels)
            context["date_column"] = date_col

            # ---------------------------------
            # MONTH-OVER-MONTH GROWTH ANALYSIS
            # ---------------------------------

            monthly_growth_data = []

            for i, month in enumerate(monthly_labels):

                sales_value = (
                    monthly_sales[i]
                    if i < len(monthly_sales)
                    else None
                )

                profit_value = (
                    monthly_profit[i]
                    if i < len(monthly_profit)
                    else None
                )

                sales_growth = None
                profit_growth = None

                # Calculate sales growth
                if i > 0 and sales_value is not None:

                    previous_sales = monthly_sales[i - 1]

                    if previous_sales != 0:
                        sales_growth = round(
                            ((sales_value - previous_sales) / abs(previous_sales)) * 100,
                            2
                        )

                # Calculate profit growth
                if i > 0 and profit_value is not None:

                    previous_profit = monthly_profit[i - 1]

                    if previous_profit != 0:
                        profit_growth = round(
                            ((profit_value - previous_profit) / abs(previous_profit)) * 100,
                            2
                        )

                monthly_growth_data.append({
                    "month": month,
                    "sales": sales_value,
                    "sales_growth": sales_growth,
                    "profit": profit_value,
                    "profit_growth": profit_growth
                })

            context["monthly_growth_data"] = monthly_growth_data



            # ---------------------------------
            # BUSINESS KPI CALCULATIONS
            # ---------------------------------
            total_sales = float(sales.sum()) if sales is not None else 0
            total_profit = float(profit.sum()) if profit is not None else 0

            average_sales = (
                float(sales.mean())
                if sales is not None and sales.notna().any()
                else 0
            )

            profit_margin = (
                (total_profit / total_sales) * 100
                if total_sales != 0
                else 0
            )

            context["total_sales"] = round(total_sales, 2)
            context["total_profit"] = round(total_profit, 2)

            # Both names are included for template compatibility
            context["average_sales"] = round(average_sales, 2)
            context["average_order_value"] = round(average_sales, 2)

            context["profit_margin"] = round(profit_margin, 2)

            # ---------------------------------
            # TOP 5 PRODUCTS BY SALES
            # ---------------------------------
            top_products = []

            if product_col and sales is not None:
                product_data = pd.DataFrame({
                    "product": df[product_col],
                    "sales": sales
                }).dropna(subset=["product", "sales"])

                if not product_data.empty:
                    product_totals = (
                        product_data.groupby("product")["sales"]
                        .sum()
                        .sort_values(ascending=False)
                        .head(5)
                    )

                    for product, value in product_totals.items():
                        top_products.append({
                            "product": str(product),
                            "sales": round(float(value), 2),

                            # Alternative names for older HTML versions
                            "name": str(product),
                            "value": round(float(value), 2)
                        })

            context["top_products"] = top_products

            # ---------------------------------
            # TOP 5 CATEGORIES BY PROFIT
            # ---------------------------------
            top_categories = []

            if category_col and profit is not None:
                category_data = pd.DataFrame({
                    "category": df[category_col],
                    "profit": profit
                }).dropna(subset=["category", "profit"])

                if not category_data.empty:
                    category_totals = (
                        category_data.groupby("category")["profit"]
                        .sum()
                        .sort_values(ascending=False)
                        .head(5)
                    )

                    for category, value in category_totals.items():
                        top_categories.append({
                            "category": str(category),
                            "profit": round(float(value), 2),

                            # Alternative names for older HTML versions
                            "name": str(category),
                            "value": round(float(value), 2)
                        })

            context["top_categories"] = top_categories

            # ---------------------------------
            # BEST REGION BY SALES
            # ---------------------------------
            if region_col and sales is not None:
                region_data = pd.DataFrame({
                    "region": df[region_col],
                    "sales": sales
                }).dropna(subset=["region", "sales"])

                if not region_data.empty:
                    region_totals = (
                        region_data.groupby("region")["sales"]
                        .sum()
                        .sort_values(ascending=False)
                    )

                    if not region_totals.empty:
                        context["best_region"] = str(
                            region_totals.index[0]
                        )
                        context["best_region_sales"] = round(
                            float(region_totals.iloc[0]), 2
                        )

            # ---------------------------------
            # AUTOMATIC BUSINESS INSIGHTS
            # ---------------------------------
            insights = []

            if sales is not None:
                insights.append(
                    f"Total sales are {total_sales:,.2f}."
                )

                if product_col:
                    product_data = pd.DataFrame({
                        "product": df[product_col],
                        "sales": sales
                    }).dropna(subset=["product", "sales"])

                    if not product_data.empty:
                        product_totals = (
                            product_data.groupby("product")["sales"]
                            .sum()
                            .sort_values(ascending=False)
                        )

                        best_product = product_totals.index[0]
                        best_product_sales = float(
                            product_totals.iloc[0]
                        )

                        insights.append(
                            f"{best_product} is the top-selling product "
                            f"with sales of {best_product_sales:,.2f}."
                        )

                if category_col:
                    category_data = pd.DataFrame({
                        "category": df[category_col],
                        "sales": sales
                    }).dropna(subset=["category", "sales"])

                    if not category_data.empty:
                        category_totals = (
                            category_data.groupby("category")["sales"]
                            .sum()
                            .sort_values(ascending=False)
                        )

                        best_category = category_totals.index[0]

                        insights.append(
                            f"{best_category} has the highest sales "
                            f"among the categories."
                        )

            if profit is not None:
                if (profit < 0).any():
                    loss_count = int((profit < 0).sum())

                    insights.append(
                        f"{loss_count} record(s) have negative profit. "
                        f"Review these transactions."
                    )
                else:
                    insights.append(
                        "No records have negative profit."
                    )

                if category_col:
                    category_profit_data = pd.DataFrame({
                        "category": df[category_col],
                        "profit": profit
                    }).dropna(subset=["category", "profit"])

                    if not category_profit_data.empty:
                        category_profit_totals = (
                            category_profit_data
                            .groupby("category")["profit"]
                            .sum()
                            .sort_values(ascending=False)
                        )

                        best_profit_category = (
                            category_profit_totals.index[0]
                        )

                        best_profit_value = float(
                            category_profit_totals.iloc[0]
                        )

                        insights.append(
                            f"{best_profit_category} has the highest "
                            f"total profit of {best_profit_value:,.2f}."
                        )

            
                        # ---------------------------------
                        # MONTHLY TREND INSIGHTS
                        # ---------------------------------

                        if monthly_labels:

                            if monthly_sales:
                                best_sales_index = monthly_sales.index(
                                    max(monthly_sales)
                                )

                                insights.append(
                                    f"Highest monthly sales occurred in "
                                    f"{monthly_labels[best_sales_index]} "
                                    f"with sales of {max(monthly_sales):,.2f}."
                                )

                            if monthly_profit:
                                best_profit_index = monthly_profit.index(
                                    max(monthly_profit)
                                )

                                insights.append(
                                    f"Highest monthly profit occurred in "
                                    f"{monthly_labels[best_profit_index]} "
                                    f"with profit of {max(monthly_profit):,.2f}."
                                )

            # Both names are included for template compatibility
            context["insights"] = insights
            context["business_insights"] = insights

            # ---------------------------------
            # DATA-DRIVEN BUSINESS RECOMMENDATIONS
            # ---------------------------------
            recommendations = []

            # Recommendation 1: Check negative-profit records
            if profit is not None:
                negative_profit_count = int((profit < 0).sum())

                if negative_profit_count > 0:
                    recommendations.append({
                        "title": "Review Loss-Making Transactions",
                        "message": (
                            f"{negative_profit_count} transaction(s) have "
                            "negative profit. Review their costs, discounts, "
                            "and selling prices to reduce losses."
                        ),
                        "priority": "High"
                    })

            # Recommendation 2: Identify low-margin products
            if product_col and sales is not None and profit is not None:

                product_performance = pd.DataFrame({
                    "product": df[product_col],
                    "sales": sales,
                    "profit": profit
                }).dropna(subset=["product", "sales", "profit"])

                if not product_performance.empty:

                    product_totals = (
                        product_performance
                        .groupby("product")[["sales", "profit"]]
                        .sum()
                    )

                    product_totals = product_totals[
                        product_totals["sales"] > 0
                    ]

                    if not product_totals.empty:

                        product_totals["margin"] = (
                            product_totals["profit"]
                            / product_totals["sales"]
                        ) * 100

                        overall_margin = (
                            (total_profit / total_sales) * 100
                            if total_sales > 0
                            else 0
                        )

                        low_margin_products = product_totals[
                            product_totals["profit"] < 0
                        ]

                        if not low_margin_products.empty:

                            product_name = str(
                                low_margin_products["profit"].idxmin()
                            )

                            product_loss = float(
                                low_margin_products["profit"].min()
                            )

                            recommendations.append({
                                "title": "Improve Product Profitability",
                                "message": (
                                    f"{product_name} is generating a total "
                                    f"loss of {product_loss:,.2f}. Review "
                                    "its pricing, costs, and discounts."
                                ),
                                "priority": "High"
                            })

                        elif overall_margin > 0:

                            low_margin_products = product_totals[
                                product_totals["margin"]
                                < overall_margin * 0.5
                            ]

                            if not low_margin_products.empty:

                                product_name = str(
                                    low_margin_products["margin"].idxmin()
                                )

                                product_margin = float(
                                    low_margin_products["margin"].min()
                                )

                                recommendations.append({
                                    "title": "Optimize Low-Margin Products",
                                    "message": (
                                        f"{product_name} has a profit margin "
                                        f"of {product_margin:.2f}%, which is "
                                        "less than half of the overall "
                                        f"business margin of "
                                        f"{overall_margin:.2f}%. Review "
                                        "its costs and pricing."
                                    ),
                                    "priority": "Medium"
                                })

            # Recommendation 3: Identify loss-making categories
            if category_col and profit is not None:

                category_performance = pd.DataFrame({
                    "category": df[category_col],
                    "profit": profit
                }).dropna(subset=["category", "profit"])

                if not category_performance.empty:

                    category_totals = (
                        category_performance
                        .groupby("category")["profit"]
                        .sum()
                        .sort_values()
                    )

                    loss_categories = category_totals[
                        category_totals < 0
                    ]

                    if not loss_categories.empty:

                        category_name = str(
                            loss_categories.index[0]
                        )

                        category_loss = float(
                            loss_categories.iloc[0]
                        )

                        recommendations.append({
                            "title": "Review Unprofitable Categories",
                            "message": (
                                f"The {category_name} category has a total "
                                f"loss of {category_loss:,.2f}. Analyze "
                                "expenses, pricing, and product performance "
                                "within this category."
                            ),
                            "priority": "High"
                        })

            # Recommendation 4: Compare regional sales
            if region_col and sales is not None:

                region_performance = pd.DataFrame({
                    "region": df[region_col],
                    "sales": sales
                }).dropna(subset=["region", "sales"])

                if not region_performance.empty:

                    region_totals = (
                        region_performance
                        .groupby("region")["sales"]
                        .sum()
                        .sort_values()
                    )

                    average_region_sales = float(
                        region_totals.mean()
                    )

                    below_average_regions = region_totals[
                        region_totals < average_region_sales
                    ]

                    if not below_average_regions.empty:

                        region_name = str(
                            below_average_regions.index[0]
                        )

                        region_sales = float(
                            below_average_regions.iloc[0]
                        )

                        recommendations.append({
                            "title": "Improve Regional Sales",
                            "message": (
                                f"{region_name} has sales of "
                                f"{region_sales:,.2f}, below the average "
                                f"regional sales of "
                                f"{average_region_sales:,.2f}. Consider "
                                "reviewing customer demand and sales "
                                "strategies in this region."
                            ),
                            "priority": "Medium"
                        })

            # Recommendation 5: If no issues were detected
            if not recommendations:

                recommendations.append({
                    "title": "Maintain Business Performance",
                    "message": (
                        "No major loss-making products or categories "
                        "were identified by the current analysis. "
                        "Continue monitoring sales, profit, and "
                        "business performance regularly."
                    ),
                    "priority": "Low"
                })

            # Show maximum 5 recommendations
            context["recommendations"] = recommendations[:5]

            # ---------------------------------
            # EXCEL REPORT DATA
            # ---------------------------------

            # All original uploaded dataset records
            excel_dataset = json.loads(
                df.to_json(orient="records", date_format="iso")
            )

            # KPI Summary
            excel_kpis = [
                {"Metric": "Total Rows", "Value": len(df)},
                {"Metric": "Total Columns", "Value": len(df.columns)},
                {"Metric": "Total Sales", "Value": round(total_sales, 2)},
                {"Metric": "Total Profit", "Value": round(total_profit, 2)},
                {"Metric": "Average Sales", "Value": round(average_sales, 2)},
                {"Metric": "Profit Margin (%)", "Value": round(profit_margin, 2)},
                {"Metric": "Total Missing Values", "Value": total_missing},
                {"Metric": "Duplicate Rows", "Value": duplicates},
            ]

            # Missing Values Report
            excel_missing = [
                {
                    "Column": str(column),
                    "Missing Values": int(count)
                }
                for column, count in missing_counts.items()
            ]

            # Statistical Summary
            excel_statistics = []

            if numeric_columns:
                statistics_df = (
                    df[numeric_columns]
                    .describe()
                    .round(2)
                    .rename_axis("Statistic")
                    .reset_index()
                )

                excel_statistics = json.loads(
                    statistics_df.to_json(orient="records")
                )

            # Top Products
            excel_products = [
                {
                    "Product": item["product"],
                    "Sales": item["sales"]
                }
                for item in top_products
            ]

            # Top Categories
            excel_categories = [
                {
                    "Category": item["category"],
                    "Profit": item["profit"]
                }
                for item in top_categories
            ]

            # Business Insights
            excel_insights = [
                {"Insight": item}
                for item in insights
            ]

            # Business Recommendations
            excel_recommendations = [
                {
                    "Title": item["title"],
                    "Recommendation": item["message"],
                    "Priority": item["priority"]
                }
                for item in recommendations[:5]
            ]

            # Send report data to HTML
            context["excel_report_data"] = {
                "dataset": excel_dataset,
                "kpis": excel_kpis,
                "missing": excel_missing,
                "statistics": excel_statistics,
                "products": excel_products,
                "categories": excel_categories,
                "insights": excel_insights,
                "recommendations": excel_recommendations,
            }


            # ---------------------------------
            # EXCEL REPORT DATA
            # ---------------------------------

            # Preserve every original dataset record
            excel_df = df.astype(object).where(pd.notna(df), None)

            excel_dataset = excel_df.to_dict("records")

            # KPI Report
            excel_kpis = [
                {"Metric": "Total Rows", "Value": len(df)},
                {"Metric": "Total Columns", "Value": len(df.columns)},
                {"Metric": "Total Sales", "Value": round(total_sales, 2)},
                {"Metric": "Total Profit", "Value": round(total_profit, 2)},
                {"Metric": "Average Sales", "Value": round(average_sales, 2)},
                {"Metric": "Profit Margin (%)", "Value": round(profit_margin, 2)},
                {"Metric": "Missing Values", "Value": total_missing},
                {"Metric": "Duplicate Rows", "Value": duplicates},
            ]

            # Missing Values Report
            excel_missing = [
                {"Column": str(column), "Missing Values": int(count)}
                for column, count in missing_counts.items()
            ]

            # Statistical Summary
            excel_statistics = []

            if numeric_columns:
                statistics_df = (
                    df[numeric_columns]
                    .describe()
                    .round(2)
                    .rename_axis("Statistic")
                    .reset_index()
                )

                excel_statistics = statistics_df.to_dict("records")

            # Top Products
            excel_products = [
                {
                    "Product": item["product"],
                    "Sales": item["sales"]
                }
                for item in top_products
            ]

            # Top Categories
            excel_categories = [
                {
                    "Category": item["category"],
                    "Profit": item["profit"]
                }
                for item in top_categories
            ]

            # Business Insights
            excel_insights = [
                {"Insight": item}
                for item in insights
            ]

            # Business Recommendations
            excel_recommendations = [
                {
                    "Title": item["title"],
                    "Recommendation": item["message"],
                    "Priority": item["priority"]
                }
                for item in recommendations[:5]
            ]

            # Send all report data to HTML
            context["excel_report_data"] = {
                "dataset": excel_dataset,
                "kpis": excel_kpis,
                "missing": excel_missing,
                "statistics": excel_statistics,
                "products": excel_products,
                "categories": excel_categories,
                "insights": excel_insights,
                "recommendations": excel_recommendations,
            }


            # ---------------------------------
            # CHART COLUMN IDENTIFICATION
            # ---------------------------------
            categorical_columns = df.select_dtypes(
                include=["object", "category", "bool"]
            ).columns.tolist()

            # Include date columns if they are already recognized as dates
            date_columns = df.select_dtypes(
                include=["datetime", "datetimetz"]
            ).columns.tolist()

            categorical_columns += [
                column for column in date_columns
                if column not in categorical_columns
            ]

            # Do not include ID columns as chart measures
            chart_numeric_columns = numeric_columns.copy()

            context["categorical_columns"] = categorical_columns
            context["numeric_columns"] = chart_numeric_columns

            # Older template variable names
            context["chart_cols"] = (
                categorical_columns + chart_numeric_columns
            )

            # ---------------------------------
            # CHART DATA
            # ---------------------------------
            chart_columns = (
                categorical_columns + chart_numeric_columns
            )

            if chart_columns:
                chart_df = df[chart_columns].head(100).copy()

                # Replace missing values with JSON null
                chart_df = chart_df.astype(object)
                chart_df = chart_df.where(
                    pd.notna(chart_df),
                    None
                )

                chart_records = chart_df.to_dict("records")

                context["dataset_data"] = chart_records
                context["chart_data"] = json.dumps(
                    chart_records,
                    default=str
                )
            else:
                context["dataset_data"] = []
                context["chart_data"] = "[]"

            # ---------------------------------
            # SAVE ANALYSIS HISTORY IN MYSQL
            # ---------------------------------

            DatasetAnalysis.objects.create(
                file_name=original_file_name,
                total_rows=len(df),
                total_columns=len(df.columns),
                total_sales=Decimal(str(round(total_sales, 2))),
                total_profit=Decimal(str(round(total_profit, 2)))
            )

            print("Dataset analysis saved successfully!", flush=True)

        except Exception as error:
            context["error"] = (
                f"Could not analyse file: {error}"
            )

    return render(
        request,
        "dashboard/home.html",
        context
    )

# ---------------------------------
# ASK YOUR DATA API
# ---------------------------------

@require_POST
def ask_data(request):

    try:
        # Read user's question
        body = json.loads(request.body)

        question = body.get("question", "").strip()

        if not question:
            return JsonResponse({
                "error": "Please enter a question."
            }, status=400)

        if len(question) > 1000:
            return JsonResponse({
                "error": "Question is too long. Keep it under 1000 characters."
            }, status=400)

        # Get the uploaded dataset ID from session
        dataset_id = request.session.get("ask_dataset_id")

        if not dataset_id:
            return JsonResponse({
                "error": "Please upload a dataset first."
            }, status=400)

        # Locate the saved dataset
        dataset_folder = Path(settings.BASE_DIR) / "user_datasets"

        dataset_file = dataset_folder / f"{dataset_id}.json"

        if not dataset_file.exists():
            return JsonResponse({
                "error": "Uploaded dataset not found. Please upload it again."
            }, status=404)

        # Read dataset
        df = pd.read_json(
            dataset_file,
            orient="records"
        )

        if df.empty:
            return JsonResponse({
                "error": "The uploaded dataset is empty."
            }, status=400)

        # FAISS index location
        index_folder = (
            Path(settings.BASE_DIR)
            / "faiss_indexes"
            / dataset_id
        )

        index_file = index_folder / "index.faiss"
        metadata_file = index_folder / "index.pkl"

        # Load existing FAISS index or create a new one
        if index_file.exists() and metadata_file.exists():

            vector_store = FAISS.load_local(
                str(index_folder),
                get_embeddings(),
                allow_dangerous_deserialization=True
            )

        else:

            vector_store = build_vector_store(df)

            index_folder.mkdir(
                parents=True,
                exist_ok=True
            )

            vector_store.save_local(
                str(index_folder)
            )
            print("DEBUG 2: FAISS ready. Calling Gemini...", flush=True)
            

        # Generate answer using RAG + Gemini
        answer = generate_rag_answer(
            question,
            vector_store,
            df
        )
        print("DEBUG 3: Gemini answer generated!", flush=True)

        print("ANSWER TYPE:", type(answer), flush=True)

        print("ANSWER CONTENT:", repr(answer)[:1000], flush=True)

        if hasattr(answer, "content"):
            answer = answer.content

        answer = str(answer)

        print("DEBUG 4: Sending response to browser", flush=True)

        return JsonResponse({
            "answer": answer
        })

    except Exception as error:

        return JsonResponse({
            "error": f"Could not generate answer: {str(error)}"
        }, status=500)
    print("DEBUG 1: Starting FAISS process...", flush=True)
# Load existing FAISS index or create a new one

# ---------------------------------
# ANALYSIS HISTORY PAGE
# ---------------------------------


# ---------------------------------
# ANALYSIS HISTORY PAGE
# ---------------------------------


# ---------------------------------
# ANALYSIS HISTORY PAGE
# ---------------------------------

def analysis_history(request):

    analyses = DatasetAnalysis.objects.all().order_by('-uploaded_at')

    # Search by filename
    search_query = request.GET.get('search', '').strip()

    if search_query:
        analyses = analyses.filter(
            file_name__icontains=search_query
        )

    # Filter by upload date
    date_from = request.GET.get('date_from', '').strip()
    date_to = request.GET.get('date_to', '').strip()

    if date_from:
        analyses = analyses.filter(
            uploaded_at__date__gte=date_from
        )

    if date_to:
        analyses = analyses.filter(
            uploaded_at__date__lte=date_to
        )

    context = {
        "analyses": analyses,
        "total_analyses": DatasetAnalysis.objects.count(),
        "filtered_count": analyses.count(),
        "search_query": search_query,
        "date_from": date_from,
        "date_to": date_to,
    }

    return render(
        request,
        "dashboard/history.html",
        context
    )

# ---------------------------------
# DELETE ANALYSIS HISTORY
# ---------------------------------

from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST


@require_POST
def delete_analysis(request, analysis_id):

    analysis = get_object_or_404(
        DatasetAnalysis,
        id=analysis_id
    )

    analysis.delete()

    return redirect('analysis_history')
