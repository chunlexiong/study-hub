from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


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
