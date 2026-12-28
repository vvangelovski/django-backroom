# Branding and styling

Use only names from here or from `docs/guides/styling.md`. They keep their meaning between
versions, and other `br-` classes and Tailwind's don't. Stop at the first step that does it:

1. **Settings,** for the brand itself.
2. **Variables,** for the typeface, spacing, corners and other colours.
3. **Promised classes,** for one kind of thing.
4. **`field-<name>`, `column-<name>`, `app-<app>`, `model-<model>`,** for one field or model.

## Settings

```python
BACKROOM = {
    "ACCENT": "#7a2e3b",  # #rrggbb. Both themes, links and backgrounds follow from it.
    "SIDEBAR_COLOR": "accent",  # A sidebar in a deep shade of it. Or #rrggbb. Optional.
    "LOGO": "shop/logo.svg",  # A static file, or a full address.
    "STYLES": ["shop/admin.css"],  # Loaded after ours.
    "ENVIRONMENT": "Staging",  # A label on every page. Leave it out in production.
    "SIDEBAR": [{"title": "Sales", "items": ["shop.Order", "shop.Customer"]}],
    "ICONS": {"shop.Order": "receipt", "billing": "banknote"},
}
```

- `ACCENT` comes first. Don't set `--br-brand` or `--br-accent` by hand: `ACCENT` also makes sure
  that they can be read. The same for the sidebar's colours: `SIDEBAR_COLOR` works them out. The logo
  has to be readable on a dark background then.
- `SIDEBAR` replaces the whole menu. Models that you leave out are still on the home page and in
  the search box.
- Icon names are in `docs/guides/look.md`. Check W005 names a wrong one.
- The site's name is Django's `admin.site.site_header`.

## A stylesheet

Ours is in cascade layers, so any rule of the project's wins. **`!important` is never needed.**

```css
/* shop/static/shop/admin.css */
:root {
  --br-font: Georgia, serif;
  --br-radius: 2px;
  --br-surface: light-dark(#fffdf8, #1d1b18);
  --br-panel: light-dark(#f3eee3, #151310);
}

/* Tables only. On :root it would be the whole admin. */
.br-table {
  --br-space: 0.2rem;
}

/* One field of one model, in the form but not in the list. */
.model-product .br-field.field-unit_price {
  background: light-dark(#eef4ff, #1a2740);
}
```

- **Give each colour twice,** with `light-dark(for light, for dark)`, or use a variable, which has
  both.
- To colour a value such as a status, use `status_labels` in Python. No CSS. For the whole row, build on
  the label. Set the variable too, for the cells that stay in place when the table scrolls:

  ```css
  .model-order .br-table tr:has(.br-label-danger) {
    --br-surface: light-dark(#fdecec, #3a1d1d);
    background: var(--br-surface);
  }
  ```

- `.br-page-header` is around the title of a page, with the link back and the buttons beside it.
- `td.field-status` is a cell of the list, `.br-field.field-status` the row of the form.

| For | Names |
| --- | --- |
| Shape | `--br-font`, `--br-space`, `--br-radius` |
| Page | `--br-surface`, `--br-panel`, `--br-line`, `--br-hover`, `--br-chosen` |
| Text and boxes | `--br-text`, `--br-muted`, `--br-control` |
| Meaning | `--br-error`, `--br-on-error`, `--br-success`, `--br-warning`, `--br-info` |
| Charts | `--br-series-1` to `--br-series-8` |

Coming from a theme for Django's admin, or its `--primary` variables: none of that CSS applies.
Take over the brand colour, logo and typeface, and leave the rest until someone misses it.

## Check

Open a list, a form with a mistake in it, and the log-in page. Look at each in light and dark. Then
search the stylesheet: each `br-` name has to be in `docs/guides/styling.md`. If nothing changes,
run `collectstatic` and see whether the browser loads the file.
