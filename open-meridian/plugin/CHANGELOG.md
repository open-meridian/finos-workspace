# Changelog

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
