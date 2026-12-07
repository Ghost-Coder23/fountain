from django.http import JsonResponse


def health_check(request):
    """Lightweight process health endpoint for hosting platform probes."""
    return JsonResponse({"status": "ok", "application": "AcademiaLink"})
