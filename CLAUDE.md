# blog.i544c.com

Personal tech blog. Pelican static site; `docs/` is the published output and
GitHub Pages serves it from `main`, so a feature branch does not deploy.

## Git identity — check before every commit

This is a **personal** repo. Commits must be authored as:

```
Isaac Park <is9117@me.com>
```

Already set in `.git/config` (repo-local, so it cannot leak into work repos):

```
git config --local user.name  "Isaac Park"
git config --local user.email "is9117@me.com"
```

**Never commit here with a work or company account.** This machine is also used
for company repos and there is no global `user.email` set, so git will silently
fall back to a `$USER@$(hostname).local` address if the local config is ever
lost. That happened to commits `b880994..2d3b95d` (2026-08-19/20), which were
later rewritten to the identity above.

Before any commit, confirm:

```
git config user.email        # must print is9117@me.com
```

If it prints anything else, stop and fix the local config — do not commit.

## Build

```
make html      # local preview  (pelicanconf.py, SITEURL="")
make publish   # production     (publishconf.py, SITEURL=https://blog.i544c.com)
```

`make publish` sets `DELETE_OUTPUT_DIRECTORY = True`, so it wipes and
regenerates `docs/`. After it runs, verify `docs/CNAME` still exists.

## SEO invariants — do not regress these

- Articles and page 1 of `/` are `index,follow`. Every listing view
  (pagination, `/tag/`, `/category/`, `/author/`, archives) is `noindex,follow`
  and excluded from the sitemap. Set in `themes/pelican-hyde/templates/base.html`.
- `robots.txt` has **no** `Disallow`. A blocked URL is never fetched, so its
  `noindex` is never read.
- `Summary:` in each post's front matter drives the meta description
  (truncated at 160 chars), the homepage/tag card blurb (300), and the feed
  `<summary>`. Keep it a real 120-160 char sentence, not a title fragment.
- `plugins/feed_summary.py` strips `<content>` from Atom entries. Without it
  `feeds/all.atom.xml` grows to several MB.
