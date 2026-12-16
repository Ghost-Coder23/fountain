"""Support for the in-page navigation in static/js/academialink-shell.js."""
from urllib.parse import urlsplit

from django.http import HttpResponse


class NavigationMiddleware:
    """Hand redirects to other websites back to the browser.

    The shell opens pages with ``fetch``, which cannot follow a redirect to
    another website, such as a payment provider's checkout page. Report the
    address in a header so the browser opens it normally.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.headers.get("X-AcademiaLink-Navigation") != "1":
            return response
        location = response.headers.get("Location", "")
        if 300 <= response.status_code < 400 and location:
            target = urlsplit(location)
            if target.netloc and target.netloc != request.get_host():
                handoff = HttpResponse(status=200)
                handoff["X-AcademiaLink-Location"] = location
                handoff.cookies = response.cookies
                return handoff
        return response
