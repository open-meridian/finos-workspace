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
`read_source_fx_rates` (one dataset's rates of the euro),
`read_dataset_ages` (the Open Meridian folder's dataset ages) and
`read_fx_comparison` (the Open Meridian folder's comparison across sources) by
signal. Each answers what its widget shows, and is refused as its widget is. A
source's own widgets have no read tool of their own yet.

Workspace's own UI works at widths from 375 px with no sideways scroll.
