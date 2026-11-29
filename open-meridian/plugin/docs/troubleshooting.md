# Troubleshooting

- **"Refused: This plugin is not entitled to …"**: a deployment admin
  entitles it on Data sources. The line names the dataset that holds the
  reference rates, where the lake says which.
- **"Not answered: The lake did not answer …"**: the lake took longer than
  the widget waits, or failed to answer. Try again shortly; if it goes on,
  the deployment's admin looks at the lake's health.
- **"The lake holds no reference rate yet."**: the data plugin has recorded
  none yet, or the master holds no cash instrument for the euro.
- **A source's group is missing**: no dataset of that data plugin is listed
  for this plugin, or the person holds no level on the signal role.
- **The Open Meridian group is missing**: the person holds no level on the
  reporting role.
- **The page says to open it from the dashboard**: it is reached through the
  plugin's area on the dashboard, under Open or View.
