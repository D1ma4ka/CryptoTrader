from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json

import pytest

from signallab.server import create_server, history, paper


def test_api_is_local_and_separated(tmp_path):
    with create_server(0) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        address, port = server.server_address
        assert address == "127.0.0.1"
        url = f"http://{address}:{port}"
        try:
            for name in ("trend", "ridge", "passive", "hold", "cash"):
                data = json.load(urlopen(f"{url}/api/demo/{name}/2026-06"))
                run = server.report["runs"][name]
                assert data["rows"][-1]["equity"] == str(run["equity"])
                assert len(data["rows"]) == 48
                assert data["dataset"] == "СИНТЕТИКА"
            for path in ("/api/demo/trend/2026-07", "/api/demo/trend/2026-12", "/.git/config"):
                with pytest.raises(HTTPError) as error:
                    urlopen(url + path)
                assert error.value.code == 404
            with pytest.raises(HTTPError) as error:
                urlopen(Request(url + "/api/history", headers={"Host": "invalid.local"}))
            assert error.value.code == 403
        finally:
            server.shutdown()
    assert paper(tmp_path)["rows"] == [] and "report" not in history(tmp_path)


def test_positions_include_prior_month():
    from decimal import Decimal
    from signallab.baselines import compare
    from signallab.dashboard import section

    rows = section(compare(), "passive", "2026-06")["rows"]
    for row in rows:
        assert all(q > 0 for q in row["positions"].values())
        value = sum(row["positions"][d["pair"]] * Decimal(d["price"]) for d in row["decisions"])
        assert row["cash"] + value == row["equity"]
