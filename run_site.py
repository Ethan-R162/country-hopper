"""
Starts the website and warms it up, so the first visitor after a deploy or a wake-up
doesn't wait for the slow start-up work.

    python run_site.py --server.port 8501      # same options as "streamlit run app.py"

Without this, the first visitor waited for all of it (about 20 s at Render's 0.1 core):
importing OR-Tools, downloading site.db and reading the flights. Here a background thread
does it while the server starts. Streamlit itself still starts at once, so Render sees the
port open as usual. Nothing here calls an API: it only downloads site.db (see site_data.py).
"""

import sys
import threading
import time


def warm_up():
    """Do the first visitor's slow work now: imports, site.db, flights for each home."""
    t = time.perf_counter()
    try:
        # The slow imports app.py needs. Python keeps a module once imported, so app.py's
        # own imports are then instant. maximizer imports OR-Tools: ~5 s at 0.1 core.
        import plotly.graph_objects  # noqa: F401
        import explore, maximizer, site_chart, site_map, stopover_finder  # noqa: F401,E401
        # Plotly loads a chart type's code the first time one is drawn (~1 s at 0.1 core).
        site_map.world_map({"DK"}, {"DE"}, {"DK": "Denmark", "DE": "Germany"}, {})
        site_chart.budget_chart([(750, 8, 700), (1500, 16, 1450)], 1500, dark=False)
        import site_data
        from homes import site_homes
        path = site_data.db_path()
        conn = site_data.connect(path)
        homes = site_homes(conn)
        conn.close()
        for home in homes:  # the default home (CPH) comes first in homes.py
            site_data.legs_for(path, home.airports)
        print(f"warm-up done in {time.perf_counter() - t:.1f}s ({len(homes)} homes)", flush=True)
    except Exception as e:  # never stop the site: the first visitor just does the work instead
        print(f"warm-up skipped: {e!r}", flush=True)


def main():
    from streamlit.web import cli  # import Streamlit first, so the port opens as early as before
    threading.Thread(target=warm_up, name="warm-up", daemon=True).start()
    sys.argv = ["streamlit", "run", "app.py", *sys.argv[1:]]
    sys.exit(cli.main())


if __name__ == "__main__":
    main()
