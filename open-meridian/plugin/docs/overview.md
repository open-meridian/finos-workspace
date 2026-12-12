# Overview

FINOS Workspace's dashboards on this deployment, read-only. The plugin serves
Workspace's front end on its own page and answers its widgets from the lake
and the instrument master, through its sidecar, at its entitlements, for the
person who opened the page.

## Its two roles

Workspace shows each connection as a folder of widgets, with an app of its
own on the Apps page. The plugin lists one connection for each source and
one for Open Meridian, each answered from the lake, as listed now: a source
the lake starts listing appears at the next load, and one it stops listing
goes.

The plugin holds two roles, and each widget is served by one of them, to
whoever holds read or write on that role:

- **signal**, the reads by source: each source's own app (below), and in
  the Open Meridian folder each dataset's age across sources, filtered to one
  source on ask, and the comparison: each source's latest rate of each pair
  two or more sources quote, side by side and each naming its dataset, with
  the highest, the lowest, the median and the spread between the highest and
  the lowest in basis points of the median.
- **reporting**, the deployment's own view, in the Open Meridian folder: the
  latest reference rates from the deployment's default sources, each naming
  the dataset the lake read it from, and the instrument lookup in the
  master.

## Each source's app

Each data plugin with a dataset this plugin is entitled to has its own
folder and app, named by its aggregator where its datasets declare one, else
by its vendor. It holds up to four widgets, chosen by the data types its
datasets declare: latest prices, price history, rates, rate history, markets
or an option chain, each read from one dataset of the source, the first with
instruments set for that widget. Each is titled by its kind and the source's
name, and names its dataset below its rows.
Quotes and recent trades are not shown yet: a live or stream dataset keeps no
rows for a one-off read.

A widget takes its instruments as a parameter, starting on those set for its
dataset where there are any. A bare word is tried first as a symbol at the
dataset's instance, `symbol:<word>@<instance>`, then as a currency or a
ticker. An instrument asked by an identifier is shown as the master
describes it. A dataset that holds nothing for them says so in a line.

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
- No widget blends two sources into one rate: a source's widget reads its
  one dataset, and the comparison shows each source's rate under its name.
- It has no sign-in, admin area or sharing of its own: the deployment signs
  people in and holds their access.
- It has no agent or copilot of its own.
- It calls no address outside the deployment.
