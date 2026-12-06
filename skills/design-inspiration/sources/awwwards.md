# Awwwards

**Best for:** whole websites at award-level craft, covering layout, navigation,
scroll and page motion.

**Access:** WebFetch or curl. No browser and no login needed, and listings are
server-rendered. Under the sandbox, pass
`allowed_domains: ["www.awwwards.com", "assets.awwwards.com"]`.

## URLs

- Search: `https://www.awwwards.com/websites/?text=<query>`
- Search plus colour: `...&palette=%23B42625`
- Tag, category or technology: `/websites/<slug>/`, for example `/websites/3d/`, `/websites/webgl/`
- Award tiers: `/websites/nominees/`, `/websites/honorable/`
- Entry: `/sites/<slug>`
- Pagination: not seen on the first page. Look for `?page=` links before assuming more pages exist.

## Extracting

WebFetch shows placeholder thumbnails because they're lazy-loaded. The real URLs
are in `data-srcset` in the raw HTML:

```bash
curl -s "https://www.awwwards.com/websites/?text=editorial" \
  | grep -oE 'data-srcset="[^"]+"' | grep -oE 'https://[^ ]+thumb_880_660[^ ]+'
```

`thumb_880_660` is the 2× size. An entry page's `og:image` is the full
screenshot (about 500 KB). Get names, entry links and live-site URLs with WebFetch. Both
appear in page order.

## Credits

Entry pages name the studio. Link the entry and the live site.

## Limits

- `?text=` matches site names and descriptions, not what's on screen, so
  results can be noisy.
- Thumbnails are static, which makes it weak for motion briefs such as logos
  and transitions. A "logo animation" search (2026-11-07) returned about 84
  mostly unrelated portfolios. For motion use Pinterest, Dribbble or Behance
  motion, plus Motionographer for broadcast and identity motion.
- Promoted items (ads such as Streamline packs) are mixed into the listings. Drop them.
