# Overview

FINOS Workspace's dashboards on this deployment, read-only. The plugin serves
Workspace's front end on its own page and answers its widgets from the lake
and the instrument master, through its sidecar, at its entitlements, for the
person who opened the page.

## Its two roles

The plugin holds two roles, and each widget is served by one of them, to
whoever holds read or write on that role:

- **reporting**, the deployment's own view, in the Open Meridian group: the
  latest reference rates as the deployment's sources give them by their
  priority, naming no source, and the instrument lookup in the master.
- **signal**, the reads by source, one group for each data plugin with a
  dataset listed for this plugin, named by its vendor: each source's latest
  reference rates, read from its dataset alone and naming it, and the ages of
  its datasets. A data plugin with no dataset listed has no group.

## What it reads

- The latest reference rates in the lake, the euro's cash instrument priced
  in each currency, with each rate's business date and time.
- Each dataset it may read, whether it is entitled to it, and when its source
  was last heard.
- An instrument in the deployment's master, by an identifier.

## What it does not do

- It records nothing, and keeps nothing: no database, no saved dashboard. A
  person's changes to a dashboard last while their page is open. Neither role
  records a derived series, a scenario or a quality state.
- No widget blends two sources: a source's widget reads its one dataset.
- It has no sign-in, admin area or sharing of its own: the deployment signs
  people in and holds their access.
- It has no agent or copilot of its own.
- It calls no address outside the deployment.
