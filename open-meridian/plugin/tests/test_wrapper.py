"""The wrapper, against the stand-in sidecar: the `/app` subset and nothing
else, the session from the assertion, the widgets' reads and refusals, the
levels, and the Content-Security-Policy. `meridian plugin check
--run-tests` and the fork's CI run these; none needs a deployment."""

from __future__ import annotations

import json
import re
import sys
import time
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import pytest
from meridian.testing import PageClient

sys.path.insert(0, str(Path(__file__).parent))

from standin import DATASET, VALID_ROWS, Sidecar  # noqa: E402

from workspace import api, widgets  # noqa: E402
from workspace.lake import Lake, Rate, Source  # noqa: E402
from workspace.pages import CSP, SERVED, pages, use  # noqa: E402


#: The whole subset: what the front end calls at start and on the dashboard
#: screens, found by recording a browser (open-meridian/PROVENANCE.md).
SUBSET = {
    ("GET", "/app/session"),
    ("GET", "/app/dash/validate-and-sync"),
    ("GET", "/app/data-connectors/api-source"),
    ("POST", f"/app/data-connectors/api-source/{widgets.SOURCE_ID}/request"),
    ("GET", "/app/resource-permissions"),
    ("GET", "/app/widget-plugins"),
    ("GET", "/app/widget-plugins/widgets-schema"),
}

#: Routes upstream's backend-api serves that are never served here.
NEVER = [
    ("POST", "/app/login"),
    ("POST", "/app/logout"),
    ("POST", "/app/google-auth"),
    ("POST", "/app/sign-in/google/start"),
    ("PUT", "/app/2fa"),
    ("POST", "/app/reset-password"),
    ("GET", "/admin/users"),
    ("POST", "/admin/role"),
    ("POST", "/app/dash/abc/share"),
    ("GET", "/app/user-apps/abc/shares"),
    ("POST", "/app/copilot/token"),
    ("GET", "/app/copilot-keys"),
    ("GET", "/app/custom-copilot"),
    ("POST", "/app/mcp-servers"),
    ("POST", "/app/mcp-proxy"),
    ("POST", "/app/mcp-oauth/start"),
    ("GET", "/app/workspace-mcp/tokens"),
    ("POST", "/app/workspace-mcp/bridge/session/start"),
    ("POST", "/app/files"),
    ("GET", "/app/usage"),
    ("POST", "/app/widget-plugins/report"),
    ("GET", "/plugins"),
]


@pytest.fixture(autouse=True)
def web(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<!doctype html><title>Workspace</title>")
    (tmp_path / "index.abc123.js").write_text("export {}")
    (tmp_path / "widgets-schema.json").write_text('{"$id":"urn:test","x-types":["html"],"definitions":{}}')
    monkeypatch.setattr(pages, "web", tmp_path)
    monkeypatch.setattr(api, "SCHEMA", tmp_path / "widgets-schema.json")


#: The plugin's two roles.
ROLES = ["reporting", "signal"]

#: The ECB's rates widgets' path: each reads its one dataset, by name.
ECB = "/" + quote(DATASET, safe="")


def client(sidecar: Sidecar | None = None, budget: float | None = None) -> tuple[PageClient, Sidecar]:
    sidecar = sidecar or Sidecar()
    lake = Lake() if budget is None else Lake(budget=budget)
    sidecar.bind(lake)
    sidecar.bind(lake.sources)
    use(lake)
    return PageClient(pages, sidecar, roles=ROLES), sidecar


def catalogue(c: PageClient, roles=None) -> dict:
    """Every widget served to the caller, across the connections listed to them."""
    out: dict = {}
    for each in json.loads(call(c, "GET", "/api/app/data-connectors/api-source", roles=roles).body):
        url = f"{each['url']}/widgets.json?theme=light"
        path = f"/api/app/data-connectors/api-source/{each['id']}/request"
        out.update(json.loads(call(c, "POST", path, {"url": url}, "read", roles).body))
    return out


def call(c: PageClient, method: str, path: str, body: dict | None = None, level: str = "read", roles=None):
    headers = {"x-workspace-client": "web"} if method != "GET" else {}
    from meridian.pages import Request

    import asyncio

    request = Request(
        method=method,
        path=path,
        caller=c.caller(level, roles=roles),
        plugin=c.plugin,
        body=json.dumps(body).encode() if body is not None else b"",
        headers=headers,
    )
    return asyncio.run(pages.dispatch(request))


def widget(c: PageClient, name: str, query: str = "", level: str = "read", roles=None):
    """A widget asked of its own connection: a source's widget (one naming a
    dataset or a source) of that source's, any other of Open Meridian's."""
    which = unquote(name.partition("/")[2])
    connection = widgets.OPEN_MERIDIAN
    if which:
        instance = which.partition(":")[0]
        connection = widgets.source_connection(Source(instance, instance, ()))
    url = f"{connection.url}/{name}?theme=light{query}"
    return call(
        c, "POST", f"/api/app/data-connectors/api-source/{connection.id}/request", {"url": url}, level, roles
    )


def test_the_subset_is_seven_routes_and_each_is_served() -> None:
    assert len(SUBSET) == 7
    for method, path in SUBSET:
        assert api.served(method, path), (method, path)


@pytest.mark.parametrize(("method", "path"), NEVER)
def test_workspace_identity_admin_sharing_and_agent_surface_are_never_served(method, path) -> None:
    c, _ = client()
    assert not api.served(method, path)
    assert call(c, method, "/api" + path, {}).status == 404


def test_the_session_is_the_assertions_person_and_no_one_else() -> None:
    c, _ = client()
    session = json.loads(call(c, "GET", "/api/app/session").body)
    assert session["uuid"] == "local|ada"
    assert session["username"] == "Ada Park"
    assert session["access"] == {"user_type": "User", "sharing": "none"}


def test_the_front_end_is_served_under_open_and_view_and_refused_under_manage() -> None:
    c, _ = client()
    for level in ("write", "read"):
        assert c.get("/", level).status == 302
        assert call(c, "GET", "/app/rates", level=level).status == 200
        assert call(c, "GET", "/index.abc123.js", level=level).status == 200
    assert c.get("/", "admin").status == 403
    assert call(c, "GET", "/app", level="admin").status == 403
    assert call(c, "GET", "/api/app/session", level="admin").status == 403


def test_its_own_sign_in_and_admin_pages_are_not_served() -> None:
    c, _ = client()
    for path in ("/login", "/reset-password", "/2fa", "/admin", "/admin/users", "/oauth/callback"):
        assert call(c, "GET", path).status == 404, path


def test_a_change_needs_the_pages_own_header() -> None:
    c, _ = client()
    from meridian.pages import Request

    import asyncio

    request = Request(method="POST", path="/api/app/dash/sync", caller=c.caller("read"), plugin=c.plugin, body=b"{}")
    assert asyncio.run(pages.dispatch(request)).status == 403
    assert call(c, "POST", "/api/app/dash/sync", {}).status == 200


def test_the_connections_are_the_lake_and_cannot_be_changed() -> None:
    c, _ = client()
    sources = json.loads(call(c, "GET", "/api/app/data-connectors/api-source").body)
    assert [s["url"] for s in sources] == ["http://ecb.source.meridian.invalid", "http://lake.meridian.invalid"]
    assert call(c, "POST", "/api/app/data-connectors/api-source/new", {"url": "https://x.example"}).status == 403
    assert call(c, "DELETE", f"/api/app/data-connectors/api-source/{widgets.SOURCE_ID}", {}).status == 403
    answer = call(
        c, "POST", f"/api/app/data-connectors/api-source/{widgets.SOURCE_ID}/request", {"url": "https://example.com/x"}
    )
    assert answer.status == 403


def test_the_starter_dashboards_place_every_widget_and_no_prompt_or_agent() -> None:
    c, _ = client()
    apps = [app for each in connections(c) for app in json.loads(ask(c, each, "apps.json").body)]
    placed = {item["i"] for app in apps for tab in app["tabs"].values() for item in tab["layout"]}
    assert placed == set(catalogue(c))
    assert all(app["prompts"] == [] for app in apps)
    assert widget(c, "agents.json").status == 404


def test_the_rates_table_shows_eur_usd_with_its_time_and_source() -> None:
    c, _ = client()
    rows = json.loads(widget(c, "fx_rates_table", "&raw=true").body)
    usd = next(row for row in rows if row["pair"] == "EUR/USD")
    assert usd == {
        "pair": "EUR/USD",
        "currency": "USD",
        "rate": 1.1225,
        "business_date": "2025-11-20",
        "valid_from": "2025-11-20T15:00:00Z",
        "recorded_at": "2025-11-20T16:00:00Z",
        "dataset": DATASET,
    }
    page = widget(c, "fx_rates_table").text
    assert "<td>EUR/USD</td><td class=n>1.1225</td>" in page
    assert "<svg" in widget(c, "fx_rates_chart").text


def test_with_the_entitlement_withdrawn_each_widget_shows_the_refusal_not_an_empty_table() -> None:
    # The source's own folder drops at the next listing; the deployment's
    # own rates, which read it, say why they cannot.
    c, _ = client(Sidecar(entitled=False))
    assert [each["name"] for each in connections(c)] == ["Open Meridian"]
    for name in ("fx_rates_table", "fx_rates_chart"):
        page = widget(c, name).text
        assert "data-refused" in page and "not entitled to ecb:ecb_fx" in page
        assert "<table" not in page
    assert widget(c, "fx_rates_table", "&raw=true").status == 403
    assert widget(c, "fx_rates_table" + ECB, "&raw=true").status == 403


def test_with_no_dataset_listed_the_rates_show_the_refusal_as_a_deployment_answers() -> None:
    # A deployment's sidecar lists only the datasets the plugin is entitled
    # to: with the one entitlement withdrawn, none, licensed or not.
    # The lake still says which dataset holds the rates, and the rates
    # widgets, in no source's group, name it.
    c, _ = client(Sidecar(entitled=False, listed=False))
    assert {w["category"] for w in catalogue(c).values()} == {widgets.CATEGORY}
    for name in ("fx_rates_table", "fx_rates_chart"):
        page = widget(c, name).text
        assert "data-refused" in page and "not entitled to ecb:ecb_fx, which holds the reference rates" in page
        assert "licensed to this" not in page and "<table" not in page
    assert widget(c, "fx_rates_table", "&raw=true").status == 403
    ages = c.call_tool("read_dataset_ages", {"source": ""}).data["datasets"]
    assert ages == []


def test_the_data_age_widget_is_filled() -> None:
    c, _ = client()
    rows = json.loads(widget(c, "dataset_ages", "&raw=true").body)
    assert rows[0]["dataset"] == DATASET and rows[0]["entitled"] is True
    assert rows[0]["alive_at"] == "2025-11-20T00:00:00Z" and rows[0]["age_seconds"] > 0


def test_the_data_age_widget_counts_the_rows_the_lake_holds() -> None:
    # The lake's dataset listing states each dataset's valid rows and, where
    # its data plugin records it, its liveness; it states no newest row.
    c, _ = client(Sidecar(alive_ns=0))
    rows = json.loads(widget(c, "dataset_ages", "&raw=true").body)
    assert rows[0]["valid_rows"] == VALID_ROWS and "newest_row" not in rows[0]
    assert rows[0]["alive_at"] == "" and rows[0]["age_seconds"] is None
    page = widget(c, "dataset_ages").text
    assert "Valid rows" in page and f">{VALID_ROWS}<" in page
    assert "No liveness recorded" in page and "Not heard yet" not in page


def test_the_lookup_finds_eur_usd_in_the_master() -> None:
    c, _ = client()
    rows = json.loads(widget(c, "instrument_lookup", "&query=EUR%2FUSD&raw=true").body)
    assert [row["instrument_id"] for row in rows] == ["INS-EUR", "INS-USD"]
    assert "holds no instrument" in widget(c, "instrument_lookup", "&query=ZZZ").text


def test_manage_shows_the_datasets_it_reads() -> None:
    c, _ = client()
    page = c.get("/datasets", "admin").text
    assert DATASET in page


def test_it_only_reads() -> None:
    c, sidecar = client()
    for each in catalogue(c).values():
        widget(c, each["endpoint"], "&query=EUR")
    c.get("/datasets", "admin")
    assert set(sidecar.read) <= {
        "ListDatasets", "ResolveIdentifier", "ResolveInstrument", "ListPrices", "ListSourcePriorities",
    }


def test_the_csp_reaches_only_its_own_origin() -> None:
    c, _ = client()
    directives = dict(part.split(" ", 1) for part in CSP.split("; "))
    for name in ("connect-src", "img-src", "font-src"):
        assert "https:" not in directives[name] and "wss:" not in directives[name], name
    assert directives["connect-src"] == "'self'"
    assert "frame-ancestors" not in directives
    answer = call(c, "GET", "/app")
    assert dict(answer.headers)["content-security-policy"] == CSP


def test_the_runtime_config_turns_off_every_agent_surface_and_names_the_page() -> None:
    c, _ = client()
    text = call(c, "GET", "/config.js").text
    config = json.loads(re.search(r"= (\{.*\});", text, re.S).group(1))
    assert config["copilot"]["enabled"] is False
    assert config["ui"]["showCompanionMode"] is False
    assert config["data"]["allowHtmlJsExecution"] is False
    assert config["authentication"] == {"allowEmailLogin": False, "identityProviders": [], "sendUserEmailAsHeader": False}
    assert config["whiteLabel"]["name"] == "Open Meridian workspace"
    assert config["urls"] == {"backend": "/api", "ai": ""}


#: Each read the Workspace page shows, by its widget, and the read tool that
#: answers the same on the deployment's MCP surface.
#: Each widget, by its endpoint and whether it names a dataset: its read
#: tool and the role both serve.
PARITY = {
    ("dataset_ages", False): ("read_dataset_ages", "signal"),
    ("fx_rates_table", False): ("read_fx_rates", "reporting"),
    ("fx_rates_chart", False): ("read_fx_rates", "reporting"),
    ("instrument_lookup", False): ("read_instrument", "reporting"),
    ("fx_comparison", False): ("read_fx_comparison", "signal"),
    # Each source's widgets, each reading the dataset it names.
    ("latest_prices", True): ("read_source_latest_prices", "signal"),
    ("price_history", True): ("read_source_price_history", "signal"),
    ("rates", True): ("read_source_rates", "signal"),
    ("rate_history", True): ("read_source_rate_history", "signal"),
    ("markets", True): ("read_source_markets", "signal"),
    ("option_chain", True): ("read_source_option_chain", "signal"),
}


def _kind(endpoint: str) -> tuple[str, bool]:
    name, _, which = endpoint.partition("/")
    return name, bool(which)


def test_every_read_the_page_shows_has_its_read_tool_at_the_same_levels_and_role() -> None:
    c, _ = client(Sidecar(others=("oanda:daily", "fred:fred_public", "kitchen:all", "tradier:options")))
    shown = {_kind(each["endpoint"]) for each in catalogue(c).values()}
    assert shown == set(PARITY)
    tools = {tool.name: tool for tool in pages.tools}
    for name, role in set(PARITY.values()):
        tool = tools[name]
        assert tool.reads and tool.method == "GET", name
        assert set(tool.levels) == set(SERVED), name
        assert list(tool.roles) == [role], name


def test_each_read_tool_answers_what_its_widget_shows() -> None:
    c, _ = client()
    for level in ("write", "read"):
        mastered = c.call_tool("read_fx_rates", level=level)
        shown = json.loads(widget(c, "fx_rates_table", "&raw=true").body)
        assert [{**r, "rate": Decimal(r["rate"])} for r in mastered.data["rates"]] == [
            {**r, "rate": Decimal(str(r["rate"]))} for r in shown
        ]
        # Each row names the dataset the lake read it from.
        assert {r["dataset"] for r in shown} == {DATASET} and len(shown) == 3
        ages = c.call_tool("read_dataset_ages", {"source": "ecb"}, level=level).data["datasets"]
        shown = json.loads(widget(c, "dataset_ages", "&source=ecb&raw=true").body)
        assert [a["dataset"] for a in ages] == [s["dataset"] for s in shown] == [DATASET]
        found = c.call_tool("read_instrument", {"query": "EUR/USD"}, level=level).data["found"]
        listed = json.loads(widget(c, "instrument_lookup", "&query=EUR%2FUSD&raw=true").body)
        assert [(f["instrument_id"], ", ".join(f["identifiers"])) for f in found] == [
            (each["instrument_id"], each["identifiers"]) for each in listed
        ] == [("INS-EUR", "iso4217:EUR"), ("INS-USD", "iso4217:USD")]


def test_a_read_tool_is_refused_as_its_widget_is() -> None:
    c, _ = client(Sidecar(entitled=False, listed=False))
    refused = c.call_tool("read_fx_rates")
    assert refused.status == 422 and "not entitled to ecb:ecb_fx" in refused.json["detail"]
    assert c.call_tool("read_instrument", {}).status == 422


def test_the_read_tools_are_not_served_under_manage() -> None:
    c, _ = client()
    for path in ("/tools/fx-rates", "/tools/dataset-ages", "/tools/instrument?query=EUR"):
        assert call(c, "GET", path, level="admin").status == 403, path


def test_a_browser_reads_a_read_tool_as_a_page_of_the_same_rows() -> None:
    c, _ = client()
    page = c.get("/tools/fx-rates", "read").text
    assert "EUR/USD" in page and "1.1225" in page and "<table" in page
    assert "INS-USD" in c.get("/tools/instrument", "read", query="EUR/USD").text


# Widgets grouped by source.


def test_each_data_plugin_listed_has_a_group_named_by_its_vendor() -> None:
    c, _ = client(Sidecar(others=("oanda:daily", "fred:fred_public")))
    groups: dict[str, set[str]] = {}
    for key, each in catalogue(c).items():
        groups.setdefault(each["category"], set()).add(key)
    assert groups == {
        # Each source's widgets, by the types its datasets declare.
        "European Central Bank": {"latest_prices__ecb_ecb_fx", "price_history__ecb_ecb_fx"},
        "OANDA": {"latest_prices__oanda_daily", "price_history__oanda_daily"},
        "FRED": {"rates__fred_fred_public", "rate_history__fred_fred_public"},
        # The Open Meridian group is the deployment's own view: the rates at
        # its source priority, and the master; and, across the sources, the
        # comparison and each dataset's age.
        "Open Meridian": {"fx_rates_table", "fx_rates_chart", "instrument_lookup", "fx_comparison", "dataset_ages"},
    }


def test_a_source_is_named_by_its_aggregator_where_its_datasets_declare_one() -> None:
    # FRED declares each series' publisher as its vendor, and itself as the
    # aggregator: its app is FRED's, not that sentence.
    c, _ = client(Sidecar(others=("fred:fred_public",)))
    names = {each["category"] for each in catalogue(c).values()}
    assert "FRED" in names
    assert "Each series' publisher, as FRED states it" not in names


def test_a_source_with_no_dataset_listed_has_no_group() -> None:
    c, _ = client(Sidecar(others=("fred:fred_public",)))
    assert "OANDA" not in {each["category"] for each in catalogue(c).values()}


def test_each_source_widget_reads_its_one_dataset_by_name_and_says_which() -> None:
    c, sidecar = client(Sidecar(others=("oanda:daily",)))
    oanda = "/" + quote("oanda:daily", safe="")
    rows = json.loads(widget(c, "latest_prices" + oanda, "&raw=true").body)
    assert [(r["instrument"], r["price"], r["dataset"]) for r in rows] == [("EUR", 1.1231, "oanda:daily")]
    assert "From oanda:daily" in widget(c, "latest_prices" + oanda).text
    # Every price a source's widget read named its one dataset.
    assert sidecar.asked_sources and all(len(named) == 1 for named in sidecar.asked_sources)
    described = catalogue(c)["latest_prices__oanda_daily"]
    assert described["name"] == "Latest prices: OANDA" and described["source"] == "oanda:daily"
    assert "oanda:daily" in described["description"]


def test_the_dataset_ages_widget_filters_to_one_source() -> None:
    c, _ = client(Sidecar(others=("oanda:daily", "fred:fred_public")))
    rows = json.loads(widget(c, "dataset_ages", "&source=fred&raw=true").body)
    assert [r["dataset"] for r in rows] == ["fred:fred_public"]


def test_each_source_s_app_places_its_widgets() -> None:
    c, _ = client(Sidecar(others=("oanda:daily",)))
    for each in connections(c):
        apps = json.loads(ask(c, each, "apps.json").body)
        layout = apps[0]["tabs"]["rates"]["layout"]
        assert apps[0]["name"] == each["name"]
        assert [item["i"] for item in layout] == list(json.loads(ask(c, each, "widgets.json").body))
        assert all(item["x"] + item["w"] <= 40 for item in layout)


# What the FX widgets say at View when they cannot draw.


def test_at_view_with_no_dataset_of_rates_entitled_the_table_and_chart_name_the_missing_dataset() -> None:
    c, _ = client(Sidecar(entitled=False, listed=False))
    for name in ("fx_rates_table", "fx_rates_chart"):
        page = widget(c, name, level="read").text
        assert "Refused: This plugin is not entitled to ecb:ecb_fx" in page, page
    refused = c.call_tool("read_fx_rates", level="read")
    assert refused.status == 422 and "ecb:ecb_fx" in refused.json["detail"]


@pytest.mark.parametrize("failing", ["slow", "refused"])
def test_at_view_with_the_lake_not_answering_the_page_says_so_in_a_line(failing) -> None:
    c, _ = client(Sidecar(lake=failing), budget=0.3)
    started = time.perf_counter()
    for name in ("fx_rates_table" + ECB, "fx_rates_chart" + ECB, "fx_rates_table", "dataset_ages"):
        # The view and its rows alike: an error to ask again, never a page
        # the front end would keep as the widget's data.
        for view in ("", "&raw=true"):
            answer = widget(c, name, view, level="read")
            assert answer.status == 503 and dict(answer.headers)["retry-after"] == "1", name
            said = json.loads(answer.body)["detail"]
            assert said.startswith("Not answered: The lake "), said
            assert "Traceback" not in said and "\n" not in said
    tool = c.call_tool("read_fx_rates", {"dataset": DATASET}, level="read")
    assert tool.status == 422 and tool.json["reason"] == "unavailable"
    # Each read gave up at its own time, not a minute later.
    assert time.perf_counter() - started < 10 * 0.3 * 2
    if failing == "slow":
        assert "within 0.3 s" in said


def test_a_read_the_lake_does_not_answer_once_is_a_503_to_ask_again_then_the_table() -> None:
    # The first read of the rates is past its time, the next is answered: a
    # 200 page saying "Not answered" is one the front end keeps as the
    # widget's data for its stale time; a 503 it asks again.
    c, _ = client(Sidecar(lake="slow once"), budget=0.3)
    first = widget(c, "fx_rates_table", level="read")
    assert first.status == 503, first.text
    assert dict(first.headers)["retry-after"] == "1"
    assert first.content_type == "application/json"
    assert json.loads(first.body)["detail"].startswith("Not answered: The lake did not answer")
    again = widget(c, "fx_rates_table", level="read")
    assert again.status == 200 and "<td>EUR/USD</td>" in again.text, again.text


# The two roles: who is served what.


def test_a_person_holding_only_reporting_is_served_the_open_meridian_group_alone() -> None:
    c, _ = client(Sidecar(others=("oanda:daily",)))
    served = catalogue(c, roles=["reporting"])
    assert {each["category"] for each in served.values()} == {"Open Meridian"}
    assert set(served) == {"fx_rates_table", "fx_rates_chart", "instrument_lookup"}
    assert "EUR/USD" in widget(c, "fx_rates_table", roles=["reporting"]).text
    for each in ("fx_rates_table" + ECB, "dataset_ages"):
        refused = widget(c, each, roles=["reporting"])
        assert refused.status == 403 and "signal role" in json.loads(refused.body)["detail"]
    assert c.call_tool("read_source_latest_prices", {"dataset": DATASET}, roles=["reporting"]).status == 403


def test_a_person_holding_only_signal_is_served_the_sources_groups_and_the_comparison() -> None:
    c, _ = client(Sidecar(others=("oanda:daily",)))
    served = catalogue(c, roles=["signal"])
    assert {each["category"] for each in served.values()} == {"European Central Bank", "OANDA", "Open Meridian"}
    assert {key for key, each in served.items() if each["category"] == "Open Meridian"} == {"fx_comparison", "dataset_ages"}
    for each in ("fx_rates_table", "instrument_lookup"):
        assert widget(c, each, roles=["signal"]).status == 403
    assert "1.1225" in widget(c, "latest_prices" + ECB, roles=["signal"]).text
    assert "EUR/USD" in widget(c, "fx_comparison", roles=["signal"]).text
    apps = [app for each in connections(c, roles=["signal"]) for app in json.loads(ask(c, each, "apps.json", roles=["signal"]).body)]
    assert {item["i"] for app in apps for item in app["tabs"]["rates"]["layout"]} == set(served)


def test_the_reporting_rates_read_at_the_deployment_s_source_priority() -> None:
    c, sidecar = client(Sidecar(others=("oanda:daily",)))
    widget(c, "fx_rates_table", roles=["reporting"])
    # The deployment's own view names no dataset: its source priority chooses.
    assert sidecar.asked_sources == [[]]


def test_a_rate_read_at_source_priority_names_the_dataset_the_lake_read_it_from() -> None:
    c, sidecar = client(Sidecar(others=("oanda:daily",)))
    rows = json.loads(widget(c, "fx_rates_table", "&raw=true", roles=["reporting"]).body)
    # The read names no dataset; each row says the one the lake answered from.
    assert sidecar.asked_sources == [[]]
    assert rows and {row["dataset"] for row in rows} == {DATASET}
    page = widget(c, "fx_rates_table", roles=["reporting"]).text
    assert "<th>Source</th>" in page and f"<td>{DATASET}</td>" in page, page


def test_the_rates_say_when_no_source_priority_is_set() -> None:
    none_set = "in the order the lake lists them: no source priority is set"
    c, _ = client(Sidecar())
    for name in ("fx_rates_table", "fx_rates_chart"):
        said = re.search(r"<p class='muted' data-source>(.*?)</p>", widget(c, name).text).group(1)
        assert none_set in said and "by priority" not in said, said
    c, _ = client(Sidecar(priority=(DATASET,)))
    for name in ("fx_rates_table", "fx_rates_chart"):
        said = re.search(r"<p class='muted' data-source>(.*?)</p>", widget(c, name).text).group(1)
        assert "by priority" in said and "no source priority" not in said, said


# A connection, a folder and an app for each source, and the Open Meridian one.


def connections(c: PageClient, roles=None) -> list[dict]:
    return json.loads(call(c, "GET", "/api/app/data-connectors/api-source", roles=roles).body)


def ask(c: PageClient, connection: dict, path: str, query: str = "", roles=None, url: str = ""):
    url = url or f"{connection['url']}/{path}?theme=light{query}"
    return call(
        c, "POST", f"/api/app/data-connectors/api-source/{connection['id']}/request", {"url": url}, "read", roles
    )


THREE = ("oanda:daily", "fred:fred_public")


def test_with_three_sources_listed_both_roles_are_listed_four_connections() -> None:
    c, _ = client(Sidecar(others=THREE))
    listed = connections(c)
    assert [each["name"] for each in listed] == [
        "European Central Bank", "FRED", "OANDA", "Open Meridian",
    ]
    assert len({each["id"] for each in listed}) == 4
    # No request leaves the process: no address names a host that resolves.
    assert all(urlsplit(each["url"]).hostname.endswith(".invalid") for each in listed)
    folders = {each["name"]: set(json.loads(ask(c, each, "widgets.json").body)) for each in listed}
    assert folders == {
        "European Central Bank": {"latest_prices__ecb_ecb_fx", "price_history__ecb_ecb_fx"},
        "OANDA": {"latest_prices__oanda_daily", "price_history__oanda_daily"},
        "FRED": {"rates__fred_fred_public", "rate_history__fred_fred_public"},
        "Open Meridian": {"fx_rates_table", "fx_rates_chart", "instrument_lookup", "fx_comparison", "dataset_ages"},
    }


def test_holding_only_reporting_one_connection_is_listed_with_the_reporting_widgets() -> None:
    c, _ = client(Sidecar(others=THREE))
    listed = connections(c, roles=["reporting"])
    assert [each["name"] for each in listed] == ["Open Meridian"]
    served = json.loads(ask(c, listed[0], "widgets.json", roles=["reporting"]).body)
    assert set(served) == {"fx_rates_table", "fx_rates_chart", "instrument_lookup"}
    # A source's connection is not listed to them, and is refused.
    ecb = next(each for each in connections(c) if each["name"] == "European Central Bank")
    assert ask(c, ecb, "widgets.json", roles=["reporting"]).status == 403


def test_holding_only_signal_the_open_meridian_folder_holds_the_comparison_alone() -> None:
    c, _ = client(Sidecar(others=THREE))
    listed = {each["name"]: each for each in connections(c, roles=["signal"])}
    assert set(listed) == {"European Central Bank", "FRED", "OANDA", "Open Meridian"}
    served = json.loads(ask(c, listed["Open Meridian"], "widgets.json", roles=["signal"]).body)
    assert set(served) == {"fx_comparison", "dataset_ages"}


def test_a_source_s_widget_through_another_source_s_connection_is_refused() -> None:
    c, _ = client(Sidecar(others=THREE))
    listed = {each["name"]: each for each in connections(c)}
    ecb, oanda = listed["European Central Bank"], listed["OANDA"]
    assert ask(c, ecb, "latest_prices" + ECB, "&raw=true").status == 200
    assert ask(c, oanda, "latest_prices" + ECB, "&raw=true").status == 403
    assert ask(c, oanda, "dataset_ages").status == 403
    # Nor through the Open Meridian connection, nor at another's address.
    assert ask(c, listed["Open Meridian"], "latest_prices" + ECB).status == 403
    assert ask(c, oanda, "", url=f"{ecb['url']}/latest_prices{ECB}").status == 403
    # A connection not listed is refused.
    unlisted = {"id": "source-nowhere", "url": "http://nowhere.source.meridian.invalid"}
    assert ask(c, unlisted, "widgets.json").status == 403


def test_a_source_that_stops_being_listed_or_entitled_drops_its_connection_and_a_new_one_appears() -> None:
    c, _ = client(Sidecar(others=("oanda:daily",)))
    assert "OANDA" in [each["name"] for each in connections(c)]
    c, _ = client(Sidecar(entitled=False, others=("oanda:daily",)))
    assert "European Central Bank" not in [each["name"] for each in connections(c)]
    c, _ = client(Sidecar(others=THREE))
    assert "FRED" in [each["name"] for each in connections(c)]


def test_apps_json_answers_one_app_per_folder_the_caller_can_see() -> None:
    c, _ = client(Sidecar(others=THREE))
    for roles, expected in (
        (None, 4), (["signal"], 4), (["reporting"], 1),
    ):
        apps = []
        for each in connections(c, roles=roles):
            mine = json.loads(ask(c, each, "apps.json", roles=roles).body)
            assert [app["name"] for app in mine] == [each["name"]]
            placed = {item["i"] for tab in mine[0]["tabs"].values() for item in tab["layout"]}
            assert placed == set(json.loads(ask(c, each, "widgets.json", roles=roles).body))
            apps.extend(mine)
        assert len(apps) == expected, roles


def test_the_comparison_shows_each_source_s_rate_the_extremes_the_spread_and_the_median() -> None:
    c, _ = client(Sidecar(others=THREE))
    om = next(each for each in connections(c) if each["name"] == "Open Meridian")
    rows = json.loads(ask(c, om, "fx_comparison", "&raw=true").body)
    # EUR/GBP and EUR/JPY are quoted by the ECB alone: not shown.
    assert {row["pair"] for row in rows} == {"EUR/USD"}
    assert [(row["dataset"], row["rate"]) for row in rows] == [("ecb:ecb_fx", 1.1225), ("oanda:daily", 1.1231)]
    usd = rows[0]
    assert (usd["highest"], usd["lowest"], usd["median"], usd["spread_bp"]) == (1.1231, 1.1225, 1.1228, 5.34)
    assert usd["time"] == "15:00:00Z" and usd["business_date"] == "2025-11-20"
    page = ask(c, om, "fx_comparison").text
    assert "EUR/USD" in page and "Spread (bp)" in page and "EUR/GBP" not in page


def test_the_comparison_skips_a_pair_one_source_quotes_and_labels_an_inverted_pair() -> None:
    def rate(pair: str, value: str, dataset: str) -> Rate:
        return Rate(pair, pair.split("/")[1], Decimal(value), "2025-11-20", "2025-11-20T15:00:00Z",
                    "2025-11-20T16:00:00Z", dataset)

    rows = widgets.compare([
        rate("EUR/USD", "1.25", "a:x"),
        rate("USD/EUR", "0.8", "b:y"),
        rate("EUR/GBP", "0.87", "a:x"),
    ])
    assert {row.pair for row in rows} == {"EUR/USD"}
    by = {row.dataset: row for row in rows}
    assert by["a:x"].rate == Decimal("1.25") and by["a:x"].quoted == "EUR/USD"
    assert by["b:y"].rate == Decimal("1.25") and by["b:y"].quoted == "USD/EUR, inverted"
    assert by["b:y"].spread_bp == Decimal("0.00")


def test_the_comparison_tool_answers_what_its_widget_shows_and_signal_alone_reaches_it() -> None:
    c, _ = client(Sidecar(others=THREE))
    om = next(each for each in connections(c) if each["name"] == "Open Meridian")
    shown = json.loads(ask(c, om, "fx_comparison", "&raw=true").body)
    for level in ("write", "read"):
        answered = c.call_tool("read_fx_comparison", level=level)
        assert answered.status == 200 and answered.outcome == "unchanged"
        assert answered.data["not_read"] == []
        numbers = ("rate", "highest", "lowest", "median", "spread_bp")
        assert [{**r, **{k: Decimal(r[k]) for k in numbers}} for r in answered.data["pairs"]] == [
            {**r, **{k: Decimal(str(r[k])) for k in numbers}} for r in shown
        ]
    tool = next(each for each in pages.tools if each.name == "read_fx_comparison")
    assert list(tool.roles) == ["signal"]


def test_the_comparison_names_each_row_s_dataset_and_says_what_its_spread_is() -> None:
    c, _ = client(Sidecar(others=THREE))
    om = next(each for each in connections(c) if each["name"] == "Open Meridian")
    header = re.compile(r"<th[^>]*>\s*Dataset\s*</th>")
    page = ask(c, om, "fx_comparison").text
    assert header.search(page) and "ecb:ecb_fx" in page and "oanda:daily" in page
    assert "basis points of the median" in page
    assert "basis points of the median" in widgets.COMPARISON["description"]
    tool_page = c.get("/tools/fx-comparison", "read").text
    assert header.search(tool_page) and "ecb:ecb_fx" in tool_page
    tool = next(each for each in pages.tools if each.name == "read_fx_comparison")
    assert "basis points of the median" in tool.description


def test_two_instances_differing_only_in_punctuation_have_two_addresses() -> None:
    def url(instance: str) -> str:
        return widgets.source_connection(Source(instance, instance, ())).url

    assert url("ecb-1") != url("ecb.1")
    assert url("ecb") != url("ECB") and url("a-b") != url("a--b") != url("a_b")
    assert widgets.source_connection(Source("ecb-1", "x", ())).id != widgets.source_connection(Source("ecb.1", "x", ())).id
    assert url("ecb") == "http://ecb.source.meridian.invalid"
    assert url("ecb-1") == "http://ecb-1.source.meridian.invalid"
    for instance in ("ecb.1", "ECB", "a_b", "Ünï code", "x" * 90 + ".y"):
        host = urlsplit(url(instance)).hostname or ""
        assert host.endswith(".source.meridian.invalid"), host
        assert all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split(".")), host


def test_the_comparison_leaves_out_a_dataset_that_holds_no_rate_of_the_euro() -> None:
    c, _ = client(Sidecar(others=("oanda:daily", "alpaca:daily")))
    om = next(each for each in connections(c) if each["name"] == "Open Meridian")
    page = ask(c, om, "fx_comparison").text
    assert "EUR/USD" in page and "Not read" not in page and "alpaca:daily" not in page
    answered = c.call_tool("read_fx_comparison", level="read")
    assert answered.status == 200 and answered.data["not_read"] == []
    assert {row["dataset"] for row in answered.data["pairs"]} == {"ecb:ecb_fx", "oanda:daily"}


def test_the_comparison_leaves_out_a_dataset_whose_source_states_nothing_for_the_euro() -> None:
    c, _ = client(Sidecar(others=("oanda:daily", "quiet:daily")))
    answered = c.call_tool("read_fx_comparison", level="read")
    assert answered.status == 200 and answered.data["not_read"] == []
    tool = c.call_tool("read_source_latest_prices", {"dataset": "quiet:daily", "instruments": "EUR"}, level="read")
    assert tool.status == 200 and tool.data["rows"] == []
    assert tool.data["note"] == "quiet:daily holds no prices for EUR yet (its source states nothing for it)."


def test_the_comparison_still_says_a_dataset_past_its_time_was_not_read() -> None:
    c, _ = client(Sidecar(others=("oanda:daily", "late:daily")), budget=0.3)
    om = next(each for each in connections(c) if each["name"] == "Open Meridian")
    page = ask(c, om, "fx_comparison").text
    assert "EUR/USD" in page and "Not read: late:daily" in page
    answered = c.call_tool("read_fx_comparison", level="read")
    assert [line.split(":", 2)[:2] for line in answered.data["not_read"]] == [["late", "daily"]]


def test_read_source_fx_rates_is_retired_and_a_dataset_holding_none_says_so_in_a_line() -> None:
    # Its widget went with the per-source FX rates; the latest prices read
    # one dataset by name in its place.
    assert "read_source_fx_rates" not in {tool.name for tool in pages.tools}
    c, _ = client(Sidecar(others=("alpaca:daily",)))
    tool = c.call_tool("read_source_latest_prices", {"dataset": "alpaca:daily", "instruments": "EUR"}, level="read")
    assert tool.status == 200 and tool.data["rows"] == []
    assert tool.data["note"] == "alpaca:daily holds no prices for EUR yet (not covered by any dataset)."
    assert "did not answer" not in tool.data["note"]
