from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.http import FileResponse
from django.shortcuts import redirect, render


def home(request):
    return render(request, 'learning/home.html')


def science(request):
    return render(request, 'learning/science.html')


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
