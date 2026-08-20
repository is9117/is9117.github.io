# This file is only used if you use `make publish` or
# explicitly specify it as your config file.

import os
import sys

sys.path.append(os.curdir)
from pelicanconf import *

# If your site is available via HTTPS, make sure SITEURL begins with https://
SITEURL = "https://blog.i544c.com"
RELATIVE_URLS = False

# Existing feed URLs are kept as-is so current subscribers are not broken.
# An RSS mirror is added because some readers (and Search Console, which
# accepts a feed as a sitemap) prefer it.
FEED_ALL_ATOM = "feeds/all.atom.xml"
FEED_ALL_RSS = "feeds/all.rss.xml"
CATEGORY_FEED_ATOM = "feeds/{slug}.atom.xml"

# Inherited from pelicanconf, restated here because it is what keeps the
# published feeds small: summaries only, newest 20 entries.
FEED_SUMMARY_ONLY = True
RSS_FEED_SUMMARY_ONLY = True
FEED_MAX_ITEMS = 20

DELETE_OUTPUT_DIRECTORY = True

# Following items are often useful when publishing

# DISQUS_SITENAME = ""
# GOOGLE_ANALYTICS = ""
