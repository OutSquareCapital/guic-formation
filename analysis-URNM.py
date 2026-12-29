import marimo

__generated_with = "0.26.1"
app = marimo.App(width="full", layout_file="layouts/analysis-URNM.slides.json")

with app.setup(hide_code=True):
    import marimo as mo
    import plotly.express as px
    import polars as pl
    from plotly.graph_objects import Figure
    from typing import Final
    from market import TEMPLATE, Ticker, Cols

    def normalize(expr: pl.Expr) -> pl.Expr:
        return Cols.LogReturn.col().mul(expr.shift(1))

    def risk_adjusted_returns(expr: pl.Expr, window: int) -> pl.Expr:
        return expr.rolling_sum(window).truediv(
            expr.rolling_std(window).mul(16)
        )

    def signal(window: int) -> pl.Expr:
        return (
            Cols.LogReturn
            .col()
            .rolling_sum(window)
            .gt(0)
            .cast(pl.Int8)
            .alias("roc")
        )

    def log_equity_dd(expr: pl.Expr) -> pl.Expr:
        return expr.sub(expr.cum_max()).exp().sub(1)

    def mean_reversion(window: int, bound: int) -> pl.Expr:
        expr = Cols.LogReturn.col().rolling_sum(window)
        return (
            expr
            .sub(expr.rolling_mean(252, min_samples=252))
            .truediv(expr.rolling_std(252, min_samples=252))
            .mul(-1)
            .clip(-bound, bound)
            .eq(bound)
            .cast(pl.Int8)
            .alias("mr")
        )

    def plot_stat(df: pl.DataFrame, stat: str) -> Figure:
        return px.line(
            df,
            x="date",
            y=df.select(pl.selectors.ends_with(f"_{stat}")).columns,
            template=TEMPLATE,
            title=stat.replace("_", " ").capitalize(),
        )

    X = Seq(32, 64, 128, 256)
    Y = Seq(4, 8, 16, 32)
    LENGTHS = (
        X
        .iter()
        .map(lambda window: signal(window).alias(f"signal_{window}"))
        .reduce(lambda col1, col2: col1.add(col2))
        .truediv(X.len())
    )
    LENGTHS_MR = (
        Y
        .iter()
        .map(
            lambda window: mean_reversion(window, 1).alias(
                f"signal_mr{window}"
            )
        )
        .reduce(lambda col1, col2: col1.add(col2))
        .truediv(Y.len())
    )

    def get_stats(lf: pl.LazyFrame, window: int = 252) -> pl.LazyFrame:
        returns = pl.col("benchmark", "strat", "strat_mr", "composite_equity")
        equity = returns.cum_sum()
        relative_returns = returns.exclude("benchmark").sub(
            pl.col("benchmark")
        )
        return (
            lf
            .with_columns(pl.col("close").log().diff().alias("log_return"))
            .with_columns(
                pl
                .col("log_return")
                .rolling_std(window_size=20, min_samples=20)
                .mul(16)
                .alias("std"),
                LENGTHS.alias("signal"),
                LENGTHS_MR.alias("signal_mr"),
            )
            .with_columns(
                pl
                .col("signal")
                .add(pl.col("signal_mr"))
                .truediv(2)
                .alias("composite")
            )
            .drop_nulls()
            .with_columns(
                pl.col("signal").pipe(normalize).alias("strat"),
                pl.col("signal_mr").pipe(normalize).alias("strat_mr"),
                pl.col("composite").pipe(normalize).alias("composite_equity"),
                pl.col("log_return").alias("benchmark"),
            )
            .with_columns(
                equity,
                equity.pipe(log_equity_dd).name.suffix("_drawdown"),
                returns.pipe(risk_adjusted_returns, window=window).name.suffix(
                    "_perf_ratio"
                ),
                returns.rolling_skew(window_size=window).name.suffix("_skew"),
                returns.rolling_kurtosis(window_size=window).name.suffix(
                    "_kurtosis"
                ),
                relative_returns.name.suffix("_relative_returns"),
                relative_returns.cum_sum().name.suffix("_relative_equity"),
                relative_returns.rolling_sum(window_size=window).name.suffix(
                    "_rolling_relative_perf"
                ),
            )
        )

    DF: Final[pl.DataFrame] = (
        Ticker.from_name("URNM").scan().pipe(get_stats).collect()
    )


@app.cell(hide_code=True)
def _():
    DF


@app.cell(hide_code=True)
def _():
    px.line(
        DF,
        x="date",
        y=["strat_mr", "strat", "benchmark", "composite_equity"],
        template=TEMPLATE,
        title="equity curves",
    )


@app.cell(hide_code=True)
def _():
    px.line(
        DF,
        x="date",
        y=["signal_mr", "signal", "composite"],
        template=TEMPLATE,
        title="Signals",
    )


@app.cell(hide_code=True)
def _():
    plot_stat(DF, "drawdown")


@app.cell(hide_code=True)
def _():
    mo.md(r"""

    """)


@app.cell(hide_code=True)
def _():
    plot_stat(DF, "perf_ratio")


@app.cell(hide_code=True)
def _():
    plot_stat(DF, "relative_equity")


@app.cell(hide_code=True)
def _():
    plot_stat(DF, "rolling_relative_perf")


@app.cell(hide_code=True)
def _():
    plot_stat(DF, "skew")


@app.cell(hide_code=True)
def _():
    plot_stat(DF, "kurtosis")


if __name__ == "__main__":
    app.run()
