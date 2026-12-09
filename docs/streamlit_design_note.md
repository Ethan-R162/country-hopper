# Design note: what Streamlit can't do, and whether to leave it

Written after the Dec 2026 redesign (theme, Inter font, hero, stat boxes, trip cards, dark mode).

## What we could do inside Streamlit
- A full light and dark theme in `.streamlit/config.toml`. The visitor's device picks the theme.
- A self-hosted font. There are no Google Fonts calls, so visitors' IP addresses don't go to Google.
- Our own HTML and CSS for the hero, stat boxes, trip headers and empty states (`site_style.py`).
- The page title, favicon and link-preview tags, patched into Streamlit's `index.html` at build time (`patch_streamlit_head.py`).

## What Streamlit can't do, or does badly
1. **The first load is slow and blank.** The page is an empty shell until the Python server connects over a websocket. On Render's free plan it also has to wake up first, which takes 30–60 s. Search engines and link previews see no content, only the `<head>` tags we patch in.
2. **Every click reruns the whole script on the server.** Opening an expander, changing a field or switching tabs makes a network round trip. On 0.1 CPU this feels sluggish. A browser app could do most of this instantly.
3. **There are no real routes or pages per trip.** A "trip details" page has to be an expander or a query parameter, not `/trip/123`. Back and forward buttons don't behave the way people expect.
4. **Layout control is limited.** Columns stack on phones in a fixed way, and there is no grid or sticky elements. We can't style a widget from inside it. Our CSS targets Streamlit's internal `data-testid` names, which can change between versions, so the CSS has to be re-checked after each upgrade.
5. **Widgets stay Streamlit widgets.** The date range picker, multiselect and slider can be recoloured but not redesigned. For example, there is no chips-style country picker with region buttons inside it.
6. **The `<head>` is fixed.** We can't set a different title or preview per shared plan.
7. **Each visitor holds a server session (memory and a websocket).** That limits how many people at once the free plan can serve.

## Would moving the frontend off Streamlit be worth it?
**Not now. Maybe later, when traffic is real.** The site works, it looks like a product now, and the data flow (site.db, read-only) wouldn't change. A move costs roughly 25–40 hours. That's most of the winter-break budget, spent on looks instead of features.

It becomes worth it when one of these is true:
- Visitors leave during the cold start or on the slow first load. Render analytics or affiliate click-through would show it.
- Shared links need their own previews ("16 countries for €1,500"), or search engines need to index the pages.
- More than a few dozen people use the site at once.

If it happens, this is the cheapest path:
- **Backend:** FastAPI, reusing `site_data.py` and `maximizer.py` unchanged. One `/plan` endpoint that returns JSON.
- **Frontend:** static HTML with a small framework (or plain JS), hosted free as a static site. Only the plan call hits Python.
- The ".ics", share links, map (Plotly.js) and trip cards all port directly. `site_style.py`'s CSS is a starting point.
