"""Draw the airport ground-time charts from airport_ground_time.csv.

Install the plotting packages first: python -m pip install plotly==7.2.0 kaleido==1.5.2
The PNG export also needs Chrome or Chromium on the machine.
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots

FIGURES = Path('docs/figures')
BANDS = ['1-29', '30-44', '45-59', '60-119', '120-240']
# Table III: next departure late (%) and mean signed change (min), all airports.
TABLE_III = {'1-29': (78.67, 11.09), '30-44': (67.54, 3.56), '45-59': (53.41, 0.69),
             '60-119': (32.86, -3.10), '120-240': (24.96, -3.32)}
TITLE = 'Next-departure delay by scheduled ground time (arrivals 1–15 min late)'
ALL = 'All airports'
BLUE, ORANGE, GRAY = '#257de0', '#f47230', '#8a8a8a'
INK, MUTED, GRID, AXIS = '#191919', '#666666', '#e7e7e7', '#c2c2c2'


def load(path):
    """Return {airport: {band: (pairs, late_pairs, late_pct, mean_change)}}."""
    airports = defaultdict(dict)
    with path.open(newline='', encoding='utf-8-sig') as stream:
        for row in csv.DictReader(stream):
            airport, band = row['airport'], row['ground_time_band_min']
            if band not in BANDS or band in airports[airport]:
                raise ValueError(f'Unknown or repeated ground-time band: {airport}, {band}')
            airports[airport][band] = (int(row['pairs']), int(row['next_late_pairs']),
                                       float(row['next_late_pct']), float(row['mean_delay_change_min']))
    return dict(airports)


def combine(airports):
    """Weight every airport by its number of pairs."""
    total = {}
    for band in BANDS:
        rows = [bands[band] for bands in airports.values() if band in bands]
        pairs, late = sum(r[0] for r in rows), sum(r[1] for r in rows)
        total[band] = (pairs, late, 100 * late / pairs, sum(r[3] * r[0] for r in rows) / pairs)
    return total


def check(total):
    for band, expected in TABLE_III.items():
        for value, reference in zip(total[band][2:], expected):
            if abs(value - reference) > 0.0051:
                raise ValueError(f'{band} min: got {value:.3f}, Table III has {reference}')


def values(bands, column):
    """None leaves a gap where an airport has no pairs in a band."""
    return [bands[band][column] if band in bands else None for band in BANDS]


def style(figure, **layout):
    figure.update_layout(template='none', paper_bgcolor='white', plot_bgcolor='white',
                         font=dict(family='Segoe UI, Helvetica Neue, Arial, sans-serif', size=14, color=INK),
                         **layout)
    # Without type='category', Plotly may read a band such as 1-29 as a date.
    figure.update_xaxes(type='category', categoryorder='array', categoryarray=BANDS,
                        range=[-0.5, len(BANDS) - 0.5], title_text='Scheduled ground time (min)',
                        showgrid=False, zeroline=False, linecolor=AXIS, tickfont_color=MUTED)
    figure.update_yaxes(gridcolor=GRID, zeroline=False, tickfont_color=MUTED)


def interactive(airports, total, output, top=30):
    busiest = sorted(airports, key=lambda a: -sum(r[0] for r in airports[a].values()))[:top]
    start = 'ATL' if 'ATL' in busiest else busiest[0]
    figure = make_subplots(1, 2, horizontal_spacing=0.09, subplot_titles=(
        'Next departure late (%)', 'Mean delay change, ΔD (min)'))
    formats = {2: '%{y:.1f}% late', 3: 'ΔD %{y:+.2f} min'}
    for panel, column in enumerate((2, 3), 1):
        hover = '<b>%{fullData.name}</b>, %{x} min<br>' + formats[column] + \
                '<br>%{customdata:,} pairs<extra></extra>'
        shared = dict(x=BANDS, hovertemplate=hover, showlegend=panel == 1)
        figure.add_bar(y=values(airports[start], column), customdata=values(airports[start], 0),
                       name=start, legendgroup='airport', marker=dict(color=BLUE, cornerradius=4),
                       width=0.5, row=1, col=panel, **shared)
        figure.add_scatter(y=values(total, column), customdata=values(total, 0), name=ALL,
                           legendgroup='all', mode='lines+markers', line=dict(color=INK, width=2),
                           marker=dict(size=9, line=dict(color='white', width=2)),
                           row=1, col=panel, **shared)
    buttons = [dict(label=a, method='restyle', args=[
        {'y': [values(airports[a], 2), values(airports[a], 3)],
         'customdata': [values(airports[a], 0)] * 2, 'name': a}, [0, 2]]) for a in busiest]
    style(figure, title=dict(text=TITLE, x=0.02, y=0.96, font_size=20), height=620,
          margin=dict(l=60, r=30, t=170, b=130),
          legend=dict(orientation='h', x=0.2, y=1.24, yanchor='middle'),
          updatemenus=[dict(buttons=buttons, active=busiest.index(start), x=0, xanchor='left',
                            y=1.24, yanchor='middle', bgcolor='white', bordercolor=AXIS)])
    # The axes stay fixed so that airports can be compared when switching.
    changes = [r[3] for a in busiest for r in airports[a].values()] + [r[3] for r in total.values()]
    pad = 0.08 * (max(*changes, 0) - min(*changes, 0))
    figure.update_yaxes(range=[0, 107], dtick=20, row=1, col=1)
    figure.update_yaxes(range=[min(*changes, 0) - pad, max(*changes, 0) + pad], row=1, col=2)
    figure.add_hline(y=0, line=dict(color=MUTED, width=1.5), row=1, col=2)
    figure.add_annotation(text=f'Menu: the {len(busiest)} airports with the most pairs. Negative ΔD: the next '
                               'flight recovered some delay. A missing bar means no pairs, not zero.',
                          x=0, y=-0.31, xref='paper', yref='paper', xanchor='left', showarrow=False,
                          font=dict(size=12, color=MUTED))
    figure.write_html(output, include_plotlyjs=True, config={'displaylogo': False, 'responsive': True})


def static(airports, total, output):
    figure = go.Figure()
    for name, bands, color in (('ATL', airports['ATL'], BLUE), ('ORD', airports['ORD'], ORANGE),
                               (ALL, total, GRAY)):
        figure.add_bar(x=BANDS, y=values(bands, 2), name=name, texttemplate='%{y:.1f}',
                       textposition='outside', textfont=dict(size=13, color=INK),
                       marker=dict(color=color, cornerradius=4))
    style(figure, title=dict(text=TITLE, x=0.03, y=0.95, font_size=22), barmode='group', bargap=0.25,
          bargroupgap=0.06, margin=dict(l=80, r=30, t=120, b=70),
          legend=dict(orientation='h', x=0, y=1.1, yanchor='middle'))
    figure.update_yaxes(range=[0, 107], dtick=20, title_text='Next departure late (%)')
    figure.write_image(output, width=1200, height=675, scale=2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='airport_ground_time.csv')
    parser.add_argument('--output', type=Path, default=FIGURES)
    args = parser.parse_args()
    data = load(args.input)
    everyone = combine(data)
    print(f'{len(data)} airports')
    for name, bands in ((ALL, everyone), ('ATL', data['ATL']), ('ORD', data['ORD'])):
        print(name, ' / '.join(f'{v:.2f}' if v is not None else '-' for v in values(bands, 2)))
    check(everyone)
    args.output.mkdir(parents=True, exist_ok=True)
    interactive(data, everyone, args.output / 'airport_chart.html')
    static(data, everyone, args.output / 'airport_atl_ord.png')
