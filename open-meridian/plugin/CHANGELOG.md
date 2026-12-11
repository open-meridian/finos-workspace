# Changelog

## 0.7.3

- Changed: a source's widgets are titled by its name, such as "Rates: U.S. Department of the Treasury"; the dataset each reads is in its description and below its rows.
- Changed: an instrument a widget's parameter names by an identifier, such as a series by its publisher's symbol, is shown as the deployment's master describes it.
- Changed: a Rates widget whose rows are all of one series names it once, above the chart, with the kind its curve draws, instead of in a column.

## 0.7.2

- Fixed: a widget whose read the lake does not answer is asked again, and shows its rows once answered; its view kept "Not answered" for 15 minutes before.
- Changed: the Open Meridian group's rates table names each row's dataset, in its view, its rows and `read_fx_rates`.
- Changed: the Open Meridian group's rates say when the deployment has set no source priority: the lake then reads the datasets in the order it lists them.

## 0.7.1

- Fixed: the instrument lookup and `read_instrument` find an instrument by its ID as typed (a lower-case UUID too), a three-letter ticker that is no currency code, a FIGI held as a share-class FIGI, and a word by its symbol at a source the plugin reads, such as TQQQ.

## 0.7.0

- SDK 0.38.0, contract 31: runs on a core of contract 31, which refuses older plugins.

## 0.6.2

- Fixed: FRED's rate widgets open on the FOMC target range from its public-domain dataset, the dataset FRED records it in.

## 0.6.1

- Fixed: Fed Board's rate widgets start on the Treasury par yield curve and NY Fed's on SOFR, so no two Federal Reserve sources open on the same rate.

## 0.6.0

- `read_source_fx_rates` is retired: its widget went in 0.5.0, and `read_source_latest_prices` covers it.
- New read tools, one for each kind of source widget: `read_source_latest_prices`, `read_source_price_history`, `read_source_rates`, `read_source_rate_history`, `read_source_markets` and `read_source_option_chain`.
- Each dataset's widgets start on instruments set for that dataset and widget; a dataset with none starts empty and says so in a line.
- In a source's widget, a bare word is tried first as `symbol:<word>@<the dataset's instance>`, then as a currency or a ticker.
- Quotes and Recent trades are left out of every source's app: a one-off read finds no rows in a live or stream dataset.
- Known: Quotes and recent trades return when standing wants are served.
- The Apps page has no filter by backend, and a source's app card offers no Delete Backend: the plugin decides the sources.

## 0.5.0

- Each source's app holds three or four widgets, chosen by the data types its datasets declare: Latest prices, Price history, Quotes, Recent trades, Rates, Rate history, Markets or Option chain, each reading one dataset of the source by name.
- A source's widget takes its instruments as a parameter, starting on a default for the source where it has one; a dataset that holds nothing for them says so in one line naming it, never as a refusal.
- The per-source FX-rates and dataset-ages widgets are gone: a source with no rate of the euro no longer opens on a refusal.
- Dataset ages is one widget in the Open Meridian app, across sources, with a source filter.
- Each source's card says what its app shows.
- A source is named by its datasets' aggregator where they declare one (FRED), else by their vendor.
- No connection address or connection control is drawn: no address beside a folder or as a widget's description, no Add Data, no per-backend checkbox or delete, and no Connections page; the Widgets Library lists the sources with no "Backend Widgets" heading. The build check refuses a chunk holding Add Data.

## 0.4.0

- The comparison leaves out a dataset that holds no rate of the euro; "Not read" names real failures alone.
- One dataset that holds no rate of the euro says so, not that it did not answer.
- The comparison and `read_fx_comparison` name each row's dataset, and say the spread is in basis points of the median.
- Two sources whose instances differ only in punctuation or case each get their own connection and address.
- The Workspace offers no 2FA, account deletion or log out of its own: the deployment admin manages access and sign-in.
- Clear All Dashboards reloads the Workspace instead of signing out.
- The dataset ages show each dataset's valid rows, as the lake counts them, and say where no liveness is recorded.
- `read_dataset_ages` answers each dataset's `valid_rows` in place of `newest_row`, which the lake's listing never stated.
- Each source has its own connection, folder and app, named by its vendor; Open Meridian has its own.
- A source the lake starts or stops listing appears or goes at the next load, with no change to the plugin.
- New widget in the Open Meridian folder: each source's rate of each pair two or more quote, with the highest, lowest, median and spread.
- New read tool `read_fx_comparison`, answering what the comparison widget shows.
- Table rows stay on one line, and each rate's time reads HH:MM:SSZ.
- A widget asked through another source's connection is refused.

## 0.3.0

- The instrument lookup reads a pair's two codes side by side: a pair takes as long as one code.
- The plugin holds two roles: `reporting` for the deployment's own view, `signal` for the reads by source.
- The widgets come in groups: one for each data plugin with a dataset listed, named by its vendor, and the Open Meridian group.
- Each source's rates table and chart read its one dataset by name and say which; no widget blends two sources.
- The Open Meridian group holds the rates at the deployment's source priority, naming no source, and the instrument lookup.
- Each source's group has a dataset ages widget of its own datasets.
- A person is served the groups of the roles they hold a level on, and refused another role's widgets and tools.
- New read tool `read_source_fx_rates`; `read_fx_rates` reads at the deployment's source priority; `read_dataset_ages` takes a source.
- With no dataset of reference rates entitled, the rates widgets name the dataset that holds them.
- A read the lake does not answer within 15 seconds, or fails, is said in a line, with no stack trace.
