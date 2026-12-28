import copy
import logging
import re
from contextlib import suppress
from functools import update_wrapper

import django
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.views import (
    LoginView,
    PasswordChangeView,
    redirect_to_login,
)
from django.contrib.contenttypes.views import shortcut
from django.core.exceptions import PermissionDenied
from django.db import connections, transaction
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseNotAllowed,
    HttpResponsePermanentRedirect,
    HttpResponseRedirect,
    JsonResponse,
)
from django.http.response import HttpResponseBase
from django.middleware.csrf import get_token
from django.shortcuts import resolve_url
from django.template.response import TemplateResponse
from django.urls import (
    NoReverseMatch,
    Resolver404,
    URLPattern,
    include,
    path,
    re_path,
    resolve,
    reverse,
)
from django.utils.functional import SimpleLazyObject
from django.utils.http import escape_leading_slashes
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt, csrf_protect

from . import compat, conf, guards, hints, live, theme
from .autocomplete import AutocompleteView
from .formview import FormView
from .older import (
    digest,
    login_not_required,
    open_connections,
    url_has_allowed_host_and_scheme,
)
from .search import SearchView
from .turbo import (
    CHECK_HEADER,
    keep_messages,
    mark,
    tell_location,
    tell_outdated,
    version,
)
from .views import ActionView, DeleteView, DetailsView, HistoryView, ListView, is_popup

logger = logging.getLogger("backroom")


def user_key(user):
    """Lets a page notice that another user has logged in since."""
    return digest("backroom.user", str(user.pk))[:12]


class BackroomLoginView(LoginView):
    template_name = "backroom/login.html"

    def get_context_data(self, **kwargs):
        forgotten = None
        # The name that Django's admin looks for, in urls.py or among the site's own.
        for name in ("admin_password_reset", "admin:admin_password_reset"):
            with suppress(NoReverseMatch):
                current_app = getattr(self.request, "current_app", None)
                forgotten = forgotten or reverse(name, current_app=current_app)
        return super().get_context_data(password_reset_url=forgotten, **kwargs)

    def form_invalid(self, form):
        # Turbo only renders a failed form submission with an error status.
        return self.render_to_response(self.get_context_data(form=form), status=422)


@login_not_required
def theme_view(request):
    # A file rather than a <style> tag, so strict content policies allow it.
    # Pages link to it with the colours in the URL, which makes caching safe.
    css = theme.stylesheet(conf.get("ACCENT"), conf.get("SIDEBAR_COLOR"))
    response = HttpResponse(css, content_type="text/css")
    response["Cache-Control"] = "public, max-age=86400"
    return response


class BackroomPasswordView(PasswordChangeView):
    template_name = "backroom/password.html"
    framework = None

    def get_success_url(self):
        return self.framework.reverse("index")

    def form_valid(self, form):
        messages.success(self.request, _("Your password was changed."))
        return super().form_valid(form)

    def form_invalid(self, form):
        return self.render_to_response(self.get_context_data(form=form), status=422)


class BackroomSite:
    """Serves an existing ``AdminSite``'s registrations with our own views."""

    def __init__(self, site, name=None):
        self.name = name or site.name
        # The views to ask before showing part of a list or a form elsewhere, per model.
        self.guards = {}
        self.site = compat.clone_site(site, self.name, self)

    @property
    def urls(self):
        return self.get_urls(), "admin", self.name

    def get_urls(self):
        urls = [
            path("", self.protect(self.site.index), name="index"),
            path("login/", self.public(self.site.login), name="login"),
            path("logout/", self.public(self.logout_address), name="logout"),
            # For pages of the project's own that use Django's admin scripts, and
            # for Django's admin itself when it's still served somewhere else.
            path("jsi18n/", self.public(self.site.i18n_javascript), name="jsi18n"),
            path(
                "search/",
                self.protect(SearchView.as_view(framework=self)),
                name="backroom_search",
            ),
            path("theme.css", theme_view, name="backroom_theme"),
            path("session/", self.public(self.session), name="backroom_session"),
            path("logged-in/", self.protect(self.logged_in), name="backroom_logged_in"),
            path(
                "live/",
                self.protect(csrf_exempt(self.live)),
                name="backroom_live",
            ),
            # The only address for the second process. See hints.py.
            path("live/stream/", self.live_stream(), name="backroom_live_stream"),
            path(
                "autocomplete/",
                self.protect(self.site.autocomplete_view),
                name="autocomplete",
            ),
            path(
                "password_change/",
                self.protect(self.site.password_change),
                name="password_change",
            ),
            path(
                "password_change/done/",
                self.protect(self.password_changed),
                name="password_change_done",
            ),
            path(
                "r/<int:content_type_id>/<path:object_id>/",
                self.protect(shortcut),
                name="view_on_site",
            ),
        ]
        custom = compat.custom_site_urls(self.site)
        # A login at another address, for example, is instead of the usual one.
        taken = {getattr(pattern, "name", None) for pattern in custom}
        urls = [pattern for pattern in urls if pattern.name not in taken]
        urls += self.adopt(custom)
        admins = dict(compat.model_admins(self.site))
        log_admin = compat.log_admin(self.site)
        for model, model_admin in {**admins, log_admin.model: log_admin}.items():
            opts = model._meta
            prefix = f"{opts.app_label}/{opts.model_name}/"
            urls.append(path(prefix, include(self.model_urls(model_admin))))
        labels = {
            re.escape(model._meta.app_label)
            for model, _admin in compat.model_admins(self.site)
        }
        if labels:
            # Only these, so a project can have addresses of its own under ours.
            urls.append(
                re_path(
                    f"^(?P<app_label>{'|'.join(sorted(labels))})/$",
                    self.protect(self.site.app_index),
                    name="app_list",
                )
            )
        if getattr(self.site, "final_catch_all_view", True):
            urls.append(re_path(r"(?P<url>.*)$", self.protect(self.not_found)))
        return urls

    def logout_address(self, request):
        if request.method == "POST":
            return self.site.logout(request)
        if not self.site.has_permission(request):
            return HttpResponseRedirect(self.reverse("index"))
        return HttpResponseNotAllowed(["POST"])

    def model_urls(self, model_admin):
        """
        Our pages in place of Django's, among the addresses of the project's own. It
        can put a guard at one of ours, or leave one out, as with Django's.
        """
        opts = model_admin.opts
        name = f"{opts.app_label}_{opts.model_name}"

        def serve(view):
            return self.protect(self.completed(view, opts=opts))

        # Through the ModelAdmin, which may do more in views of its own.
        views = {
            "changelist": model_admin.changelist_view,
            "add": model_admin.add_view,
            "change": model_admin.change_view,
            "delete": model_admin.delete_view,
            "history": model_admin.history_view,
        }
        action = path(
            "<str:place>-action/<str:action>/<path:object_id>/",
            serve(ActionView.as_view(framework=self, model_admin=model_admin)),
            name=f"{name}_action",
        )
        details = path(
            "row-details/<path:object_id>/",
            self.protect(DetailsView.as_view(framework=self, model_admin=model_admin)),
            name=f"{name}_row_details",
        )
        ours = [action, details]
        urls = []
        asked = self.guards[model_admin.model] = {
            page: views[page]
            for page in ("changelist", "change")
            if compat.has_own_view(model_admin, page)
        }
        for page, pattern in compat.model_urls(model_admin):
            if page is None and compat.is_page_name(
                model_admin, getattr(pattern, "name", None)
            ):
                view = serve(pattern.callback)
                asked[pattern.name.replace(f"{name}_", "", 1)] = pattern.callback
            elif page in (None, "autocomplete"):
                # Our boxes ask one address for the whole site. Packages may ask this one.
                urls += self.adopt([pattern], opts=opts)
                continue
            else:
                # Before addresses that would match anything.
                urls += ours
                ours = []
                view = (
                    self.protect(self.short_address(f"{name}_change"))
                    if page == "short"
                    else serve(views[page])
                )
            urls.append(
                URLPattern(pattern.pattern, view, pattern.default_args, pattern.name)
            )
        return [*urls, *ours]

    def refusal(self, request, model_admin, page, *args, quietly=False):
        """What a project's own check on the list or the form says. See guards.py."""
        view = self.guards.get(model_admin.model, {}).get(page)
        if view is None:
            return None
        opts = model_admin.opts
        address = self.reverse(f"{opts.app_label}_{opts.model_name}_{page}", *args)
        return guards.refusal(view, request, address, *args, quietly=quietly)

    def autocomplete(self, request):
        return AutocompleteView.as_view(site=self.site)(request)

    PAGES = {
        "list": ListView,
        "form": FormView,
        "delete": DeleteView,
        "history": HistoryView,
    }

    def page(self, name, model_admin, request, *args, extra_context=None):
        """One of our pages. Called at the end of a ``ModelAdmin`` view."""
        view = self.PAGES[name].as_view(
            framework=self, model_admin=model_admin, extra_context=extra_context
        )
        return view(request, *args)

    def digests(self, model_admin, request, obj):
        """What an object's form would carry if it was opened now."""
        view = FormView(framework=self, model_admin=model_admin)
        request = copy.copy(request)
        request.method = "GET"
        view.setup(request)
        return view.digests(obj)

    def show_version(self, model_admin, request, form, obj, **context):
        """The form with an earlier version of an object. See ``packages.py``."""
        view = FormView(framework=self, model_admin=model_admin)
        view.setup(request)
        view.is_version = True
        status = 422 if form.is_bound else 200
        return view.show(form, [], obj, status=status, **context)

    def short_address(self, name):
        def redirect(request, object_id):
            return HttpResponseRedirect(self.reverse(name, object_id))

        return redirect

    def not_found(self, request, url):
        """Django's rule: add a missing slash if that leads somewhere."""
        if settings.APPEND_SLASH and not url.endswith("/"):
            path = f"{request.path_info}/"
            try:
                match = resolve(path, getattr(request, "urlconf", None))
            except Resolver404:
                pass
            else:
                if match.func.__name__ != "not_found":
                    query = request.META.get("QUERY_STRING", "")
                    path = escape_leading_slashes(f"{request.path}/")
                    return HttpResponsePermanentRedirect(
                        f"{path}?{query}" if query else path
                    )
        raise Http404

    def adopt(self, patterns, **extra):
        """
        Serve a project's own admin pages. They keep their own access checks;
        we add what ``backroom/base.html`` needs, in case they extend it.
        """

        return [
            URLPattern(
                p.pattern,
                self.completed(p.callback, **extra),
                p.default_args,
                p.name,
            )
            if isinstance(p, URLPattern)
            else p
            for p in patterns
        ]

    def completed(self, view, **extra):
        """Wrap a view that may answer with a template of the project's own."""

        def inner(request, *args, **kwargs):
            request.current_app = self.name
            # For templates that extend backroom/base.html. See fill_page().
            request.backroom_page = (self, extra)
            try:
                response = view(request, *args, **kwargs)
            except PermissionDenied:
                # Someone who isn't logged in gets the answer of the project.
                if not self.site.has_permission(request):
                    raise
                response = self.refuse(request)
            # A package's page may answer a form of ours, whose script needs to know.
            return mark(tell_location(request, response))

        return update_wrapper(inner, view)

    def live(self, request):
        """What changed on a page since it was opened. See ``live.py``."""
        try:
            return live.answer(self, request)
        finally:
            live.leave_session_alone(request)

    def live_stream(self):
        def check(request):
            # All the guards that stand before a page.
            found = []

            def read(request):
                topic = hints.read(request.user, request.GET.get("topic"))
                if topic and live.may_see(self, request, topic[0]):
                    found.append(topic)
                return HttpResponse()

            response = self.protect(read)(request)
            live.leave_session_alone(request)
            return found[0] if found else response

        if django.VERSION < (4, 2):
            return login_not_required(lambda request: HttpResponse(status=404))

        async def stream(request):
            return await hints.stream(request, check)

        for alias in connections:
            # Django has no ATOMIC_REQUESTS for async views, and would refuse this one.
            stream = transaction.non_atomic_requests(using=alias)(stream)
        return login_not_required(stream)

    def public(self, view):
        """Wrap a view that anonymous users may reach."""

        def inner(request, *args, **kwargs):
            request.current_app = self.name
            for one in self.site.followed:
                one.catch_up()
            return mark(tell_location(request, view(request, *args, **kwargs)))

        # We do our own access checks, so LoginRequiredMiddleware must not
        # redirect to the project's public login page first.
        safe = update_wrapper(inner, view)
        if not getattr(view, "csrf_exempt", False):
            safe = csrf_protect(safe)
        return login_not_required(never_cache(safe))

    def protect(self, view):
        """Wrap a view that needs the site's ``has_permission()``."""

        view = self.checkable(view)
        if "admin_view" in vars(self.site) or compat.is_overridden(
            type(self.site), "admin_view"
        ):
            view = self.site.admin_view(view)

        def inner(request, *args, **kwargs):
            if not self.site.has_permission(request):
                return self.ask_to_log_in(request)
            try:
                response = view(request, *args, **kwargs)
            except PermissionDenied:
                response = self.refuse(request)
            if is_popup(request) and not response.has_header("X-Frame-Options"):
                # Pop-ups are frames on our own pages, which Django blocks by default.
                response["X-Frame-Options"] = "SAMEORIGIN"
            keep_messages(request, response)
            tell_outdated(request, response)
            return response

        return self.public(update_wrapper(inner, view))

    def checkable(self, view):
        """
        Before a form is sent, its page asks at the form's own address if it would get
        through. The project may have a step before it, such as asking for the password
        again, and following a redirect there would lose what was typed.
        """

        def inner(request, *args, **kwargs):
            if request.method == "GET" and CHECK_HEADER in request.headers:
                return self.session(request)
            return view(request, *args, **kwargs)

        return update_wrapper(inner, view)

    def refuse(self, request):
        """Say that this isn't allowed on a page that still has the menu, if it can."""
        for connection in open_connections():
            # Django only undoes what a view did for errors that reach it.
            if (
                connection.settings_dict["ATOMIC_REQUESTS"]
                and connection.in_atomic_block
            ):
                connection.set_rollback(True)
        try:
            context = self.context(request)
        except Exception:
            # The menu asks for permissions, and a rule of the project's may fail there.
            logger.exception("Can't show the menu.")
            context = self.base_context(request, menu=False)
        context.update(
            is_popup=is_popup(request),
            title=_("You don’t have permission for this"),
            message=_("Your account isn’t allowed to open this page or do this."),
        )
        return TemplateResponse(request, "backroom/message.html", context, status=403)

    def ask_to_log_in(self, request):
        if is_popup(request):
            # A login page may refuse to be shown in a frame.
            done = self.reverse("backroom_logged_in")
            response = TemplateResponse(
                request,
                "backroom/message.html",
                self.context(
                    request,
                    is_popup=True,
                    title=_("You were logged out"),
                    message=_("Log in again, then close this box and open it again."),
                    link_url=f"{self.reverse('login')}?next={done}",
                    link_label=_("Log in in a new tab"),
                ),
                status=403,
            )
            response["X-Frame-Options"] = "SAMEORIGIN"
            return response
        path = request.get_full_path()
        # A page also asks for news, and says when it's left. Nobody typed that.
        if request.method == "POST" and live.HEADER not in request.headers:
            # What was sent is lost, and its address may only accept POST. Pages
            # check first with session(), so this is for the rest.
            path = request.META.get("HTTP_REFERER", "")
            if not url_has_allowed_host_and_scheme(
                path, {request.get_host()}, request.is_secure()
            ):
                path = self.reverse("index")
            messages.warning(
                request, _("You were logged out, so nothing was saved. Do it again.")
            )
        return redirect_to_login(path, self.reverse("login"))

    def session(self, request):
        """
        Asked before a form is sent. Logging in again changes the token that
        forms need, so a page that stayed open gets the current one.
        """
        if not self.site.has_permission(request):
            response = JsonResponse({}, status=401)
        else:
            response = JsonResponse(
                {
                    "token": get_token(request),
                    "user": user_key(request.user),
                    "name": request.user.get_username(),
                }
            )
        response[CHECK_HEADER] = "1"
        return response

    def logged_in(self, request):
        """Where a login in a second tab ends. See session()."""
        return TemplateResponse(
            request,
            "backroom/message.html",
            self.context(
                request,
                title=_("You’re logged in"),
                message=_("Close this tab and carry on where you were."),
            ),
        )

    def change_url(self, request, obj):
        """Link to an object's page, or None if this user can't open it."""
        opts = obj._meta
        model_admin = dict(compat.model_admins(self.site)).get(type(obj))
        if model_admin is None or not model_admin.has_view_or_change_permission(
            request, obj
        ):
            return None
        return self.reverse(
            f"{opts.app_label}_{opts.model_name}_change", compat.quote(obj.pk)
        )

    def may_change(self, request, obj):
        model_admin = dict(compat.model_admins(self.site)).get(type(obj))
        return bool(model_admin and model_admin.has_change_permission(request, obj))

    def entry_url(self, request, entry):
        model = entry.content_type and entry.content_type.model_class()
        model_admin = dict(compat.model_admins(self.site)).get(model)
        if (
            model_admin is None
            or entry.is_deletion()
            or not model_admin.has_view_or_change_permission(request)
        ):
            return None
        opts = model._meta
        return self.reverse(
            f"{opts.app_label}_{opts.model_name}_change", compat.quote(entry.object_id)
        )

    def reverse(self, name, *args):
        return reverse(f"admin:{name}", args=args, current_app=self.name)

    def app_list(self, request, app_label=None):
        return conf.add_icons(
            compat.app_list(self.site, request, app_label),
            dict(compat.model_admins(self.site)),
        )

    def base_context(self, request, menu=True):
        """What every page needs. ``each_context()`` has it as well."""
        has_permission = self.site.has_permission(request)
        app_list = self.app_list(request) if has_permission and menu else []
        sidebar = conf.sidebar(request, app_list) if has_permission and menu else []
        site_url = self.site.site_url
        if site_url == "/" and request.META.get("SCRIPT_NAME"):
            site_url = request.META["SCRIPT_NAME"]
        return {
            "accent": conf.get("ACCENT"),
            "sidebar_color": conf.get("SIDEBAR_COLOR"),
            "environment": conf.environment(),
            "logo": conf.address(conf.get("LOGO")),
            "styles": [conf.address(path) for path in conf.get("STYLES")],
            "site_title": self.site.site_title,
            "site_header": self.site.site_header,
            "site_url": site_url,
            "has_permission": has_permission,
            "backroom_version": version(),
            "user_key": user_key(request.user) if has_permission else "",
            "can_change_password": has_permission
            and request.user.has_usable_password(),
            "app_list": app_list,
            "sidebar": sidebar or [],
            "no_menu": sidebar is None,
            "sidebar_tools": conf.sidebar_tools(request) if has_permission else (),
            "idle_after": conf.get("LIVE_IDLE"),
            "jobs": SimpleLazyObject(lambda: live.follow_progress(request)),
        }

    def context(self, request, **extra):
        context = self.base_context(request)
        if compat.is_overridden(type(self.site), "each_context"):
            context.update(self.site.each_context(request))
        return {**context, **extra}

    def index(self, request, extra_context=None):
        context = self.context(
            request, **{"title": self.site.index_title, **(extra_context or {})}
        )
        context["sections"] = context["app_list"]
        parts = live.home_parts(request)
        if isinstance(parts, HttpResponseBase):
            request.backroom_page = (self, {"title": self.site.index_title})
            return parts
        context["parts"] = parts
        context["live"] = live.follow_home(request, parts)
        context["recent"] = [
            (entry, self.entry_url(request, entry))
            for entry in compat.recent_changes(request.user)
        ]
        context["log_url"] = self.log_url(request)
        return TemplateResponse(request, "backroom/index.html", context)

    def log_url(self, request):
        """The list of everyone's changes, for those who may see it."""
        model_admin = compat.log_admin(self.site)
        if not model_admin.has_view_or_change_permission(request):
            return None
        return self.reverse("admin_logentry_changelist")

    def app_index(self, request, app_label, extra_context=None):
        sections = self.app_list(request, app_label)
        if not sections:
            raise Http404
        return TemplateResponse(
            request,
            [f"backroom/{app_label}/index.html", "backroom/index.html"],
            self.context(
                request,
                **{
                    "title": sections[0]["name"],
                    **(extra_context or {}),
                    "sections": sections,
                },
            ),
        )

    def login(self, request, extra_context=None):
        next_url = LoginView(request=request).get_redirect_url() or self.reverse(
            "index"
        )
        if request.method == "GET" and self.site.has_permission(request):
            return HttpResponseRedirect(next_url)
        form_class = compat.login_form_class(self.site)
        # As django-otp's forms do: the second step is part of the same form.
        has_second_step = hasattr(form_class, "clean_otp")
        return BackroomLoginView.as_view(
            template_name="backroom/packages/otp_login.html"
            if has_second_step
            else BackroomLoginView.template_name,
            authentication_form=form_class,
            extra_context=self.context(
                request,
                **{
                    "title": _("Log in"),
                    **(extra_context or {}),
                    REDIRECT_FIELD_NAME: next_url,
                },
            ),
        )(request)

    def password_change(self, request, extra_context=None):
        return BackroomPasswordView.as_view(
            framework=self,
            form_class=compat.password_form_class(self.site),
            extra_context=self.context(
                request, **{"title": _("Change password"), **(extra_context or {})}
            ),
        )(request)

    def password_changed(self, request):
        """For links to Django's page. Ours says so on the home page instead."""
        return TemplateResponse(
            request,
            "backroom/message.html",
            self.context(
                request,
                title=_("Password change successful"),
                message=_("Your password was changed."),
            ),
        )

    def logout(self, request):
        auth_logout(request)
        if settings.LOGOUT_REDIRECT_URL:  # As Django's does.
            return HttpResponseRedirect(resolve_url(settings.LOGOUT_REDIRECT_URL))
        return HttpResponseRedirect(self.reverse("login"))
