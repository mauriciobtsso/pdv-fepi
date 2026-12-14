"""Copy into the portal's intranet app. Does not share passwords or sessions."""
from urllib.parse import urlsplit
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, HttpResponseRedirect
from django.views.decorators.http import require_GET


def can_open_pdv(user):
    return bool(user.is_authenticated and user.is_active and (
        user.is_superuser or user.groups.filter(name='Operadores PDV').exists()
    ))


@login_required(login_url='/login/')
@require_GET
def pdv_entry(request):
    if not can_open_pdv(request.user):
        raise PermissionDenied
    url = getattr(settings, 'PDV_ENTRY_URL', '')
    parsed = urlsplit(url)
    allowed = getattr(settings, 'PDV_ALLOWED_HOSTS', ())
    if (not url or parsed.scheme != 'https' or parsed.hostname not in allowed
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        return HttpResponse('Endereço interno do PDV não configurado.', status=503)
    response = HttpResponseRedirect(url)
    response['Cache-Control'] = 'no-store'
    response['Referrer-Policy'] = 'no-referrer'
    return response
