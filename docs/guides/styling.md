# Your own styles

[Two settings](look.md) give the admin your colour and your logo. This guide is for more:
your typeface, a denser list, one field that has to stand out. It takes a stylesheet of
yours, in plain CSS. There's nothing to build.

```python
BACKROOM = {"STYLES": ["shop/admin.css"]}
```

`shop/admin.css` is a static file, for example `shop/static/shop/admin.css`. It's loaded
after ours, and ours is in
[cascade layers](https://developer.mozilla.org/en-US/docs/Web/CSS/@layer). So **your rules
always win,** without `!important` and however short they are.

## Which one do I need?

| You want to change | Use |
| --- | --- |
| The main colour, the logo | [`ACCENT` and `LOGO`](look.md) |
| The colour of the sidebar | [`SIDEBAR_COLOR`](look.md#a-coloured-sidebar) |
| The typeface, corners, spacing, any other colour | [A variable](#variables) |
| How one kind of thing looks, such as buttons or tables | [A class](#classes) |
| One field, one column, or the pages of one model | [Its name](#names-of-fields-and-models) |
| The colour of a value, such as a status | [`status_labels`](lists.md#coloured-labels), without any CSS |
| What's on a page | [A template](templates.md) |

Start at the top. A variable changes everything that uses it, in both themes. A rule
for a class changes one thing, and you look after it.

## Examples

Each of these is a whole stylesheet, or a part to add to yours. The pictures are of the
example shop.

### A theme

```css
:root {
  --br-font: Georgia, "Times New Roman", serif;
  --br-radius: 0;
  --br-surface: light-dark(#fffdf8, #1d1b18);
  --br-panel: light-dark(#f3eee3, #151310);
  --br-line: light-dark(#ddd4c2, #3b362e);
}
```

![The list of orders in a serif typeface, on a cream background, with square corners](../_static/screenshots/style-theme.webp)

For a typeface that isn't on every computer, add the file to your static files and an
[`@font-face`](https://developer.mozilla.org/en-US/docs/Web/CSS/@font-face) rule above this.

### A dark sidebar

```css
.br-sidebar {
  color-scheme: dark;
}
```

![A light list of orders beside a dark sidebar](../_static/screenshots/style-sidebar.webp)

`color-scheme` picks the dark one of [each pair of colours](#light-and-dark) for
everything inside. For a sidebar in your brand colour, or in another one, there's
[a setting](look.md#a-coloured-sidebar) that works out all of its shades.

### A strip behind the title

```css
#main:has(> .br-page-header) {
  --side: 2rem;
  padding: 0 var(--side) 4rem;
}
.br-page-header {
  margin: 0 calc(-1 * var(--side)) 1.25rem;
  padding: 0.9rem var(--side);
  background: var(--br-panel);
  border-bottom: 1px solid var(--br-line);
}
.br-message:has(~ .br-page-header) {
  margin-top: 1.25rem;
}
@media (width < 48rem) {
  #main:has(> .br-page-header) {
    --side: 1rem;
  }
}
```

![A list of orders. Its title and the button to add one are on a grey strip](../_static/screenshots/style-header.webp)

`.br-page-header` is around the title, the link back above it and the buttons beside it, on every
page of ours. `#main` is the page beside the sidebar. The rule sets the space around it, so that the strip knows how
far to reach.

### A denser list

```css
.br-table {
  --br-space: 0.17rem;
}
```

![A list of orders with little space between its rows](../_static/screenshots/style-dense.webp)

A variable can be set for a part of the page. Here the unit behind all spacing is smaller,
but only in tables. On `:root` it would be the whole admin.

### Rows that need attention

```css
.br-table tr:has(.br-label-warning) {
  --br-surface: light-dark(#fff6df, #33290f);
  background: var(--br-surface);
}
```

![A list of products, where the rows of drafts are yellow](../_static/screenshots/style-rows.webp)

The label comes from
[`status_labels`](lists.md#coloured-labels), so Python decides which rows these are. The
variable is for the cells that stay in place when the table scrolls. They have a background
of their own, which is `--br-surface`.

### One field that stands out

```css
.model-product .br-field.field-unit_price {
  background: light-dark(#eef4ff, #1a2740);
  border-inline-start: 4px solid light-dark(#2a6fb5, #8dbcf0);
  padding-inline-start: 0.75rem;
}
```

![A product's form. The unit price has a blue background](../_static/screenshots/style-field.webp)

Without `.model-product` it would be every field with that name, in any form.

## Variables

| Variable | What it sets |
| --- | --- |
| `--br-font` | The typeface |
| `--br-space` | The unit behind all spacing, `0.25rem`. `0.22rem` is tighter, `0.28rem` roomier |
| `--br-radius` | Corners, `6px` |
| `--br-brand`, `--br-on-brand` | Main buttons and their text. From `ACCENT` |
| `--br-accent` | Links, and what's selected. From `ACCENT` |
| `--br-surface`, `--br-panel` | The page, and areas set apart from it, such as the sidebar |
| `--br-hover`, `--br-chosen` | Rows under the mouse, and chosen ones |
| `--br-text`, `--br-muted` | Text, and less important text |
| `--br-line`, `--br-control` | Dividers, and the edges of input boxes |
| `--br-error`, `--br-on-error` | Mistakes and what's dangerous, and text on that colour |
| `--br-success`, `--br-warning`, `--br-info` | [Labels](lists.md#coloured-labels), and messages that something worked or needs a look |
| `--br-series-1` to `--br-series-8` | Chart colours, in order |

Greys have a little of your brand colour in them. If you replace one, replace those next to
it too, or it looks out of place.

### Light and dark

People choose a theme in the sidebar, or leave it to their system.
[`light-dark(a, b)`](https://developer.mozilla.org/en-US/docs/Web/CSS/color_value/light-dark)
gives a colour for each. Whenever you name a colour, give both, or use a variable, which
has both already. Then look at the page in each.

## Classes

These keep their names and their purpose. Use them to change how something looks, or on
[pages of your own](templates-and-scripts.md#pages-of-your-own) to make them match.

| Class | What it's for |
| --- | --- |
| `br-button` | A button, or a link that looks like one |
| `br-button-primary` | With it: the main one on a page |
| `br-button-danger` | With it: does something that can't be undone |
| `br-button-danger-quiet` | With it: leads to a page that does |
| `br-link-button` | A button that looks like a link |
| `br-message` | A box with a message. Put all of the text in one element |
| `br-message-success`, `br-message-warning`, `br-message-error` | With it: what kind |
| `br-label` | A small coloured label, as in lists |
| `br-label-info`, `br-label-success`, `br-label-warning`, `br-label-danger` | With it: which colour |
| `br-section` | A group of fields or a part of a page, starting with an `<h2>` or `<legend>` |
| `br-field` | A label and its field, side by side on a wide screen |
| `br-field-invalid` | With it: there's a mistake |
| `br-page-header` | The top of a page: its title, with the link back and the buttons that go with it |
| `br-up` | A link back above the title |
| `br-required` | On a label: adds the star |
| `br-help` | Small grey text |
| `br-value` | A value that can't be edited |
| `br-table-wrap` | Around a table, so that it can scroll sideways |
| `br-table` | A table |
| `br-row-name` | In our lists: the cell with the name of the row |
| `br-amount` | A cell with a number, lined up on the right |
| `br-pages` | Links to other pages of a list |
| `br-empty` | What's shown when there's nothing |
| `br-icon` | An icon |
| `br-sidebar` | The sidebar |
| `br-filter` | The button of one filter |
| `br-inline` | The rows of one inline |
| `br-form-buttons` | The bar with *Save* at the bottom of a form |
| `br-dashboard` | The figures and charts on the home page |

The page itself, beside the sidebar, is `#main`.

You'll find more `br-` classes in the HTML. Those aren't in this list because we want to be
free to change them. [Forms and tables](templates-and-scripts.md#forms) has examples to
copy for pages of your own.

## Names of fields and models

They're the same as in Django's admin:

| Class | Where |
| --- | --- |
| `field-<name>` | Around a field in a form, and on each of its cells in a list |
| `column-<name>` | The heading of a column in a list |
| `app-<app>`, `model-<model>` | On `<body>`, for pages of that model |

A form and a list both have `field-<name>`. `.br-field.field-status` is the one in a form,
and `td.field-status` the one in a list.

## Styles for one page

`class Media` on a `ModelAdmin` works as in Django, for its list and its forms:

```python
class ProductAdmin(admin.ModelAdmin):
    class Media:
        css = {"all": ["shop/product.css"]}
```

For a few rules, `.model-product` in the stylesheet for all pages is simpler.

## If you use Tailwind

**You don't need it.** Backroom is made with [Tailwind](https://tailwindcss.com), but what's
in the package is a finished stylesheet.

**Don't use utility classes such as `mt-2` in your templates and count on ours to have
them.** Our file holds only those that we use, and that changes.

If your project has a Tailwind build of its own and you'd like to use it on your pages in the
admin, make a second, small one for them:

```css
/* shop/tailwind/admin.css */
@layer theme, base, components, utilities;
@import "tailwindcss/theme.css" layer(theme) prefix(tw);
@import "tailwindcss/utilities.css" layer(utilities) prefix(tw);
@source "../templates/backroom";
```

```html+django
<p class="tw:mt-6 tw:text-lg">…</p>
```

- It leaves out Tailwind's reset, `preflight.css`, because ours is there already. Your
  site's usual file has it, so don't load that one here: it would undo parts of our look.
- The prefix keeps your classes apart from the ones we use.
- Put the result in `STYLES`. It comes after our styles, but a form's own `Media`, as some
  packages have, comes after it. A more exact selector wins there.
- Colours can follow the admin's theme: `tw:text-(--br-muted)`.

## When something doesn't change

- **Static files.** With `DEBUG` off, run `collectstatic`. Then look in the browser's
  tools whether your file is loaded, last of all.
- **A plain element such as `h1`.** Your rule wins over ours everywhere, also where we have
  another look for it. Narrow it down with a class around it.
- **The rich text editor and maps** bring styles of their own that aren't in a layer. There your
  rule has to be as specific as theirs.
- **A colour is wrong in one theme.** It has only one value. See [](#light-and-dark).
