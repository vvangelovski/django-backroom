from django.http import Http404
from django.shortcuts import get_object_or_404, render

from .admin import current
from .models import Notice, Place


def park(request, pk):
    """The page of one place, to see what the texts and photos look like outside the admin."""
    place = get_object_or_404(Place, pk=pk)
    if not (place.is_public or request.user.has_perm("guide.view_place")):
        raise Http404
    around = [*place.get_ancestors(), place]
    return render(
        request,
        "guide/park.html",
        {
            "place": place,
            "notices": current(Notice.objects.filter(place__in=around)),
            "below": place.get_children().filter(is_public=True),
        },
    )
