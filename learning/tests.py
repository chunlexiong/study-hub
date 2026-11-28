from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse
from google.oauth2.credentials import Credentials

from .models import GoogleConnection
from .google_services import SCOPES, credentials_for, fetch_schedule, save_credentials


class AccountFlowTests(TestCase):
    def test_signup_creates_and_signs_in_student(self):
        response = self.client.post(
            reverse('learning:signup'),
            {
                'username': 'curious_student',
                'password1': 'StudyHub-Password-9482!',
                'password2': 'StudyHub-Password-9482!',
            },
        )

        self.assertRedirects(response, reverse('learning:home'))
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertTrue(User.objects.filter(username='curious_student').exists())

        home = self.client.get(reverse('learning:home'))
        self.assertContains(home, 'Welcome,')
        self.assertContains(home, 'curious_student')

    def test_student_can_log_in(self):
        User.objects.create_user(username='returning_student', password='StudyHub-Password-9482!')

        response = self.client.post(
            reverse('learning:login'),
            {'username': 'returning_student', 'password': 'StudyHub-Password-9482!'},
        )

        self.assertRedirects(response, reverse('learning:home'))
        self.assertContains(self.client.get(reverse('learning:home')), 'returning_student')

    def test_student_can_log_out(self):
        student = User.objects.create_user(username='leaving_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)

        response = self.client.post(reverse('learning:logout'))

        self.assertRedirects(response, reverse('learning:home'))
        home = self.client.get(reverse('learning:home'))
        self.assertNotContains(home, 'Welcome,')
        self.assertContains(home, 'Log in')


class PrivateScheduleTests(TestCase):
    def test_schedule_requires_sign_in(self):
        response = self.client.get(reverse('learning:schedule'))
        self.assertRedirects(response, f"{reverse('learning:login')}?next={reverse('learning:schedule')}")

    def test_signed_in_student_sees_sample_schedule(self):
        student = User.objects.create_user(username='schedule_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)

        response = self.client.get(reverse('learning:schedule'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'sample data')
        self.assertContains(response, 'Science study group')
        items = response.context['schedule_items']
        self.assertEqual([item['date'] for item in items], sorted(item['date'] for item in items))
        self.assertTrue(items[0]['important'])
        self.assertFalse(items[-1]['important'])

    def test_schedule_range_limits_visible_items_to_one_week(self):
        student = User.objects.create_user(username='week_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)

        response = self.client.get(reverse('learning:schedule'), {'days': '7'})

        self.assertEqual(response.context['selected_days'], 7)
        self.assertContains(response, 'Show overdue assignments plus:')
        self.assertContains(response, 'Math practice set')
        self.assertNotContains(response, 'Mock exam')

    def test_schedule_range_can_expand_to_one_month(self):
        student = User.objects.create_user(username='month_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)

        response = self.client.get(reverse('learning:schedule'), {'days': '30'})

        self.assertEqual(response.context['selected_days'], 30)
        self.assertContains(response, 'Mock exam')

    def test_invalid_schedule_range_uses_two_week_default(self):
        student = User.objects.create_user(username='default_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)

        response = self.client.get(reverse('learning:schedule'), {'days': '365'})

        self.assertEqual(response.context['selected_days'], 14)
        self.assertNotContains(response, 'Mock exam')

    @patch('learning.google_services._get_all_items', return_value=[])
    @patch('learning.google_services.credentials_for')
    def test_calendar_api_request_uses_selected_time_window(self, credentials_for_mock, get_all_items):
        student = User.objects.create_user(username='window_student', password='StudyHub-Password-9482!')

        fetch_schedule(student, days=7)

        calendar_params = get_all_items.call_args_list[0].args[2]
        time_min = timezone.datetime.fromisoformat(calendar_params['timeMin'])
        time_max = timezone.datetime.fromisoformat(calendar_params['timeMax'])
        self.assertEqual(time_max - time_min, timedelta(days=7))

    def test_schedule_never_displays_another_users_connection_or_data(self):
        owner = User.objects.create_user(username='owner', password='StudyHub-Password-9482!')
        other = User.objects.create_user(username='other', password='StudyHub-Password-9482!')
        GoogleConnection.objects.create(user=owner, encrypted_credentials='encrypted-owner-token')
        self.client.force_login(other)

        response = self.client.get(reverse('learning:schedule'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Science study group')
        self.assertNotContains(response, 'encrypted-owner-token')
        self.assertFalse(response.context['connected'])

    def test_google_credentials_are_encrypted_and_stay_with_their_user(self):
        student = User.objects.create_user(username='private_student', password='StudyHub-Password-9482!')
        credentials = Credentials(
            token='access-token-private',
            refresh_token='refresh-token-private',
            token_uri='https://oauth2.googleapis.com/token',
            client_id='test-client-id',
            client_secret='test-client-secret',
            scopes=SCOPES,
            expiry=timezone.now() + timedelta(hours=1),
        )

        save_credentials(student, credentials)

        saved = GoogleConnection.objects.get(user=student)
        self.assertNotIn('access-token-private', saved.encrypted_credentials)
        self.assertNotIn('refresh-token-private', saved.encrypted_credentials)
        self.assertEqual(credentials_for(student).refresh_token, 'refresh-token-private')


    @patch.dict('os.environ', {
        'GOOGLE_CLIENT_ID': 'study-hub-test.apps.googleusercontent.com',
        'GOOGLE_CLIENT_SECRET': 'test-client-secret',
    })
    def test_google_connect_keeps_the_pkce_verifier_in_the_user_session(self):
        student = User.objects.create_user(username='pkce_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)

        response = self.client.get(reverse('learning:google_connect'))

        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response['Location']).query)
        self.assertIn('code_challenge', query)
        self.assertIn(
            'https://www.googleapis.com/auth/classroom.student-submissions.me.readonly',
            query['scope'][0].split(),
        )
        self.assertTrue(self.client.session.get('google_oauth_code_verifier'))

    @patch('learning.google_services.save_credentials')
    @patch('learning.google_services.oauth_flow')
    def test_google_callback_restores_pkce_verifier_before_exchanging_code(self, oauth_flow, save_credentials):
        student = User.objects.create_user(username='callback_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)
        session = self.client.session
        session['google_oauth_state'] = 'expected-state'
        session['google_oauth_code_verifier'] = 'session-pkce-verifier'
        session.save()
        flow = Mock()
        oauth_flow.return_value = flow

        response = self.client.get(
            reverse('learning:google_callback'),
            {'state': 'expected-state', 'code': 'authorization-code'},
        )

        self.assertRedirects(response, reverse('learning:schedule'))
        self.assertEqual(flow.code_verifier, 'session-pkce-verifier')
        flow.fetch_token.assert_called_once()
        save_credentials.assert_called_once_with(student, flow.credentials)

    @patch('learning.google_services.save_credentials')
    @patch('learning.google_services.oauth_flow')
    def test_google_callback_reports_missing_scopes_without_exposing_token(self, oauth_flow, save_credentials):
        student = User.objects.create_user(username='scope_student', password='StudyHub-Password-9482!')
        self.client.force_login(student)
        session = self.client.session
        session['google_oauth_state'] = 'expected-state'
        session['google_oauth_code_verifier'] = 'session-pkce-verifier'
        session.save()
        scope_warning = Warning('scope mismatch')
        scope_warning.old_scope = SCOPES
        scope_warning.new_scope = SCOPES[:-1]
        scope_warning.token = {'access_token': 'must-not-appear-in-page'}
        flow = Mock()
        flow.fetch_token.side_effect = scope_warning
        oauth_flow.return_value = flow

        response = self.client.get(
            reverse('learning:google_callback'),
            {'state': 'expected-state', 'code': 'authorization-code'},
            follow=True,
        )

        self.assertContains(response, 'Missing: View your coursework and grades in Google Classroom')
        self.assertContains(response, 'classroom.courses.readonly')
        self.assertNotContains(response, 'must-not-appear-in-page')
        save_credentials.assert_not_called()
