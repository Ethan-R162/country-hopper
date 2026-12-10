"""'What does more budget buy?': new countries at budgets from half to double the user's.

The numbers come from maximizer.budget_curve (quick estimates from the trips already built),
so the chart costs no extra planning time on the slow server.
"""
import plotly.graph_objects as go

FACTORS = (0.5, 0.75, 1.25, 1.5, 2)   # at most 5 extra budgets, so it stays fast


def curve_budgets(budget):
    """The other budgets to estimate, rounded to €50, within the site's 100-20,000 limits."""
    out = {min(20000, max(100, round(budget * f / 50) * 50)) for f in FACTORS}
    out.discard(int(budget))
    return tuple(sorted(out))


def takeaway(curve, budget):
    """One line such as '+€400 → at least 2 more countries', or None if more money adds none."""
    here = next((n for b, n, _ in curve if b == budget), None)
    if here is None:
        return None
    for b, n, _ in curve:
        if b > budget and n > here:
            more = n - here
            return (f"+€{b - budget:,.0f} → at least {more} more {'country' if more == 1 else 'countries'}"
                    f" ({n} in total)")
    return None


def budget_chart(curve, budget, dark=False):
    """Bar chart: one bar per budget, the user's budget in the accent colour."""
    accent = "#2DD4BF" if dark else "#0F766E"
    other = "#475569" if dark else "#94A3B8"
    text = "#E5E9F0" if dark else "#0F172A"
    muted = "#A7B1C2" if dark else "#475569"
    grid = "#243049" if dark else "#E2E8F0"
    labels = [f"€{b:,.0f}" for b, _, _ in curve]
    counts = [n for _, n, _ in curve]
    fig = go.Figure(go.Bar(
        x=labels, y=counts,
        marker=dict(color=[accent if b == budget else other for b, _, _ in curve], cornerradius=4),
        text=[str(n) if b == budget else "" for b, n, _ in curve], textposition="outside",
        textfont=dict(color=text, size=13),
        customdata=[[f"€{spent:,.0f}", "your budget" if b == budget else "estimate: at least"]
                    for b, _, spent in curve],
        hovertemplate="%{x}: %{customdata[1]} %{y} new countries<br>uses about %{customdata[0]}"
                      "<extra></extra>",
    ))
    fig.update_layout(
        height=220, margin=dict(l=8, r=8, t=16, b=8), bargap=0.35,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, sans-serif", color=muted, size=12),
        xaxis=dict(fixedrange=True, showgrid=False, tickfont=dict(color=muted)),
        yaxis=dict(fixedrange=True, gridcolor=grid, zeroline=False, rangemode="tozero",
                   title=dict(text="new countries", font=dict(size=11, color=muted))),
        showlegend=False, hoverlabel=dict(font=dict(family="Inter, sans-serif")),
    )
    return fig
