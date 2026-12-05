# Pages

- **Workspace**, under Open and View: Workspace's dashboards. Its Apps page
  holds one app for each folder the person is served: one for each source,
  named by its vendor, and "Open Meridian".
- **Datasets**, under Manage: each dataset the plugin reads, and whether it
  is entitled to it.

Each read the Workspace page shows is also a read tool on the deployment's
MCP surface, under Open and View as the page is, served by the same role as
its widget: `read_fx_rates` (the Open Meridian folder's rates table and chart)
and `read_instrument` (the instrument lookup) by reporting;
`read_dataset_ages` (the Open Meridian folder's dataset ages),
`read_fx_comparison` (the Open Meridian folder's comparison across sources)
and one for each kind of source widget by signal: `read_source_latest_prices`,
`read_source_price_history`, `read_source_rates`, `read_source_rate_history`,
`read_source_markets` (event contracts) and `read_source_option_chain`. A
source widget's tool takes the dataset and the instruments, starting on the
widget's own. Each answers what its widget shows, its rows or its one line,
and is refused as its widget is.

Workspace's own UI works at widths from 375 px with no sideways scroll.
