Optional configuration files mounted read-only at `/config` in the container.

* `feeds.yaml` - your own news feed list. Copy the bundled default from
  `src/prodigy_revival/content/feeds.yaml`, edit it, and set `NEWS_FEEDS_FILE=/config/feeds.yaml`.
  It is read once, when the database has no news sources yet; after that, manage sources from
  the SysOp menu (JUMP: SYSOP, News sources).
