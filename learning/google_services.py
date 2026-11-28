"""Server-side Google OAuth and read-only schedule retrieval."""

import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from .models import GoogleConnection


SCOPES = [
    'https://www.googleapis.com/auth/calendar.events.readonly',
    'https://www.googleapis.com/auth/classroom.courses.readonly',
    # Google Auth Platform currently canonicalizes the equivalent coursework
    # permission to this student-only, read-only scope in Data Access and grants.
    'https://www.googleapis.com/auth/classroom.student-submissions.me.readonly',
]


class GoogleNotConfigured(Exception):
    pass


def _client_config():
    client_id = os.environ.get('GOOGLE_CLIENT_ID')
    client_secret = os.environ.get('GOOGLE_CLIENT_SECRET')
    if not client_id or not client_secret:
        raise GoogleNotConfigured
    return {
        'web': {
            'client_id': client_id,
            'client_secret': client_secret,
            'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
            'token_uri': 'https://oauth2.googleapis.com/token',
            'redirect_uris': [],
        }
    }


def oauth_flow(redirect_uri, state=None):
    return Flow.from_client_config(
        _client_config(), scopes=SCOPES, state=state, redirect_uri=redirect_uri
    )


def _fernet():
    # A separate env key allows credential encryption to survive SECRET_KEY rotation.
    raw_key = os.environ.get('GOOGLE_TOKEN_ENCRYPTION_KEY') or settings.SECRET_KEY
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode()).digest())
    return Fernet(derived_key)


def save_credentials(user, credentials):
    payload = credentials.to_json().encode()
    GoogleConnection.objects.update_or_create(
        user=user,
        defaults={'encrypted_credentials': _fernet().encrypt(payload).decode()},
    )


def credentials_for(user):
    connection = GoogleConnection.objects.get(user=user)
    try:
        values = json.loads(_fernet().decrypt(connection.encrypted_credentials.encode()))
    except (InvalidToken, ValueError) as error:
        raise GoogleNotConfigured('Google connection needs to be renewed.') from error
    credentials = Credentials.from_authorized_user_info(values, SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        save_credentials(user, credentials)
    return credentials


def _get_json(credentials, url, params=None):
    response = AuthorizedSession(credentials).get(url, params=params, timeout=15)
    response.raise_for_status()
    return response.json()


def _get_all_items(credentials, url, params, field):
    items = []
    page_token = None
    while True:
        request_params = dict(params)
        if page_token:
            request_params['pageToken'] = page_token
        page = _get_json(credentials, url, request_params)
        items.extend(page.get(field, []))
        page_token = page.get('nextPageToken')
        if not page_token:
            return items


def fetch_schedule(user, days=14):
    """Fetch only the current user's events and student-visible coursework."""
    credentials = credentials_for(user)
    events = []
    window_start = datetime.now(timezone.utc)
    window_end = window_start + timedelta(days=days)
    calendar_items = _get_all_items(
        credentials,
        'https://www.googleapis.com/calendar/v3/calendars/primary/events',
        {'timeMin': window_start.isoformat(),
         'timeMax': window_end.isoformat(),
         'singleEvents': 'true', 'orderBy': 'startTime', 'maxResults': 2500},
        'items',
    )
    for event in calendar_items:
        start_value = event.get('start', {}).get('dateTime') or event.get('start', {}).get('date')
        if start_value:
            events.append({
                'title': event.get('summary') or 'Untitled calendar event',
                'when': start_value,
                'source': 'Calendar',
                'url': event.get('htmlLink', ''),
            })

    courses = _get_all_items(
        credentials,
        'https://classroom.googleapis.com/v1/courses',
        {'courseStates': 'ACTIVE', 'pageSize': 100},
        'courses',
    )
    for course in courses:
        course_id = course.get('id')
        if not course_id:
            continue
        assignments = _get_all_items(
            credentials,
            f'https://classroom.googleapis.com/v1/courses/{course_id}/courseWork',
            {'courseWorkStates': 'PUBLISHED', 'orderBy': 'dueDate asc', 'pageSize': 100},
            'courseWork',
        )
        for assignment in assignments:
            due_date = assignment.get('dueDate')
            if not due_date:
                continue
            due_time = assignment.get('dueTime', {})
            when = due_date
            if due_time:
                when += 'T' + ':'.join(str(due_time.get(part, 0)).zfill(2) for part in ('hours', 'minutes', 'seconds'))
            events.append({
                'title': assignment.get('title') or 'Untitled assignment',
                'when': when,
                'source': 'Classroom',
                'course': course.get('name', 'Classroom course'),
                'url': assignment.get('alternateLink', ''),
                'all_day_due': not bool(due_time),
            })
    return events
