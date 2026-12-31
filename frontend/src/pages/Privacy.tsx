import { useEffect } from 'react'
import { Link } from 'react-router'

/** Anyone can read this, also without signing in. Keep it true when the app changes. */
export function Privacy() {
  // The link to it is at the bottom of other pages.
  useEffect(() => { document.documentElement.scrollTop = 0 }, [])
  return (
    <main className="page privacy">
      <h1>Privacy</h1>
      <p>UNShaken Smart Coach keeps only what it needs to plan and log your workouts and show your progress.</p>
      <h2>What we keep</h2>
      <ul>
        <li>The ID number Google gives us for your account, so we know it's you next time.</li>
        <li>Your email from Google. It is updated each time you sign in.</li>
        <li>The name you type, and your choice of units.</li>
        <li>When you joined and last signed in.</li>
        <li>Your templates, workouts and the exercises you add.</li>
        <li>The body numbers you choose to add: height, target weight, weight, body fat, muscle and measurements. None is required.</li>
        <li>For a short time, a scrambled form of your internet address, to limit sign-in attempts.</li>
      </ul>
      <h2>What we don't keep</h2>
      <ul>
        <li>Your Google password. We never see it.</li>
        <li>Your Google contacts, calendar, mail or anything else from your Google account.</li>
      </ul>
      <h2>Who sees it</h2>
      <ul>
        <li>Other users can't see your data. We don't sell it, and there are no ads.</li>
        <li>The person who runs the app sees a list with your name, your email, and when you joined and last signed in. They can also reach the database, to keep it working.</li>
        <li>It is stored on a server at Amazon Web Services in the United States, with private backups.</li>
        <li>Technical records, such as errors, speed and how often a feature is used, go to Grafana Cloud. They never hold names, emails, what you lifted or your body numbers.</li>
      </ul>
      <h2>On your device</h2>
      <p>One cookie keeps you signed in. The browser also remembers small things, such as light or dark. Nothing follows you to other sites.</p>
      <h2>Have your data removed</h2>
      <p>Open your Profile and choose <strong>Delete my account</strong>. You are signed out, and your account is switched off. Your data stays until the person who runs the app deletes it. They see your request and its date.</p>
      <p>Changed your mind? Sign in again before then, and everything is back. After it is deleted, private backups hold it for about 14 more days.</p>
      <p className="muted small">Last changed on December 31, 2026.</p>
      <Link className="button" to="/">Back</Link>
    </main>
  )
}
