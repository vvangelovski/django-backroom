# Buttons for one object

"Mark as shipped", "Refund", "Send the invoice": most work in an admin is a step like that.
In Django's admin you'd tick a row, choose from a menu and press *Go*, or write templates and
views for a button. Here a button is one method. It goes on the row, on the object's page or
both, and it's only there when it makes sense.

```python
from backroom.actions import action


class OrderAdmin(admin.ModelAdmin):
    row_actions = ["mark_shipped"]  # In the list.
    object_actions = ["mark_shipped", "refund"]  # On the object's page.

    @action(description="Mark as shipped", permissions=["ship"])
    def mark_shipped(self, request, obj):
        obj.status = "shipped"
        obj.save()
        self.log_change(request, obj, "Marked as shipped.")
        self.message_user(request, f"{obj} is marked as shipped.")

    @action(description="Refund", confirm="Refund this order?", danger=True)
    def refund(self, request, obj): ...

    def has_ship_permission(self, request, obj=None):
        is_open = obj is None or obj.status == "open"
        return is_open and self.has_change_permission(request, obj)
```

![Every open order in the list has a link to mark it as shipped](../_static/screenshots/row-actions.webp)

An action is a method that takes the request and the object. Buttons send a POST
request with a CSRF token, and the method runs in a transaction.

## What happens next

Return nothing, and the user comes back to the page they were on with your message at
the top. Return a response to go somewhere else, such as a
{class}`~django.http.HttpResponseRedirect` to the invoice or a
{class}`~django.http.FileResponse` with a PDF. Text, JSON, a PDF or a picture is shown as
it is, never as a page of the admin, and any other file is downloaded.

If it takes longer than anyone should wait, [show how far it is](progress.md).

To ask for more than a yes or no, answer with a form. Without an `action`, it comes back to the
same method, so it needs no address of its own:

```python
@action(description="Back to draft", danger=True)
def reopen(self, request, obj):
    form = RemarksForm(
        request.POST if "remarks" in request.POST else None, instance=obj
    )
    if form.is_valid():
        ...
        return None  # Back to the page they were on.
    context = {"title": "Back to draft", "form": form}
    return TemplateResponse(request, "school/send_back.html", context, status=422)
```

The status is 422 because Turbo only shows the answer to a form if it's a redirect or a
mistake. The template is [a page of your own](templates-and-scripts.md#forms) with
`{% form form %}` in it. It's all in `examples/courses`.

[The cold chain](../examples/coldchain.md) has alarms that are changed with buttons only. This is a
technician who takes one, on a phone:

![On a phone, a technician presses Take on an alarm. It's theirs now, and other buttons appear](../_static/screenshots/coldchain-alarm-moving.webp){width=300px}

## Who may use it

Without `permissions`, an action needs the change permission. Otherwise each name is
looked up like Django does for bulk actions: `"ship"` calls `has_ship_permission()`,
and if there's no such method, checks the `ship` permission of the model.

If the method has an `obj` argument, it gets the object, so it can also hide a button that makes
no sense right now, such as shipping an order that has left already. `obj` is `None` when
Backroom asks in general, before it looks at a single object. The same check runs again when
the button is used.

On a page, only one action runs at a time. The other buttons are greyed out until it's done, so
a second click can't cancel the first or repeat it.

If an action isn't possible any more, because a colleague got there first, the page
reloads with a message that says so.

## Options

`description`
: The label. The method's name without one.

`permissions`
: A list of names, as above.

`confirm`
: A question to ask first.

`danger`
: Makes the button red. For what's hard to undo.

`primary`
: `True` makes it the main button on the object's page, such as "Yes, approve".

Django's own {func}`~django.contrib.admin.action` decorator works too, without the last
three.

## In a test

```python
address = reverse("admin:shop_order_action", args=["object", "refund", order.pk])
self.client.post(address)
```

`"object"` is the button on the object's page, and `"row"` the one in the list.

## Writing the history

Nothing is written to the object's history by itself, because only you know what
happened. Call `self.log_change(request, obj, "What was done.")`. Changes made in a form
are recorded by themselves, as [on the form](forms.md#history).
