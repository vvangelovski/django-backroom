# Pictures

A house has twenty photos. They come in a folder, they're too large, two of them lie on their
side, and nobody remembers the text for people who can't see them. Backroom's forms take the
whole folder at once, and people can put it right without another program.

![Six photos of a supplier in a grid, each with a box for its alternative text](../_static/screenshots/gallery.webp)

Every file and picture field gets [a better box](#every-file-field), and every inline with a
file takes [many at once](#many-files-at-once), without you doing anything. One line makes an
inline [a gallery](#a-gallery), and [a few options](#what-the-editor-offers) say what the
editor offers.

There's nothing to install, and no address that takes uploads. Files are sent with the form when
someone saves it, through Django's own form, validators and storage. If nobody saves, there's
nothing to clean up.

## Every file field

- Drop a file on it, paste one, or choose one. A picture is shown before it's sent. (In a gallery,
  dropping always adds.)
- **Replace**, **Remove** and **Edit** are buttons. If someone changes their mind, **Keep the
  old one** goes back, also to the old [point](#the-point-that-matters-most).
- A click on a picture shows it in full size.
- If something else in the form needs correcting, the chosen files are still there afterwards. Only
  in a pop-up window, and in forms with scripts that need the page to load in full, people are asked
  to choose them again.
- While large files are sent, a line beside the buttons says how many and how large they are.

A file that the field's `accept` doesn't allow is refused with a message. That's for
convenience: what may be stored is still for your form's validators to decide.

Photos from an iPhone are often HEIC, which Django's `ImageField` refuses, since Pillow can't open them.
Backroom says so at once, not after everything was sent. If you install
[pillow-heif](https://pypi.org/project/pillow-heif/) and register it with Pillow, they're taken.

## Many files at once

On an inline whose form has exactly one file field, people can drop as many files as they like,
or press *Add several files*. Each gets a row of its own. Rows that are still empty are filled
first. A whole folder works too.

It respects `max_num`, and leaves out what was added already since the page was opened. It can't tell
that a photo was saved before. One form can't send more than
[`DATA_UPLOAD_MAX_NUMBER_FILES`](https://docs.djangoproject.com/en/stable/ref/settings/#data-upload-max-number-files)
files, which is 100 unless you change it, nor more than
[`DATA_UPLOAD_MAX_NUMBER_FIELDS`](https://docs.djangoproject.com/en/stable/ref/settings/#data-upload-max-number-fields)
fields. That's 1000, and a photo with its texts has some eight. Django answers a form with more by an
error page, so Backroom stops before that and says so.

```{tip}
Your web server has a limit of its own for the size of a whole form. In nginx it's
`client_max_body_size`, and it's 1 MB unless you set it. Thirty photos need some 100 MB, or
[`max_size`](#what-the-editor-offers).
```

## A gallery

`gallery = True` shows an inline as a grid of pictures:

```python
class Photo(models.Model):
    supplier = models.ForeignKey(Supplier, models.CASCADE, related_name="photos")
    picture = models.ImageField(upload_to="photos")
    alt_text = models.CharField("alternative text", max_length=200, blank=True)
    caption = models.CharField(max_length=200, blank=True)
    focus = models.CharField(max_length=20, blank=True)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position"]


class PhotoInline(admin.TabularInline):
    model = Photo
    gallery = True
    ordering_field = "position"
    picture_fields = {"picture": {"alt": "alt_text", "focus": "focus"}}
```

- It shows the first `ImageField` of the model that's in `fields`. The first other field is below each picture, with
  the alternative text and those that are required. The rest is behind *More*.
- With an [`ordering_field`](inlines.md#rows-that-can-be-dragged), pictures can be dragged by
  their handle with a mouse or a finger, or moved with the arrow keys. *Sort by file name* helps
  with a folder from a camera.
- Tick several, with {kbd}`Shift` for a whole range, to move them to the start, crop them alike,
  write the same photographer into all of them, or delete them.
- If you name the field for the alternative text, the page says how many pictures don't have
  one yet. That's a button: it goes through those, and {kbd}`Enter` leads to the next.

![Three photos are dropped on a gallery and dragged into order. One is cut to a banner](../_static/screenshots/gallery-moving.webp)

Everything else about [inlines](inlines.md) stays the same, such as `tab`, `lazy`, permissions and
`max_num`. Only `extra` isn't used: the only empty tiles are those that `min_num` asks for. Generic inlines work too.

## What the editor offers

![The editor, with a crop in the shape of a banner](../_static/screenshots/picture-editor.webp)

*Edit* on a picture opens it. People can crop it, turn it, mirror it, straighten it and change its
light and colours. Everything can be undone, and until the form is saved, it starts from the
original again. It works by finger and by keyboard as well.

`picture_fields` sets it up, on a `ModelAdmin` or an inline. All of it is optional:

```python
class HomeAdmin(admin.ModelAdmin):
    picture_fields = {
        "cover": {
            "alt": "cover_text",
            "focus": "cover_focus",
            "ratios": [("Banner", "3:1"), "4:3"],
            "max_size": 2400,
        },
    }
```

`alt`
: The field with the alternative text. People can fill it in beside the large picture.

`focus`
: A field for [the point that matters most](#the-point-that-matters-most).

`ratios`
: The shapes to crop to, as `"4:3"` or with a name of their own. Include `"free"` to allow any. Without
  it, a picture in another shape gets a note with an offer to crop it. This isn't enforced: add a
  validator to the model if it has to be.

`max_size`
: The longest side in pixels. Larger photos are made smaller in the browser, before they're sent.
  Photos from a phone often shrink to a third or less. They also lose the place where it was taken, which
  phones write into the file. Photos that are small enough already are sent as they are, with
  everything in them.

`edit`
: `False` leaves out the editor for this field.

The edited picture arrives as an ordinary new file, a JPEG, PNG or WebP like the original, so your
`upload_to`, storage, validators and thumbnails work as with any other. What happens to the old
file is up to your storage, as always: Django leaves it.

Pictures that move, drawings (SVG) and kinds that the browser doesn't know can't be edited. Nor can
those on another site, such as a bucket, unless it allows this one to read them. With Amazon S3 that's
a CORS rule for `GET`.

## The point that matters most

A page shows the same picture as a wide banner and as a square, and cuts off someone's head. With
`focus`, people drag a dot to what has to stay visible, and see what different shapes would show.

It's stored as text that CSS understands, such as `42% 31%`, in a `CharField` with room for at least
11 letters. In your own pages, use it like this:

```html+django
<img src="{{ photo.picture.url }}" alt="{{ photo.alt_text }}"
     style="object-fit: cover; object-position: {{ photo.focus|default:'50% 50%' }}">
```

Cropping keeps the point where it was in the picture, and *Crop alike* cuts around it. Backroom only
accepts a point here, so nobody can write other styles into it.

## Small versions

A grid of 40 photos loads 40 photos. If your project makes thumbnails, name what gives one:

```python
class PhotoInline(admin.TabularInline):
    gallery = True
    thumbnail = "small"  # Photo.small, or a method small(self, obj) here.
```

It can be a field, a property or a method, on the inline or on the model, and give an address or
anything with a `url`. It's shown for the first `ImageField`. So django-imagekit's `ImageSpecField` works, and for easy-thumbnails:

```python
    def small(self, photo):
        return photo.picture["small"]
```

If there's none yet, or making it fails, the picture itself is shown, and the log says why. Pictures further down the page load when someone
gets there, in any case.

## What it doesn't do

It has no library of pictures to choose from again, writes no alternative texts by itself, and stores
one crop of a picture, not several. Browsers: we test it in Chromium.
