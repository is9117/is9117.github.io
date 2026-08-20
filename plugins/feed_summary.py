"""Emit summary-only Atom feeds.

Pelican has ``RSS_FEED_SUMMARY_ONLY`` (default ``True``) but no Atom
equivalent: :meth:`pelican.writers.Writer._add_item_to_the_feed` always calls
``item.get_content()`` for Atom entries. On this blog that produced a 7.4 MB
``feeds/all.atom.xml`` and a 6.6 MB ``feeds/backend.atom.xml``, because a
single article renders to 4.3 MB of syntax-highlighted HTML.

Capping ``FEED_MAX_ITEMS`` is not a fix — the heavy article simply slides back
into the window as new posts push it down. So instead we drop ``<content>``
from every Atom entry after the feed is built and keep ``<summary>``, which
Pelican has already populated from each article's ``Summary:`` metadata.

Set ``FEED_SUMMARY_ONLY = False`` to restore full-content Atom feeds.
"""

from pelican.plugins import signals


def strip_atom_content(context, feed=None):
    if feed is None or not context.get("FEED_SUMMARY_ONLY", True):
        return

    for item in getattr(feed, "items", []):
        content = item.get("content")
        if not content:
            continue
        # Pelican blanks `description` when it is identical to the content
        # (see writers.Writer._add_item_to_the_feed). Dropping content in that
        # case would leave an entry with no body at all, so promote it instead.
        if not item.get("description"):
            item["description"] = content
        item["content"] = None


def register():
    signals.feed_generated.connect(strip_atom_content)
