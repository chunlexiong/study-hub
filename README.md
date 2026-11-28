# study-hub
Experiment study hub web app

## Private schedule (local Google OAuth setup)

The Schedule page is private to signed-in Study Hub users. Until Google OAuth is configured and connected, it displays clearly marked sample items.

The schedule filter lets students choose the next 1 week, 2 weeks, or 1 month. Calendar requests are bounded to the selected window; overdue Classroom assignments remain visible.

For the local HTTP callback, add `OAUTHLIB_INSECURE_TRANSPORT=1` to `.env.local`. Vercel removes this override, so production stays HTTPS-only. Never set this variable in Vercel or another production environment.

1. In Google Cloud Console, create/select a project, enable **Google Calendar API** and **Google Classroom API**, and configure the OAuth consent screen. Add your Google account as a test user while the consent screen is in testing mode.
   Under **Google Auth Platform → Data Access**, the app requests these read-only scopes: `https://www.googleapis.com/auth/calendar.events.readonly`, `https://www.googleapis.com/auth/classroom.courses.readonly`, and `https://www.googleapis.com/auth/classroom.student-submissions.me.readonly`. The last scope is the student coursework permission Google returned in testing, labeled “View your coursework and grades in Google Classroom.”
2. Create an OAuth client ID with application type **Web application**. Add this authorized redirect URI: `http://127.0.0.1:8000/schedule/google/callback/`.
3. Copy `.env.example` to `.env.local` and add the client ID and client secret. Set `GOOGLE_TOKEN_ENCRYPTION_KEY` to a long random value, for example from `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep this key stable and private; changing it makes previously saved Google credentials unreadable.
4. Install dependencies, apply migrations, and start Django:

   ```sh
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python manage.py migrate
   .venv/bin/python manage.py runserver 127.0.0.1:8000
   ```

   On Windows PowerShell, use `.venv\Scripts\python.exe` and `.venv\Scripts\pip.exe` instead of `.venv/bin/...`.
5. Sign in to Study Hub, open **My schedule**, then choose **Connect Google account**. Google access is limited to read-only Calendar events, course names, and the signed-in student's published coursework.

OAuth tokens are encrypted in the database and associated with one Study Hub account. Schedule views only fetch data using the current signed-in user's connection; token values are never sent to the browser. Disconnecting deletes that account's saved connection. Google may require OAuth consent-screen verification before general public use.
