"""Draw the interim report figure from the verified summary."""
import json
from pathlib import Path

from reportlab.graphics import renderSVG
from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor, white


def draw(summary):
    canvas = Drawing(880, 298)
    canvas.add(Rect(0, 0, 880, 298, fillColor=white, strokeColor=None))
    dark, muted = '#192d3c', '#536673'
    blue, orange = '#286484', '#ad5624'

    def label(x, y, message, size=10, color=dark, bold=False, anchor='start'):
        canvas.add(String(x, y, message, fontName='Helvetica-Bold' if bold else 'Helvetica',
                          fontSize=size, fillColor=HexColor(color), textAnchor=anchor))

    label(20, 268, 'Local pairing runtime', 17, bold=True)
    label(20, 245, 'Seconds, median of two runs per engine', color=muted)
    chart = LinePlot()
    chart.x, chart.y, chart.width, chart.height = 48, 70, 268, 148
    chart.data = [[(0.000001*r['rows'], r[engine]['median']) for r in summary['benchmark']]
                  for engine in ('spark', 'duckdb')]
    chart.xValueAxis.valueMin, chart.xValueAxis.valueMax, chart.xValueAxis.valueStep = 0, 30, 10
    chart.yValueAxis.valueMin, chart.yValueAxis.valueMax, chart.yValueAxis.valueStep = 0, 40, 10
    for axis in (chart.xValueAxis, chart.yValueAxis):
        axis.strokeColor = HexColor(muted)
        axis.labels.fillColor = HexColor(muted)
    for i, color in enumerate((orange, blue)):
        chart.lines[i].strokeColor = HexColor(color)
        chart.lines[i].strokeWidth = 2.5
    canvas.add(chart)
    for x, name, color in [(85, 'Spark', orange), (175, 'DuckDB', blue)]:
        canvas.add(Line(x, 17, x+16, 17, strokeColor=HexColor(color), strokeWidth=2.5))
        label(x+22, 14, name, color=color)
    label(165, 39, 'Source rows (millions)', color=muted, anchor='middle')

    label(367, 268, 'Turnaround policies on 2022 flights', 17, bold=True)
    label(367, 245, 'Minutes per pair across 2,719,283 held-out turns', color=muted)
    label(515, 218, 'Modeled delay', bold=True)
    label(703, 218, 'Added ground time', bold=True)
    names = {'unchanged':'Unchanged', 'fixed':'Fixed', 'airport':'Airport', 'airport_hour':'Airport and hour'}
    rows = [('Unchanged', summary['replay']['scenarios'][0]['policies'][0])]
    for scenario in summary['replay']['scenarios']:
        for policy in scenario['policies'][1:]:
            name = names[policy['policy']]
            rows.append((f"{int(100*scenario['training_percentile'])}th / {name}", policy))
    for i, (name, r) in enumerate(rows):
        y = 193-i*23
        label(367, y, name)
        for x, field, color in [(515, 'mean_modeled_departure_delay', blue),
                                (703, 'mean_extra_ground', orange)]:
            value = r[field]
            canvas.add(Rect(x, y-1, value*9, 8, fillColor=HexColor(color), strokeColor=None))
            label(x+value*9+5, y-1, f'{value:.2f}', color=muted)
    return canvas


if __name__ == '__main__':
    report = Path('data/processed/multiyear_v1/summary.json')
    renderSVG.drawToFile(draw(json.loads(report.read_text())), 'docs/figures/multiyear_results.svg')
