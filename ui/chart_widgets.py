"""Reusable line charts for ARIS (PySide6 + PyQtGraph)."""

from PySide6.QtGui import QPalette
import pyqtgraph as pg


def create_line_chart(parent, labels, series, *, interactive=False):
    """Build a categorical line chart without reading the database.

    labels: sequence of X-axis labels.
    series: sequence of (name, values) pairs, one value per label.
    """
    labels = list(labels)
    series = [(name, list(values)) for name, values in series]
    if any(len(values) != len(labels) for _, values in series):
        raise ValueError("Количество значений не совпадает с числом меток")

    palette = parent.palette()
    background = palette.color(QPalette.ColorRole.Base)
    foreground = palette.color(QPalette.ColorRole.Text)
    dark = background.lightness() < 128
    colors = (
        ("#79B8FF", "#68D79B", "#FFBB74", "#D5A0FF")
        if dark else
        ("#3074BE", "#197A4B", "#B75B12", "#7849A6")
    )

    widget = pg.PlotWidget(parent=parent, background=background)
    widget.setMinimumHeight(300)
    plot = widget.getPlotItem()
    plot.setMouseEnabled(x=interactive, y=interactive)
    plot.setMenuEnabled(interactive)
    if not interactive:
        plot.hideButtons()

    for axis_name in ("left", "bottom"):
        axis = plot.getAxis(axis_name)
        axis.setPen(pg.mkPen(foreground))
        axis.setTextPen(pg.mkPen(foreground))
        axis.enableAutoSIPrefix(False)

    x = list(range(len(labels)))
    plot.getAxis("bottom").setTicks([list(zip(x, labels))])
    plot.showGrid(x=True, y=True, alpha=0.18)
    plot.addLegend(
        offset=(-10, 10),
        brush=pg.mkBrush(background),
        pen=pg.mkPen(foreground),
        labelTextColor=foreground,
    )

    all_values = [0.0]
    for index, (name, values) in enumerate(series):
        values = [float(value) for value in values]
        all_values.extend(values)
        plot.plot(
            x, values, name=name,
            pen=pg.mkPen(colors[index % len(colors)], width=2),
            antialias=True,
        )

    low, high = min(all_values), max(all_values)
    padding = max((high - low) * 0.1, 1.0)
    plot.setXRange(-0.5, max(0.5, len(labels) - 0.5), padding=0)
    plot.setYRange(low - padding, high + padding, padding=0)
    return widget
