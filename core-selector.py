import marimo

__generated_with = "0.26.1"
app = marimo.App(width="full")

with app.setup(hide_code=True):
    import marimo as mo
    import polars as pl

    from allocation import allocate, backtest, plot, stats


@app.cell(hide_code=True)
def _():
    mo.md(r"""
    # Exposure selector
    """)


@app.cell(hide_code=True)
def _():
    stocks_exposure = mo.ui.slider(
        start=0, stop=100, step=5, value=60, label="Stocks %", show_value=True
    )
    trend_exposure = mo.ui.slider(
        start=0, stop=100, step=5, value=50, label="Trend %", show_value=True
    )
    get_carry, set_carry = mo.state(30)
    return get_carry, set_carry, stocks_exposure, trend_exposure


@app.cell(hide_code=True)
def _(get_carry, set_carry, stocks_exposure, trend_exposure):
    carry_min = max(0, 100 - stocks_exposure.value - trend_exposure.value)
    carry_max = min(
        100 - trend_exposure.value,
        100 + trend_exposure.value - stocks_exposure.value,
    )
    carry_exposure = mo.ui.slider(
        start=carry_min,
        stop=carry_max,
        step=5,
        value=min(max(get_carry(), carry_min), carry_max),
        label="Carry %",
        show_value=True,
        debounce=True,
        on_change=set_carry,
    )
    mo.hstack(
        [stocks_exposure, trend_exposure, carry_exposure], justify="start"
    )
    return (carry_exposure,)


@app.cell(hide_code=True)
def _(carry_exposure, stocks_exposure, trend_exposure):
    selected = pl.DataFrame({
        "portfolio": "Selected",
        "stocks": stocks_exposure.value,
        "trend": trend_exposure.value,
        "carry": carry_exposure.value,
    })
    selected_backtest = backtest(selected)
    return selected, selected_backtest


@app.cell(hide_code=True)
def _(selected):
    allocate(selected).collect()


@app.cell(hide_code=True)
def _(selected_backtest):
    plot(selected_backtest, "pct_equity", "Selected exposures", log_y=True)


@app.cell(hide_code=True)
def _(selected_backtest):
    stats(selected_backtest)


if __name__ == "__main__":
    app.run()
