from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import FileResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from datetime import datetime, time, timedelta
import os
import logging
import re

from .models import GoogleConnection


logger = logging.getLogger(__name__)
SCHEDULE_RANGES = {7: '1 week', 14: '2 weeks', 30: '1 month'}
DEFAULT_SCHEDULE_RANGE = 14


def home(request):
    return render(request, 'learning/home.html')


def science(request):
    return render(request, 'learning/science.html')


def _sample_schedule():
    now = timezone.localtime()
    return [
        {'title': 'Review the week’s notes', 'when': (now + timedelta(days=1)).replace(hour=16, minute=0, second=0).isoformat(), 'source': 'Classroom', 'course': 'Study Skills', 'url': '', 'sample': True},
        {'title': 'Science study group', 'when': (now + timedelta(days=2)).replace(hour=15, minute=30, second=0).isoformat(), 'source': 'Calendar', 'course': '', 'url': '', 'sample': True},
        {'title': 'Math practice set', 'when': (now + timedelta(days=5)).replace(hour=23, minute=59, second=0).isoformat(), 'source': 'Classroom', 'course': 'Mathematics', 'url': '', 'sample': True},
        {'title': 'Mock exam', 'when': (now + timedelta(days=20)).replace(hour=9, minute=0, second=0).isoformat(), 'source': 'Calendar', 'course': '', 'url': '', 'sample': True},
    ]


@login_required
def schedule(request):
    try:
        selected_days = int(request.GET.get('days', DEFAULT_SCHEDULE_RANGE))
    except (TypeError, ValueError):
        selected_days = DEFAULT_SCHEDULE_RANGE
    if selected_days not in SCHEDULE_RANGES:
        selected_days = DEFAULT_SCHEDULE_RANGE

    connected = GoogleConnection.objects.filter(user=request.user).exists()
    configured = bool(os.environ.get('GOOGLE_CLIENT_ID') and os.environ.get('GOOGLE_CLIENT_SECRET'))
    sample = not (connected and configured)
    error = ''
    if sample:
        items = _sample_schedule()
    else:
        try:
            from .google_services import fetch_schedule
            items = fetch_schedule(request.user, days=selected_days)
        except Exception as error:
            # Don't leak provider responses, credentials, or another user's data.
            items = []
            status_code = getattr(getattr(error, 'response', None), 'status_code', None)
            if status_code:
                error = f'Google returned HTTP {status_code} while fetching your schedule. Check the granted read-only permissions.'
            else:
                error = 'Google could not be reached. Try refreshing the page or reconnecting your account.'
    now = timezone.now()
    visible_items = []
    for item in items:
        if item.get('all_day_due'):
            item_date = datetime.combine(datetime.fromisoformat(item['when']).date(), time.max)
        else:
            item_date = datetime.fromisoformat(item['when'].replace('Z', '+00:00'))
        item['date'] = item_date
        if timezone.is_naive(item['date']):
            item['date'] = timezone.make_aware(item['date'])
        item['important'] = item['date'] <= now + timedelta(days=3)
        item['overdue'] = item['date'] < now
        if item['date'] <= now + timedelta(days=selected_days):
            visible_items.append(item)
    visible_items.sort(key=lambda item: item['date'])
    return render(request, 'learning/schedule.html', {
        'schedule_items': visible_items,
        'sample': sample,
        'connected': connected,
        'configured': configured,
        'schedule_error': error,
        'selected_days': selected_days,
        'range_options': SCHEDULE_RANGES,
    })


@login_required
def google_connect(request):
    try:
        from .google_services import GoogleNotConfigured, oauth_flow
    except ModuleNotFoundError:
        messages.error(request, 'Install the packages listed in requirements.txt before connecting Google.')
        return redirect('learning:schedule')

    redirect_uri = request.build_absolute_uri('/schedule/google/callback/')
    try:
        flow = oauth_flow(redirect_uri)
    except GoogleNotConfigured:
        messages.info(request, 'Google sign-in is not configured yet. The sample schedule is ready to explore.')
        return redirect('learning:schedule')
    authorization_url, state = flow.authorization_url(access_type='offline', include_granted_scopes='true', prompt='consent')
    request.session['google_oauth_state'] = state
    # Google OAuth uses PKCE; this verifier must survive the redirect to Google.
    request.session['google_oauth_code_verifier'] = flow.code_verifier
    return redirect(authorization_url)


@login_required
def google_callback(request):
    try:
        from .google_services import GoogleNotConfigured, oauth_flow, save_credentials
    except ModuleNotFoundError:
        messages.error(request, 'Install the packages listed in requirements.txt before connecting Google.')
        return redirect('learning:schedule')

    expected_state = request.session.pop('google_oauth_state', None)
    code_verifier = request.session.pop('google_oauth_code_verifier', None)
    if not expected_state or not code_verifier or request.GET.get('state') != expected_state:
        messages.error(request, 'Google connection could not be verified. Please try again.')
        return redirect('learning:schedule')
    if request.GET.get('error'):
        messages.info(request, 'Google sign-in was cancelled.')
        return redirect('learning:schedule')
    try:
        flow = oauth_flow(request.build_absolute_uri('/schedule/google/callback/'), state=expected_state)
        flow.code_verifier = code_verifier
        flow.fetch_token(authorization_response=request.build_absolute_uri())
    except GoogleNotConfigured:
        messages.error(request, 'Google sign-in is not configured yet.')
        return redirect('learning:schedule')
    except Warning as warning:
        # OAuthlib raises Warning when Google's granted scope set differs from
        # the requested set. The attached token must never be logged or rendered.
        if hasattr(warning, 'old_scope') and hasattr(warning, 'new_scope'):
            missing_scopes = set(warning.old_scope) - set(warning.new_scope)
            if missing_scopes:
                scope_labels = {
                    'https://www.googleapis.com/auth/calendar.events.readonly': 'Google Calendar events',
                    'https://www.googleapis.com/auth/classroom.courses.readonly': 'Google Classroom course list',
                    'https://www.googleapis.com/auth/classroom.coursework.me.readonly': 'View your coursework and grades in Google Classroom',
                    'https://www.googleapis.com/auth/classroom.student-submissions.me.readonly': 'View your coursework and grades in Google Classroom',
                }
                missing_labels = [scope_labels.get(scope, 'one requested read-only service') for scope in missing_scopes]
                granted_scope_ids = [
                    scope.rsplit('/', 1)[-1]
                    if re.fullmatch(r'[A-Za-z0-9._-]{1,100}', scope.rsplit('/', 1)[-1])
                    else 'other-scope'
                    for scope in warning.new_scope
                ]
                logger.warning('Google OAuth granted fewer scopes than requested (%s missing)', len(missing_scopes))
                messages.error(
                    request,
                    'Google did not grant all requested read-only access. Missing: '
                    + ', '.join(missing_labels)
                    + '. Google returned these scope IDs: '
                    + ', '.join(sorted(set(granted_scope_ids)))
                    + '.',
                )
                return redirect('learning:schedule')
            # Google granted every requested scope plus another previously granted scope.
            # OAuthlib's strict mismatch warning is non-fatal in this case.
            flow.oauth2session.token = warning.token
        else:
            messages.error(request, 'Google returned an unexpected OAuth warning. Start a new connection.')
            return redirect('learning:schedule')
    except Exception as error:
        # Log only the exception type and OAuth error code; never log callback URLs,
        # authorization codes, access tokens, refresh tokens, or client secrets.
        error_code = getattr(error, 'error', '')
        safe_code = error_code if re.fullmatch(r'[a-z_]{1,40}', str(error_code)) else ''
        logger.warning('Google OAuth code exchange failed (%s, %s)', type(error).__name__, safe_code or 'no_oauth_error_code')
        detail = safe_code or type(error).__name__
        messages.error(request, f'Google could not exchange the authorization code ({detail}). Start a new connection and check that the callback URL matches the one registered in Google.')
        return redirect('learning:schedule')
    try:
        save_credentials(request.user, flow.credentials)
    except Exception as error:
        logger.warning('Google credentials could not be saved (%s)', type(error).__name__)
        messages.error(request, 'Google accepted the sign-in, but Study Hub could not save the connection. Check the database migration and token encryption key.')
        return redirect('learning:schedule')
    messages.success(request, 'Your Google account is connected privately to your Study Hub account.')
    return redirect('learning:schedule')


@login_required
def google_disconnect(request):
    if request.method == 'POST':
        GoogleConnection.objects.filter(user=request.user).delete()
        messages.success(request, 'Your Google connection has been removed from Study Hub.')
    return redirect('learning:schedule')


def signup(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            return redirect('learning:home')
    else:
        form = UserCreationForm()

    return render(
        request,
        'learning/account_form.html',
        {'form': form, 'page_title': 'Create your account', 'submit_label': 'Sign up'},
    )


def solar_system(request):
    # Serve the original interactive page in place so its source file stays untouched.
    return FileResponse(
        (settings.BASE_DIR / 'solar_system.html').open('rb'),
        content_type='text/html',
    )

# Create your views here.
