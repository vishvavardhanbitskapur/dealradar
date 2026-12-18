# Deploying DealRadar

These are the steps that need your own logins. Total time: about 10 minutes.

## Part 0: Create a free GitHub account (once)

Streamlit Community Cloud signs you in with GitHub and deploys straight from a GitHub repository,
so you need an account. It's free, and recruiters often look at GitHub profiles.

1. Go to https://github.com/signup
2. Enter your email, a password and a username. Pick a professional username (e.g. your name):
   it appears in your repo link, `github.com/<username>/dealradar`.
3. Verify your email with the code GitHub sends you.

## Part A: Put the code on GitHub

**1. Tell git who you are (once per computer).** Git is the tool on your laptop; it is already
installed and needs no account. Use the same name and email as your GitHub account. In PowerShell, using your GitHub name and email:
```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

**2. Create an empty repository on GitHub.**
1. Go to https://github.com/new and sign in.
2. Repository name: `dealradar`
3. Choose **Public** (recruiters can then see the code).
4. Do **not** tick "Add a README", ".gitignore" or "license": the project already has its own files.
5. Click **Create repository** and copy the URL it shows, e.g. `https://github.com/<your-username>/dealradar.git`

**3. Push the code.** In PowerShell, inside the project folder:
```powershell
cd $env:USERPROFILE\dealradar
git remote add origin https://github.com/<your-username>/dealradar.git
git push -u origin main
```
The first push opens a browser window asking you to sign in to GitHub. That's normal.

## Part B: Deploy on Streamlit Community Cloud

1. Go to https://share.streamlit.io and click **Continue with GitHub**. Allow access to your repositories.
2. Click **Create app** (or **New app**), then choose **Deploy a public app from GitHub**.
3. Fill in:
   - Repository: `<your-username>/dealradar`
   - Branch: `main`
   - Main file path: `app.py`
   - App URL: pick something short, e.g. `dealradar` (if it's free)
4. Click **Advanced settings**:
   - Python version: **3.13**
   - Secrets: paste this, with your real key between the quotes:
     ```toml
     GEMINI_API_KEY = "your-key-here"
     ```
     This box is private to you. It is never saved in GitHub.
5. Click **Save**, then **Deploy**. The first build takes 2–5 minutes.

## Part C: Check it works

- **Dashboard:** KPIs and four charts load.
- **Deal Search:** search "Peak XV" and you should get 6 deals.
- **Thesis Matcher:** pick a firm and click **Find best matches**. This can take up to a minute.
  If Gemini is busy, the app retries with a backup model.

Send the live URL back to Claude so it can be checked and added to README.md.

## If something goes wrong

| Problem | Fix |
|---|---|
| Build fails with `ModuleNotFoundError` | A package is missing from `requirements.txt`. Add it, commit and push; the app redeploys by itself. |
| Thesis Matcher says "GEMINI_API_KEY is not set" | App menu (⋮) → **Settings** → **Secrets**, check the line is exactly `GEMINI_API_KEY = "..."`, then save. |
| "403" or "API key not valid" | The key in Secrets is wrong. Create a new one at https://aistudio.google.com/apikey and paste it again. |
| App is asleep | Free apps sleep after a few days without visitors. Click **Yes, get this app back up!** |

**Updating the app later:** commit and push to `main`. Streamlit Cloud redeploys automatically.
