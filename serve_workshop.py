import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from bench.web import make_station_handler
from handoff.desk_web import make_desk_handler
from web_support import esc


def with_station_link(handler, station_url):
    class WorkshopDesk(handler):
        def dispatch(self, method, route, fields):
            status, body = super().dispatch(method, route, fields)
            if (method, route) == ("GET", "/") and isinstance(body, str):
                link = f"<p><a href=\"{esc(station_url)}\">打开套印工位</a></p>"
                body = body.replace("</main>", link + "</main>", 1)
            return status, body

    return WorkshopDesk


def main():
    parser = argparse.ArgumentParser(description="启动带班台和套印工位")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--desk-db", type=Path, default=Path("desk.sqlite3"))
    parser.add_argument("--station-db", type=Path, default=Path("station.sqlite3"))
    args = parser.parse_args()
    if args.desk_db.resolve() == args.station_db.resolve():
        parser.error("带班台与工位需要各自的数据库")

    with ThreadingHTTPServer((args.host, args.port), make_desk_handler(args.desk_db)) as desk:
        desk_url = f"http://{args.host}:{desk.server_address[1]}"
        with ThreadingHTTPServer((args.host, 0), make_station_handler(args.station_db, desk_url)) as station:
            station_url = f"http://{args.host}:{station.server_address[1]}"
            desk.RequestHandlerClass = with_station_link(desk.RequestHandlerClass, station_url)
            worker = Thread(target=station.serve_forever, daemon=True)
            worker.start()
            try:
                print(f"带班台 {desk_url}/  工位 {station_url}/", flush=True)
                desk.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                station.shutdown()
                worker.join()


if __name__ == "__main__":
    main()
